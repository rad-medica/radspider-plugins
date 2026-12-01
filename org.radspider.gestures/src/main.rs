//! Gestures: a controller (api 10) that drives the viewer with hand poses seen by the webcam.
//! `gestures --replay <landmarks.jsonl>` prints the messages a recorded landmark file gives, with no camera and no host.

mod core;
mod vision;

use std::time::{Duration, Instant};

use nokhwa::Camera;
use nokhwa::pixel_format::RgbFormat;
use nokhwa::utils::{CameraFormat, CameraIndex, FrameFormat, RequestedFormat, RequestedFormatType, Resolution};
use radspider_plugin as rp;
use serde_json::{Map, Value, json};

use crate::core::{Config, Machine, Out};

fn has_series(vocabulary: &[rp::Word]) -> bool {
    vocabulary.iter().any(|w| w.id == "next_series")
}

fn send(ctl: &rp::Controller, out: Out, pending: &mut Vec<rp::Pending>) {
    match out {
        Out::Action(id) => pending.push(ctl.action(&id, 1)),
        Out::Drag { tool, phase, dx, dy } => {
            let _ = ctl.drag(&tool, dx, dy, phase);
        }
        Out::Hud { state, text, progress, points, bones } => {
            let mut hud = rp::Hud::new(state).title("Gestures").text(text);
            hud.progress = progress;
            hud.points = points;
            hud.bones = bones;
            ctl.hud(&hud);
        }
    }
}

fn open_camera(p: &Map<String, Value>) -> Result<Camera, String> {
    #[cfg(target_os = "macos")]
    if !nokhwa::nokhwa_check() {
        let (tx, rx) = std::sync::mpsc::channel();
        nokhwa::nokhwa_initialize(move |ok| {
            let _ = tx.send(ok);
        });
        if !rx.recv_timeout(Duration::from_secs(60)).unwrap_or(false) {
            return Err("macOS did not allow the camera: System Settings → Privacy & Security → Camera".into());
        }
    }
    let index = p.get("camera").and_then(Value::as_u64).unwrap_or(0) as u32;
    let want = CameraFormat::new(Resolution::new(640, 480), FrameFormat::MJPEG, 30);
    let mut cam = Camera::new(CameraIndex::Index(index), RequestedFormat::new::<RgbFormat>(RequestedFormatType::Closest(want)))
        .map_err(|e| format!("Camera {index} cannot be opened ({e}): check that it is connected and not used by another program, or choose another camera number"))?;
    cam.open_stream().map_err(|e| format!("Camera {index} does not start ({e}): close other programs that use it"))?;
    Ok(cam)
}

/// The camera, or its error shown until the user changes a param (another camera number) and it opens; `None` on
/// *Stop*. A missing camera is not a crash: the host would restart the plugin for nothing.
fn camera_or_wait(ctl: &rp::Controller, params: &mut Map<String, Value>, machine: &mut Machine) -> rp::Result<Option<Camera>> {
    loop {
        match open_camera(params) {
            Ok(cam) => return Ok(Some(cam)),
            Err(e) => ctl.error(e),
        }
        loop {
            match ctl.recv() {
                None | Some(rp::Message::Stop) => return Ok(None),
                Some(rp::Message::Params(p)) => {
                    machine.set_config(Config::from_params(&p, has_series(&ctl.vocabulary()))?);
                    *params = p;
                    break;
                }
                Some(_) => {}
            }
        }
    }
}

fn controller(ctl: &rp::Controller) -> rp::Result<()> {
    let mut params = ctl.params();
    let mut machine = Machine::new(Config::from_params(&params, has_series(&ctl.vocabulary()))?);
    ctl.status("Loading the hand models", Some(0.0));
    let paths = vision::ensure_models(&|f| ctl.status("Loading the hand models", Some(f * 0.9)))?;
    let mut hands = vision::Hands::load(&paths)?;
    let Some(mut cam) = camera_or_wait(ctl, &mut params, &mut machine)? else { return Ok(()) };
    ctl.status("Running", Some(1.0));
    let start = Instant::now();
    let mut pending: Vec<rp::Pending> = Vec::new();
    let mut paused = ctl.paused();
    loop {
        let mut out = Vec::new();
        while let Some(m) = ctl.recv_timeout(Duration::ZERO) {
            match m {
                rp::Message::Stop => {
                    machine.release(&mut out);
                    out.into_iter().for_each(|o| send(ctl, o, &mut pending));
                    return Ok(());
                }
                rp::Message::Paused(p) => {
                    paused = p;
                    machine.release(&mut out);
                }
                rp::Message::Params(p) => {
                    machine.set_config(Config::from_params(&p, has_series(&ctl.vocabulary()))?);
                    let other = p.get("camera") != params.get("camera");
                    params = p;
                    if other {
                        drop(cam);
                        let Some(c) = camera_or_wait(ctl, &mut params, &mut machine)? else { return Ok(()) };
                        cam = c;
                    }
                }
                rp::Message::Vocabulary(v) => machine.set_config(Config::from_params(&params, has_series(&v))?),
                _ => {}
            }
        }
        if ctl.stopped() {
            return Ok(());
        }
        if !paused {
            let frame = cam.frame().map_err(|e| format!("Camera frame lost ({e})"))?;
            let rgb = frame.decode_image::<RgbFormat>().map_err(|e| format!("Camera frame unreadable ({e})"))?;
            let f = vision::Frame { w: rgb.width() as usize, h: rgb.height() as usize, rgb: rgb.as_raw() };
            let mirror = params.get("mirror").and_then(Value::as_bool).unwrap_or(true);
            let seen = hands.hands(&f, mirror)?;
            out.extend(machine.step(start.elapsed().as_secs_f64(), &seen));
        } else {
            std::thread::sleep(Duration::from_millis(50));
        }
        out.into_iter().for_each(|o| send(ctl, o, &mut pending));
        // Refused commands (class, gates) show in the HUD; the camera loop never blocks on an ack.
        pending.retain(|p| match p.wait_timeout(Duration::ZERO) {
            None => true,
            Some(ack) => {
                if let Some(why) = ack.reason.filter(|_| !ack.ok) {
                    ctl.hud(&rp::Hud::new("warning").title("Gestures").text(why));
                }
                false
            }
        });
    }
}

fn replay(path: &str) -> Result<(), String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("cannot read {path}: {e}"))?;
    for o in core::replay(&text, Config::from_params(&Map::new(), true)?)? {
        let line = match o {
            Out::Action(id) => json!({ "action": id, "repeat": 1 }),
            Out::Drag { tool, phase, dx, dy } => json!({ "drag": { "tool": tool, "phase": phase, "dx": dx, "dy": dy } }),
            Out::Hud { state, text, progress, points, bones } => {
                json!({ "hud": { "state": state, "text": text, "progress": progress, "points": points, "bones": bones } })
            }
        };
        println!("{line}");
    }
    Ok(())
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if let [_, flag, path] = args.as_slice()
        && flag == "--replay"
    {
        if let Err(e) = replay(path) {
            eprintln!("{e}");
            std::process::exit(1);
        }
        return;
    }
    rp::Plugin::new().controller("gestures", controller).run();
}
