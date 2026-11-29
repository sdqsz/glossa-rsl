# Glossa RSL — patch part 5/7

Не распаковывай. Создай/замени только файлы ниже. Пути от корня проекта.

===== FILE: plugins/glossa-rsl/android/src/main/java/com/glossa/rsl/GlossaRSLPlugin.kt =====
package com.glossa.rsl

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import android.graphics.BitmapFactory
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.handlandmarker.HandLandmarker
import com.google.mediapipe.tasks.vision.poselandmarker.PoseLandmarker
import io.letary.lecodes.LecodesEngine
import io.letary.lecodes.services.Reply
import io.letary.lecodes.services.NoCode
import org.json.JSONArray
import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.util.Collections
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.sin
import kotlin.math.sqrt

object GlossaRSLPlugin {
    fun register(engine: LecodesEngine, context: Context) {
        val app = context.applicationContext
        RslChannel.register(engine) { params, _ -> RslSession(app, params.model ?: "ours") }
    }
}

private data class Net(val session: OrtSession, val frames: Int, val classes: List<String>)

private class RslSession(private val context: Context, private var model: String) : RslPlugin {
    private val env = OrtEnvironment.getEnvironment()

    private val pose = PoseLandmarker.createFromOptions(
        context,
        PoseLandmarker.PoseLandmarkerOptions.builder()
            .setBaseOptions(BaseOptions.builder().setModelAssetPath("pose_landmarker_full.task").build())
            .setRunningMode(RunningMode.VIDEO)
            .setNumPoses(1)
            .build()
    )
    private val hand = HandLandmarker.createFromOptions(
        context,
        HandLandmarker.HandLandmarkerOptions.builder()
            .setBaseOptions(BaseOptions.builder().setModelAssetPath("hand_landmarker.task").build())
            .setRunningMode(RunningMode.VIDEO)
            .setNumHands(2)
            .build()
    )

    private val ours = listOf(
        Net(load("kp_t20.onnx"), 20, loadClasses("classes.json")),
        Net(load("kp_t24.onnx"), 24, loadClasses("classes.json")),
    )
    private val bukva = Net(load("bukva.onnx"), 16, loadClasses("bukva_classes.json"))

    private fun load(name: String): OrtSession {
        val bytes = context.assets.open(name).readBytes()
        return env.createSession(bytes, OrtSession.SessionOptions())
    }

    private fun loadClasses(name: String): List<String> {
        val text = context.assets.open(name).bufferedReader().readText()
        val arr = if (text.trimStart().startsWith("{")) JSONObject(text).getJSONArray("classes") else JSONArray(text)
        return (0 until arr.length()).map { arr.getString(it) }
    }

    override fun recognize(payload: ByteArray, model: String, reply: Reply<RslResult, NoCode>) {
        Thread {
            try {
                val kp = extract(payload)
                val result = if (model == "bukva") predict(listOf(bukva), kp) else predict(ours, kp)
                reply.resolve(result)
            } catch (e: Throwable) {
                reply.resolve(RslResult("—", emptyList()))
            }
        }.start()
    }

    override fun setModel(model: String, reply: Reply<Unit, NoCode>) {
        this.model = model
        reply.resolve(Unit)
    }

    override fun close() {
        pose.close()
        hand.close()
        ours.forEach { it.session.close() }
        bukva.session.close()
    }

    private fun extract(payload: ByteArray): Array<FloatArray> {
        val buf = ByteBuffer.wrap(payload).order(ByteOrder.LITTLE_ENDIAN)
        val frames = ArrayList<FloatArray>()
        var t = 0L
        while (buf.remaining() >= 4) {
            val n = buf.int
            if (n <= 0 || n > buf.remaining()) break
            val jpeg = ByteArray(n)
            buf.get(jpeg)
            val bmp = BitmapFactory.decodeByteArray(jpeg, 0, n) ?: continue
            val image = BitmapImageBuilder(bmp).build()
            val poseRes = pose.detectForVideo(image, t * 33)
            val handRes = hand.detectForVideo(image, t * 33)
            val out = FloatArray(75 * 3)
            poseRes.landmarks().firstOrNull()?.forEachIndexed { i, p ->
                if (i < 33) {
                    out[i * 3] = p.x()
                    out[i * 3 + 1] = p.y()
                    out[i * 3 + 2] = p.visibility().orElse(0f)
                }
            }
            handRes.landmarks().forEachIndexed { hi, lm ->
                val side = handRes.handedness().getOrNull(hi)?.firstOrNull()?.categoryName()
                val off = if (side == "Left") 33 else 54
                lm.forEachIndexed { i, p ->
                    if (i < 21) {
                        out[(off + i) * 3] = p.x()
                        out[(off + i) * 3 + 1] = p.y()
                        out[(off + i) * 3 + 2] = 1f
                    }
                }
            }
            frames.add(out)
            t++
        }
        return frames.toTypedArray()
    }

