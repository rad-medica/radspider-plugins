//! Camera frames to hands: OpenCV Zoo's MediaPipe palm detector and hand landmark model (ONNX, Apache-2.0) on tract,
//! CPU. Pre- and post-processing follow the Zoo's `mp_palmdet.py` / `mp_handpose.py`; the crop is one affine sample
//! instead of crop, rotate, crop, resize. Frames stay in memory: nothing is written or sent.

use std::io::Read;
use std::path::{Path, PathBuf};

use sha2::{Digest, Sha256};
use tract_onnx::prelude::*;

use crate::core::{Hand, Pt};

/// Pinned to an opencv_zoo commit: the LFS files of that commit, checked against their SHA-256 before use.
const ZOO: &str = "https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models";
pub const MODELS: [(&str, &str, &str); 2] = [
    (
        "palm_detection_mediapipe_2023feb.onnx",
        "palm_detection_mediapipe",
        "78ff51c38496b7fc8b8ebdb6cc8c1abb02fa6c38427c6848254cdaba57fcce7c",
    ),
    (
        "handpose_estimation_mediapipe_2023feb.onnx",
        "handpose_estimation_mediapipe",
        "db0898ae717b76b075d9bf563af315b29562e11f8df5027a1ef07b02bef6d81c",
    ),
];

pub fn cache_dir() -> PathBuf {
    if let Some(d) = std::env::var_os("RADSPIDER_GESTURES_DIR") {
        return d.into();
    }
    let home = std::env::var_os("USERPROFILE").or_else(|| std::env::var_os("HOME")).unwrap_or_default();
    Path::new(&home).join(".cache").join("radspider").join("gestures")
}

fn sha256(path: &Path) -> std::io::Result<String> {
    let mut h = Sha256::new();
    std::io::copy(&mut std::fs::File::open(path)?, &mut h)?;
    Ok(format!("{:x}", h.finalize()))
}

/// Both models in the cache, downloaded when missing or not matching the pin. `progress` gets 0..1.
pub fn ensure_models(progress: &dyn Fn(f64)) -> Result<[PathBuf; 2], String> {
    let dir = cache_dir();
    std::fs::create_dir_all(&dir).map_err(|e| format!("cannot create {}: {e}", dir.display()))?;
    let mut paths = Vec::new();
    for (i, (file, folder, sha)) in MODELS.iter().enumerate() {
        let path = dir.join(file);
        if sha256(&path).ok().as_deref() != Some(*sha) {
            let url = format!("{ZOO}/{folder}/{file}");
            let part = path.with_extension("part");
            let fail = |e: String| format!("Downloading the hand model {file} failed ({e}); check the internet connection and start again");
            // The system's certificates, not a bundled list: hospital proxies re-sign TLS with their own root.
            let tls = ureq::tls::TlsConfig::builder().root_certs(ureq::tls::RootCerts::PlatformVerifier).build();
            let agent: ureq::Agent = ureq::Agent::config_builder().tls_config(tls).build().into();
            let mut body = agent.get(&url).call().map_err(|e| fail(e.to_string()))?.into_body();
            let mut bytes = Vec::new();
            body.as_reader().read_to_end(&mut bytes).map_err(|e| fail(e.to_string()))?;
            let got = format!("{:x}", Sha256::digest(&bytes));
            if got != *sha {
                return Err(format!("The downloaded {file} does not match its pinned SHA-256 (got {got}); nothing was loaded"));
            }
            std::fs::write(&part, &bytes).and_then(|()| std::fs::rename(&part, &path)).map_err(|e| fail(e.to_string()))?;
        }
        progress((i + 1) as f64 / MODELS.len() as f64);
        paths.push(path);
    }
    Ok([paths[0].clone(), paths[1].clone()])
}

/// An RGB frame, 8 bits per channel, rows top to bottom.
pub struct Frame<'a> {
    pub w: usize,
    pub h: usize,
    pub rgb: &'a [u8],
}

impl Frame<'_> {
    /// Bilinear, 0..1 per channel; black outside (the reference pads with black).
    fn sample(&self, x: f32, y: f32) -> [f32; 3] {
        let (x0, y0) = (x.floor(), y.floor());
        let (fx, fy) = (x - x0, y - y0);
        let mut acc = [0.0; 3];
        for (dx, dy, wgt) in [(0, 0, (1.0 - fx) * (1.0 - fy)), (1, 0, fx * (1.0 - fy)), (0, 1, (1.0 - fx) * fy), (1, 1, fx * fy)] {
            let (px, py) = (x0 as i64 + dx, y0 as i64 + dy);
            if px < 0 || py < 0 || px >= self.w as i64 || py >= self.h as i64 {
                continue;
            }
            let i = (py as usize * self.w + px as usize) * 3;
            for c in 0..3 {
                acc[c] += wgt * f32::from(self.rgb[i + c]) / 255.0;
            }
        }
        acc
    }
}

