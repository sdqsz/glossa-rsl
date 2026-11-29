// glossa-rsl — on-device RSL recognition: 16/24 JPEG frames in, top words out.
// The native half runs MediaPipe (pose + hands) and ONNX Runtime with our keypoint models.
// Supported only in an app shell built by `lecodes app` (not the viewer, web or headless).

import type { Service, f64 } from "lecodes-sdk/plugin"

export interface RslTop {
  word: string
  score: f64
}

export interface RslResult {
  text: string
  top: RslTop[]
}

export interface RslParams {
  /** "ours" (word ensemble) or "bukva" (letters). Default: ours. */
  model?: string
}

export interface RslEvents {}

export interface Rsl extends Service<"app.rsl", RslParams, RslEvents> {
  /** payload: 4-byte little-endian length + JPEG bytes, repeated for each frame. */
  recognize(payload: Uint8Array, model: string): Promise<RslResult>
  setModel(model: string): Promise<void>
}
