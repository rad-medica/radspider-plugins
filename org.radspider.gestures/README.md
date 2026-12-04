# Gestures

Plugin id: `org.radspider.gestures`

TL;DR: a **controller** (api 13, native Rust): hold an open hand still in front of the webcam for 1 s, then scroll,
window, pan, zoom and change series with hand poses. Frames stay in memory on this computer; the viewer only gets
commands and a 21-point skeleton (normalised points, never pixels). Needs radspider with plugin API 13.

| Path | What |
|---|---|
| `plugin.toml` | `[[controller]]` `gestures`: device `camera`, grants `actions`, `drag`; five params |
| `src/core.rs` | One-Euro filter, pose, state machine, replay. No camera, no model, no SDK |
| `src/vision.rs` | Camera frame → hands: palm detector and hand landmarks (ONNX on tract, CPU); model download |
| `src/main.rs` | The controller: SDK messages, camera loop (`nokhwa`), HUD; `--replay` |
| `tests/replay.jsonl`, `tests/make_replay.py` | Recorded landmark fixture made from synthetic poses (no person, no camera) and its generator |
| `bin/<os>-<arch>/gestures[.exe]` | The executables radspider picks from |
| `THIRD-PARTY-NOTICES.txt`, `about.toml`, `notices.hbs` | Licences of the crates inside the executable, and the `cargo about` setup that writes them |

## Pipeline

| Step | |
|---|---|
| Capture | `nokhwa`, 640×480 at 30 fps requested (Media Foundation on Windows, V4L2 on Linux, AVFoundation on macOS); RGB in memory, never written or sent |
| Palm detection | OpenCV Zoo `palm_detection_mediapipe_2023feb.onnx`: 192×192 letterbox, 2016 SSD anchors, score ≥ 0.5, NMS IoU 0.3, at most 2 palms |
| Landmarks | `handpose_estimation_mediapipe_2023feb.onnx`: the palm's 7 key points give an upright 224×224 crop (one affine sample: rotate so wrist → middle base points up, box shifted 0.4 and enlarged 3×); 21 landmarks back to the frame; confidence ≥ 0.8 |
| Tracking | A hand found in the last frame is cropped from its own landmarks; the detector runs when no hand is followed, and every 10th frame while fewer than two are |
| Filter | One-Euro per coordinate (min cut-off 1 Hz, β 20, derivative cut-off 1 Hz) |
| Pose | Finger extended = tip farther from the wrist than 1.15 × its PIP. Pinch = thumb and index tips within 0.25 palm, index not folded. Open (4 fingers), fist (none), index (index only), V (index + middle) |
| States | `searching` → `engaging` (open hand still, < 0.15 frame/s, for the hold time) → `armed` → `active` while a drag runs → `paused` (fist 1 s, or no hand 3 s). From `paused`, the same open-hand hold resumes |

## Gestures

| Pose + motion | Default | Sends |
|---|---|---|
| Index up, move vertically | `index=scroll` | `drag` `scroll`, `dy` = 40 images per frame height × sensitivity (hand down = next) |
| Pinch, move | `pinch=window` | `drag` `window`, 800 points per frame × sensitivity |
| Open hand, move slowly | `open=pan` | `drag` `pan`, 800 points per frame × sensitivity |
| Both hands pinching, spread / close | `spread=zoom` | `drag` `zoom`, `dy` = −400 × change of distance × sensitivity (spread = zoom in) |
| Open hand, fast swipe (> 1.5 frame/s, mostly horizontal) | `swipe=series` | `action` `next_series` (right) / `previous_series` (left); `next_viewport` if the host's vocabulary has no `next_series`; then 0.8 s without pan |
| V held 0.5 s | `v=open_mpr` | `action` `open_mpr`, once per hold |
| Fist held 1 s | | pause |

- Dead zone: a drag starts after the hand moved 2 % of the frame; it `end`s when the pose changes, the hand is lost,
  the host pauses or stops the controller.
