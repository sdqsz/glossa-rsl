# Локальный запуск РЖЯ-моделей на телефоне

## TL;DR

Готов **debug APK** с полностью локальным распознаванием:

```
le_project\dist\glossa-rsl-1.0.0-1-debug.apk   117,7 МБ
```

Внутри уже лежат:

```
assets/kp_t20.onnx            10,4 МБ   наша word-модель, T=20
assets/kp_t24.onnx            10,4 МБ   наша word-модель, T=24
assets/bukva.onnx              9,4 МБ   буквы, T=16
assets/pose_landmarker_full.task  9,4 МБ
assets/hand_landmarker.task       7,8 МБ
assets/classes.json           998 классов
assets/bukva_classes.json      34 класса
```

Установка:

```powershell
adb install -r le_project\dist\glossa-rsl-1.0.0-1-debug.apk
```

В приложении: **Настройки → Модель распознавания → Наша / Bukva**, включить
**«Локально на устройстве»**. Интернет не нужен.

---

## Почему не GGUF / llama.cpp

GGUF — формат llama.cpp для LLM. Наши модели — keypoint-Transformer и MViTv2;
llama.cpp не умеет ни те, ни другие. Поэтому локальный движок — **ONNX Runtime
Mobile + MediaPipe Tasks**, а не llama.cpp. `Service`-мост le.codes при этом
тот же, что предлагал участник.

```
UI (TypeScript)
  └─ Service("app.rsl")
       └─ Kotlin (Android) / Swift (iOS)
            ├─ MediaPipe Pose + HandLandmarker  → 75 keypoints
            ├─ normalize / resample
            ├─ ONNX Runtime: kp_t20 + kp_t24 (average)
            └─ top-5 words / letters
```

---

## Что уже сделано в проекте

- `le_project/plugins/glossa-rsl/` — нативный плагин:
  - `contract.d.ts` — сервис `app.rsl`, метод `recognize(payload, model)`;
  - `sdk/glossa-rsl.gen.ts` — TS-обёртка `Rsl`;
  - `android/.../GlossaRSLPlugin.kt` — Kotlin: MediaPipe + ONNX Runtime;
  - `ios/Rsl.gen.swift` — сгенерированная iOS-половина (см. ниже);
  - `android/src/main/assets/` — модели.
- `le_project/app.json` — плагины `camera` + `glossa-rsl`, Android id.
- `le_project/android/` — сгенерированная Android-оболочка, `minSdk 24`.
- `le_project/lecodes/src/screens/translator.ts` — если `Rsl.supported` и
  включён локальный режим, снимает 24/16 кадров и зовёт `Rsl.recognize`.
- `le_project/lecodes/src/screens/extras.ts` — переключатель «Локально на
  устройстве».
- `le_project/dist/...apk` — собранный APK.

---

## Android: как собрать самому

```powershell
cd C:\Users\User\Desktop\slovo_dataset\le_project

# 1. Оболочка (уже создана)
lecodes app init android --app-id com.glossa.rsl --name "Glossa RSL"

# 2. Плагин (уже создан/добавлен)
lecodes plugin gen plugins/glossa-rsl
lecodes app plugin add ./plugins/glossa-rsl

# 3. Синхронизация: app.js + плагины + assets → android/
lecodes app sync android

# 4. Сборка debug APK
lecodes app build android --configuration Debug --apk
```

Важно:

- `android/app/build.gradle.kts` → `minSdk = 24` (MediaPipe Tasks требует 24).
- Зависимости плагина берутся из `lecodes-plugin.json`:
  `onnxruntime-android:1.20.0`, `tasks-vision:0.10.14`.
- Модели лежат в `plugins/glossa-rsl/android/src/main/assets/`; `sync`
  мержит их в APK.
- `android/` — генерируемая оболочка, её не надо пушить в le.codes.

Установка на телефон:

```powershell
adb devices
adb install -r dist\glossa-rsl-1.0.0-1-debug.apk
```

---

## iOS: что нужно

На Windows iOS-сборку сделать нельзя. На Mac:

```bash
cd le_project
lecodes app init ios --team <TEAM_ID>
lecodes plugin gen plugins/glossa-rsl
lecodes app plugin add ./plugins/glossa-rsl
lecodes app sync ios
lecodes app build ios
```

В iOS-половине нужно добавить:

- **ONNX Runtime** — Swift Package / XCFramework:
  `https://github.com/microsoft/onnxruntime-swift-package-manager` (product
  `onnxruntime`), либо C/C++ XCFramework.
- **MediaPipeTasksVision** — XCFramework / CocoaPods
  (`MediaPipeTasksVision`), модели `.task` в ресурсы плагина.
- Реализовать `RslPlugin` в `plugins/glossa-rsl/ios/`: `UIImage` → MediaPipe
  → 75 keypoints → ONNX Runtime → top-5.

Сгенерированный `Rsl.gen.swift` уже содержит типы, протокол и glue; нужно
написать только саму реализацию (аналог Kotlin-файла).

---

## Ограничения и цифры

- Локально доступны `ours` (24 кадра) и `bukva` (16 кадров).
- `Slovo MViTv2` (134 МБ, 32 кадра) пока только через сервер: на телефоне
  тяжёлая; при желании можно квантовать в INT8 и добавить в APK.
- Точность: `ours` ~48% top-1 (16 кадров, 1000 тестовых), `bukva` 73,8%
  top-1 / 97,2% top-5; полный серверный ансамбль — 49,18%.
- Размер APK 117,7 МБ; после R8/ресурсов можно уменьшить, убрав лишние
  модели или квантовав ONNX.
- В веб-вьюере, headless и на desktop `Rsl.supported` = false; там остаётся
  серверный backend или Claude.

---

## Почему в app.json нет speech

`lecodes app sync` падал на манифесте `speech` из-за ключа `permissions`,
который не понимает CLI 2.14.8. Для RSL-сборки speech убран; камера и
`glossa-rsl` работают. Вернуть speech можно, когда CLI/плагин обновятся или
через закреплённую версию плагина.