type Plan = Arc<TypedSimplePlan>;

fn load(path: &Path) -> TractResult<Plan> {
    tract_onnx::onnx().model_for_path(path)?.into_optimized()?.into_runnable()
}

pub struct Hands {
    palm: Plan,
    pose: Plan,
    anchors: Vec<[f32; 2]>,
    tracked: Vec<[[f32; 2]; 7]>,
    frame: u64,
}

const PALM_IN: usize = 192;
const POSE_IN: usize = 224;

impl Hands {
    pub fn load(paths: &[PathBuf; 2]) -> Result<Hands, String> {
        let open = |p: &Path| load(p).map_err(|e| format!("cannot load {}: {e}", p.display()));
        // SSD anchors of the 192 × 192 palm detector: 24² cells × 2, then 12² cells × 6 (checked against the Zoo table).
        let mut anchors = Vec::with_capacity(2016);
        for (cells, per) in [(24, 2), (12, 6)] {
            for y in 0..cells {
                for x in 0..cells {
                    let c = [(x as f32 + 0.5) / cells as f32, (y as f32 + 0.5) / cells as f32];
                    anchors.extend(std::iter::repeat_n(c, per));
                }
            }
        }
        Ok(Hands { palm: open(&paths[0])?, pose: open(&paths[1])?, anchors, tracked: Vec::new(), frame: 0 })
    }

    /// Palms: 7 key points each (wrist, index / middle / ring / pinky bases, two thumb points), pixels, best first.
    fn palms(&self, f: &Frame) -> TractResult<Vec<[[f32; 2]; 7]>> {
        let ratio = (PALM_IN as f32 / f.w as f32).min(PALM_IN as f32 / f.h as f32);
        let (pad_x, pad_y) = ((PALM_IN as f32 - f.w as f32 * ratio) / 2.0, (PALM_IN as f32 - f.h as f32 * ratio) / 2.0);
        let input = Tensor::from(tract_ndarray::Array4::from_shape_fn((1, PALM_IN, PALM_IN, 3), |(_, y, x, c)| {
            f.sample((x as f32 + 0.5 - pad_x) / ratio - 0.5, (y as f32 + 0.5 - pad_y) / ratio - 0.5)[c]
        }));
        let out = self.palm.run(tvec!(input.into()))?;
        let (reg, score) = (vals(&out[0])?, vals(&out[1])?);
        let px = |v: f32, a: f32, pad: f32| ((v / PALM_IN as f32 + a) * PALM_IN as f32 - pad) / ratio;
        let mut found: Vec<(f32, [f32; 4], [[f32; 2]; 7])> = Vec::new();
        for (i, a) in self.anchors.iter().enumerate() {
            let s = 1.0 / (1.0 + (-score[i]).exp());
            if s < 0.5 {
                continue;
            }
            let r = &reg[i * 18..i * 18 + 18];
            let (cx, cy) = (px(r[0], a[0], pad_x), px(r[1], a[1], pad_y));
            let (w, h) = (r[2] / ratio, r[3] / ratio);
            let mut k = [[0.0; 2]; 7];
            for (j, p) in k.iter_mut().enumerate() {
                *p = [px(r[4 + 2 * j], a[0], pad_x), px(r[5 + 2 * j], a[1], pad_y)];
            }
            found.push((s, [cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0], k));
        }
        found.sort_by(|a, b| b.0.total_cmp(&a.0));
        let mut keep: Vec<([f32; 4], [[f32; 2]; 7])> = Vec::new();
        for (_, b, k) in found {
            if keep.len() < 2 && keep.iter().all(|(o, _)| iou(&b, o) <= 0.3) {
                keep.push((b, k));
            }
        }
        Ok(keep.into_iter().map(|(_, k)| k).collect())
    }