- HUD: state, text (*Show an open hand*, *Hold still*, *Ready*, the tool or command, *Paused…*), the engage
  progress, the skeleton of each hand (≤ 42 points in a square, 4:3 frame letterboxed, 21 bones each), at most 15 a
  second unless the state changes. A refused command (class, gates) shows its reason as a `warning` HUD.

| Param | Kind | Default | |
|---|---|---|---|
| `camera` | integer 0–9 | 0 | Camera number. A camera that does not open: the error shows and the controller waits for another number |
| `mirror` | bool | on | Move as in a mirror (x flipped) |
| `sensitivity` | number 0.1–5 | 1 | Multiplies every drag |
| `hold_time` | number 0.3–3 s | 1 | Open-hand hold to arm |
| `gesture_map` | text | `index=scroll pinch=window open=pan spread=zoom swipe=series v=open_mpr` | `pose=target` pairs; drag poses take `scroll`, `window`, `pan`, `zoom`, `rotate` or `none`; `swipe` takes `series`, `viewport` or `none`; `v` any command id or `none`. A wrong entry fails the start with the rule |

## Models and licences

| Piece | Licence | Evidence |
|---|---|---|
| `palm_detection_mediapipe_2023feb.onnx` (3.9 MB), `handpose_estimation_mediapipe_2023feb.onnx` (4.1 MB) | Apache-2.0 | `models/<name>/LICENSE` (Apache License 2.0 text) and README "All files in this directory are licensed under Apache 2.0", opencv_zoo commit `48b10fa`, read 2026-11-30. Converted from Google MediaPipe Hands (Apache-2.0) |
| Model download | | First start, into `~/.cache/radspider/gestures` (`RADSPIDER_GESTURES_DIR`): GitHub LFS of that opencv_zoo commit, SHA-256 `78ff51c3…ce7c` / `db0898ae…d81c` checked before the file is kept and on every start. The system's certificate store (TLS-inspecting proxies work). Not shipped: the repository keeps no weights |
| `tract-onnx` 0.23 (inference) | MIT OR Apache-2.0 | Crate metadata. Replaces `ort`: its build downloads ONNX Runtime from a CDN with no musl build, and the Linux executable here is static musl |
| `nokhwa` 0.10 (camera) | Apache-2.0 | Crate metadata |
| `ureq` 3 (download), `sha2`, `serde_json` | MIT OR Apache-2.0 | Crate metadata |
| Every crate in the executable | MIT, Apache-2.0, BSD, ISC, Zlib, IJG, Unicode-3.0, CDLA-Permissive-2.0, Unlicense, 0BSD | `cargo metadata` and `cargo about` for Windows, Linux musl and macOS: no GPL, LGPL, AGPL or MPL. Texts in `THIRD-PARTY-NOTICES.txt` |
| `mozjpeg` (MJPEG frames, via `nokhwa`) | IJG AND Zlib AND BSD-3-Clause | This software is based in part on the work of the Independent JPEG Group |

## Build

```bash
cargo build --release --locked
```

Copy `target/release/gestures[.exe]` to `bin/<os>-<arch>/` (built by hand: there is no CI). The SDK comes from a
radspider checkout beside this repository (`../radspider`) that speaks API 13.

| Target | How the shipped executable was built |
|---|---|
| Windows x86_64 | MSVC with `RUSTFLAGS="-C target-feature=+crt-static"` (no Visual C++ runtime needed) |
| Linux x86_64 | `--target x86_64-unknown-linux-musl` (static) on Ubuntu without a system compiler: `zig cc` 0.17.1 as C compiler and linker (`-C link-self-contained=no`), libclang 18.1.1 (PyPI wheel) for the camera bindings |
| macOS | On a Mac, `--target aarch64-apple-darwin` (not shipped) |

`THIRD-PARTY-NOTICES.txt`: `cargo about generate -c about.toml notices.hbs > THIRD-PARTY-NOTICES.txt` (radspider's
accepted licences plus IJG; Windows, Linux musl and macOS targets).