    private fun normalize(seq: Array<FloatArray>): Array<FloatArray> {
        val out = Array(seq.size) { FloatArray(75 * 3) }
        for (f in seq.indices) {
            val p = seq[f]
            fun conf(i: Int) = p[i * 3 + 2]
            fun x(i: Int) = p[i * 3]
            fun y(i: Int) = p[i * 3 + 1]
            var midX: Float
            var midY: Float
            var scale: Float
            var angle = 0f
            if (conf(11) > 0.1f && conf(12) > 0.1f) {
                midX = (x(11) + x(12)) / 2f
                midY = (y(11) + y(12)) / 2f
                val dx = x(12) - x(11)
                val dy = y(12) - y(11)
                scale = sqrt(dx * dx + dy * dy)
                angle = atan2(dy, dx)
            } else {
                var minX = 1f; var minY = 1f; var maxX = 0f; var maxY = 0f; var any = false
                for (i in 0 until 75) if (conf(i) > 0.1f) {
                    any = true
                    minX = minOf(minX, x(i)); minY = minOf(minY, y(i))
                    maxX = maxOf(maxX, x(i)); maxY = maxOf(maxY, y(i))
                }
                if (!any) continue
                midX = (minX + maxX) / 2f; midY = (minY + maxY) / 2f
                scale = max(maxX - minX, maxY - minY)
            }
            if (scale < 1e-3f) continue
            val c = cos(-angle); val s = sin(-angle)
            for (i in 0 until 75) {
                if (conf(i) <= 0f) continue
                val px = x(i) - midX
                val py = y(i) - midY
                var nx = (px * c - py * s) / scale
                var ny = (px * s + py * c) / scale
                if (nx > 6f) nx = 6f; if (nx < -6f) nx = -6f
                if (ny > 6f) ny = 6f; if (ny < -6f) ny = -6f
                out[f][i * 3] = nx
                out[f][i * 3 + 1] = ny
                out[f][i * 3 + 2] = 1f
            }
        }
        return out
    }

    private fun resample(seq: Array<FloatArray>, t: Int): Array<FloatArray> {
        if (seq.isEmpty()) return Array(t) { FloatArray(75 * 3) }
        return Array(t) { i ->
            val idx = if (t == 1) 0 else (i.toFloat() * (seq.size - 1) / (t - 1)).toInt().coerceIn(0, seq.size - 1)
            seq[idx]
        }
    }

    private fun predict(nets: List<Net>, raw: Array<FloatArray>): RslResult {
        val seq = normalize(raw)
        var best = FloatArray(0)
        var classes: List<String> = emptyList()
        for (net in nets) {
            val logits = run(net, seq)
            if (best.isEmpty()) {
                best = FloatArray(logits.size)
                classes = net.classes
            }
            for (i in logits.indices) best[i] += logits[i] / nets.size
        }
        val order = best.indices.sortedByDescending { best[it] }.take(5)
        val top = order.map { RslTop(classes[it], best[it].toDouble()) }
        return RslResult(top.firstOrNull()?.word ?: "—", top)
    }

    private fun run(net: Net, seq: Array<FloatArray>): FloatArray {
        val t = net.frames
        val data = resample(seq, t)
        val flat = FloatArray(t * 75 * 3)
        for (i in 0 until t) System.arraycopy(data[i], 0, flat, i * 75 * 3, 75 * 3)
        val tensor = OnnxTensor.createTensor(env, FloatBuffer.wrap(flat), longArrayOf(1, t.toLong(), 75, 3))
        val out = net.session.run(Collections.singletonMap("kp", tensor))
        val logits = ((out[0] as OnnxTensor).value as Array<FloatArray>)[0]
        tensor.close()
        out.close()
        val max = logits.maxOrNull() ?: 0f
        val exps = logits.map { kotlin.math.exp((it - max).toDouble()).toFloat() }
        val sum = exps.sum()
        return FloatArray(exps.size) { exps[it] / sum }
    }
}

===== END FILE: plugins/glossa-rsl/android/src/main/java/com/glossa/rsl/GlossaRSLPlugin.kt =====