    /// 21 landmarks (pixels, z scaled alike) and handedness from a palm's 7 key points; `None` below 0.8 confidence.
    fn landmarks(&self, f: &Frame, palm: &[[f32; 2]; 7]) -> TractResult<Option<(bool, [Pt; 21])>> {
        // Crop frame: v points from the middle-finger base to the wrist (the hand upright), u to its right.
        let d = [palm[2][0] - palm[0][0], palm[2][1] - palm[0][1]];
        let n = d[0].hypot(d[1]).max(1e-3);
        let ev = [-d[0] / n, -d[1] / n];
        let eu = [ev[1], -ev[0]];
        let (mut lo, mut hi) = ([f32::MAX; 2], [f32::MIN; 2]);
        for p in palm {
            let uv = [p[0] * eu[0] + p[1] * eu[1], p[0] * ev[0] + p[1] * ev[1]];
            for c in 0..2 {
                lo[c] = lo[c].min(uv[c]);
                hi[c] = hi[c].max(uv[c]);
            }
        }
        let (w, h) = (hi[0] - lo[0], hi[1] - lo[1]);
        let (cu, cv) = ((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0 - 0.4 * h); // shift (0, -0.4), enlarge 3×
        let side = w.max(h) * 3.0;
        let at = |u: f32, v: f32| {
            let (a, b) = (cu + (u - 0.5) * side, cv + (v - 0.5) * side);
            [a * eu[0] + b * ev[0], a * eu[1] + b * ev[1]]
        };
        let input = Tensor::from(tract_ndarray::Array4::from_shape_fn((1, POSE_IN, POSE_IN, 3), |(_, y, x, c)| {
            let p = at((x as f32 + 0.5) / POSE_IN as f32, (y as f32 + 0.5) / POSE_IN as f32);
            f.sample(p[0] - 0.5, p[1] - 0.5)[c]
        }));
        let out = self.pose.run(tvec!(input.into()))?;
        let (lm, conf, right) = (vals(&out[0])?, vals(&out[1])?[0], vals(&out[2])?[0]);
        if conf < 0.8 {
            return Ok(None);
        }
        let mut pts = [[0.0; 3]; 21];
        for (i, p) in pts.iter_mut().enumerate() {
            let xy = at(lm[i * 3] / POSE_IN as f32, lm[i * 3 + 1] / POSE_IN as f32);
            *p = [xy[0], xy[1], lm[i * 3 + 2] * side / POSE_IN as f32];
        }
        Ok(Some((right > 0.5, pts)))
    }

    /// The hands of one frame (at most two), normalised to 0..1 of the frame, x mirrored when asked. A hand found in
    /// the last frame is followed from its own landmarks; the detector runs when none is followed, and every tenth
    /// frame while fewer than two are.
    pub fn hands(&mut self, f: &Frame, mirror: bool) -> Result<Vec<Hand>, String> {
        let err = |e: TractError| format!("hand model failed: {e}");
        self.frame += 1;
        let mut palms = std::mem::take(&mut self.tracked);
        if palms.is_empty() || (palms.len() < 2 && self.frame.is_multiple_of(10)) {
            for p in self.palms(f).map_err(err)? {
                // A detection on a hand already followed is the same hand.
                let near = palms.iter().any(|q| (p[0][0] - q[0][0]).hypot(p[0][1] - q[0][1]) < (q[0][0] - q[2][0]).hypot(q[0][1] - q[2][1]));
                if !near && palms.len() < 2 {
                    palms.push(p);
                }
            }
        }
        let mut hands = Vec::new();
        for p in palms {
            let Some((right, pts)) = self.landmarks(f, &p).map_err(err)? else { continue };
            self.tracked.push([0, 5, 9, 13, 17, 1, 2].map(|i| [pts[i][0], pts[i][1]]));
            let points = pts.map(|[x, y, z]| {
                let x = x / f.w as f32;
                [if mirror { 1.0 - x } else { x }, y / f.h as f32, z / f.w as f32]
            });
            hands.push(Hand { right, points });
        }
        Ok(hands)
    }
}

fn vals(t: &TValue) -> TractResult<Vec<f32>> {
    Ok(t.to_plain_array_view::<f32>()?.iter().copied().collect())
}

fn iou(a: &[f32; 4], b: &[f32; 4]) -> f32 {
    let w = (a[2].min(b[2]) - a[0].max(b[0])).max(0.0);
    let h = (a[3].min(b[3]) - a[1].max(b[1])).max(0.0);
    let inter = w * h;
    let area = |r: &[f32; 4]| (r[2] - r[0]) * (r[3] - r[1]);
    inter / (area(a) + area(b) - inter).max(1e-6)
}