```bash
gestures --replay tests/replay.jsonl
```

prints the protocol 6 messages a landmark file gives (one JSON line each), with no camera and no host.

| Item | |
|---|---|
| Size | Linux x86_64 static (musl, LTO, stripped): 22.3 MB; Windows x86_64 21.5 MB, most of it tract's operators. `opt-level = "s"` gave 14.8 MB but 1.7× slower inference, so it is not used |
| Speed | This build machine (4 vCPU, no GPU), one 640×480 frame with two hands: 74–79 ms with the detector, about 40 ms when both hands are followed (two landmark runs). Below 30 fps; the state machine uses real time stamps, so drags keep their speed |
| Limits | One person. Poses are geometric rules on 2D landmarks: a hand edge-on to the camera reads badly. Lighting, gloves and distance are untested. No video replay (landmark files only). Camera choice is a number, not a name. English HUD texts only (no `lang/` catalog). On macOS the camera permission prompt is nokhwa's (`nokhwa_initialize`), not compiled or run here |

| Verified | |
|---|---|
| Replay | `cargo test`: `replay_gives_the_expected_messages` runs `tests/replay.jsonl` (synthetic: none → open hand 1.5 s → index down → pinch right → open hand up → swipe right → V → two-hand spread → fist 1.5 s → none) and asserts `searching, engaging, armed, scroll start/+y/end, window start/+x/end, pan start/−y/end, next_series, open_mpr, zoom start/−y/end, paused`; with no `next_series` in the vocabulary the swipe sends `next_viewport`; HUD skeleton within 0–1, ≤ 64 points; map parser; One-Euro. 5 passed. `cargo clippy --all-targets`: clean |
| Models | Real ONNX files downloaded through the code above (SHA-256 matched). Same photo (tfjs-models `hand-pose-detection/test_data/hands.jpg`, two open hands, one upside down, letterboxed to 640×480) through this port and through OpenCV Zoo's reference Python (`mp_palmdet.py`, `mp_handpose.py`, OpenCV DNN): both find 2 hands, confidence 0.99, wrist within 2 px (513.5, 91.6 vs 511.7, 92.5); this port classifies both as open; tracking from landmarks re-finds both |
| Host | radspider `plugin-api-10` (`17b0e5b`), a temporary test (not committed) on its `tests/plugins.rs` helpers: `Registry::install` accepts the manifest; `Controller::start` runs the Linux executable: `hello`, three *Loading the hand models* statuses, then the camera error (no camera here) as an `error`, and the controller stays running |
| Windows build | `bin/windows-x86_64/gestures.exe` built on Windows 11 with MSVC, static CRT; no Visual C++ runtime DLL among its imports. Only `--replay` run |
| Not run | A real camera, a real hand, the GUI (HUD, consent, Settings), the Windows executable with a camera or under the host, macOS (no executable: it must be built on a Mac) |

## API 12 (2.0.0)

| | |
|---|---|
| API | `api = 12` (was 10): needs radspider with plugin API 12 (rad-medica/radspider#15); an older viewer refuses the plugin (`api 12 is not supported`). No code change. |
| Verified (2.0.0) | `tools/validate_plugins.py` (manifest). Not rerun after the bump; the executables in `bin/` are unchanged (the manifest is not built into them). GUI not checked |

## API 13 (3.0.0)

| | |
|---|---|
| API | `api = 13` (radspider runs no other) |
| Scopes | `view.read`, `view.write`. `image.read` is always held; radspider asks the user for the rest |
| Verified | Both executables rebuilt against the SDK of radspider `ui-architecture` (`ba10aa7`); `--replay tests/replay.jsonl` prints the same 156 lines, byte for byte, as the executable it replaces (Windows and Linux). radspider's host accepts the manifest. The rows of "Verified" above were run with earlier executables and were not rerun: `cargo test`, models, speed, the controller under the host, a camera, the GUI |
