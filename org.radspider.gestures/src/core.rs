//! Everything between 21 landmarks per hand and the messages to the viewer: One-Euro filter, pose, state machine.
//! No camera, no model, no SDK: the replay test drives it with recorded landmarks.

use serde_json::Value;

/// A landmark: x, y in 0..1 of the frame (x already mirrored when asked), z relative to the wrist.
pub type Pt = [f32; 3];

/// One hand: the model's handedness (used only to keep each hand's filter) and its 21 MediaPipe landmarks.
#[derive(Clone, Debug, PartialEq)]
pub struct Hand {
    pub right: bool,
    pub points: [Pt; 21],
}

/// A message for the viewer (main.rs sends it through the SDK; `--replay` prints it).
#[derive(Clone, Debug, PartialEq)]
pub enum Out {
    Action(String),
    Drag { tool: String, phase: &'static str, dx: f64, dy: f64 },
    Hud { state: &'static str, text: String, progress: Option<f64>, points: Vec<[f64; 2]>, bones: Vec<[usize; 2]> },
}

/// MediaPipe's 21 bones.
pub const BONES: [[usize; 2]; 21] = [
    [0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11], [11, 12], [9, 13],
    [13, 14], [14, 15], [15, 16], [13, 17], [17, 18], [18, 19], [19, 20], [0, 17],
];

const DEAD_ZONE: f32 = 0.02; // of the frame, before a drag starts
const STILL: f32 = 0.15; // frame widths per second: slower is "still" while engaging
const SWIPE: f32 = 1.5; // frame widths per second: faster, mostly horizontal, open hand = swipe
const SWIPE_PAUSE: f64 = 0.8; // s after a swipe without pan or another swipe
const FIST_HOLD: f64 = 1.0;
const V_HOLD: f64 = 0.5;
const LOST: f64 = 3.0; // s without a hand: paused
const HUD_EVERY: f64 = 1.0 / 15.0;

/// One-Euro filter (Casiez et al. 2012) on one value.
#[derive(Clone, Copy, Default)]
struct Euro {
    x: f32,
    dx: f32,
    t: f64,
    on: bool,
}

impl Euro {
    const MIN_CUTOFF: f32 = 1.0;
    const BETA: f32 = 20.0;
    const D_CUTOFF: f32 = 1.0;

    fn alpha(cutoff: f32, dt: f32) -> f32 {
        1.0 / (1.0 + 1.0 / (std::f32::consts::TAU * cutoff * dt))
    }

    fn filter(&mut self, v: f32, t: f64) -> f32 {
        if !self.on {
            *self = Euro { x: v, dx: 0.0, t, on: true };
            return v;
        }
        let dt = ((t - self.t) as f32).max(1e-3);
        self.dx += Self::alpha(Self::D_CUTOFF, dt) * ((v - self.x) / dt - self.dx);
        self.x += Self::alpha(Self::MIN_CUTOFF + Self::BETA * self.dx.abs(), dt) * (v - self.x);
        self.t = t;
        self.x
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Pose {
    Open,
    Fist,
    Index,
    Pinch,
    V,
    Other,
    TwoPinch,
}

fn d2(a: Pt, b: Pt) -> f32 {
    (a[0] - b[0]).hypot(a[1] - b[1])
}

fn mid(a: Pt, b: Pt) -> [f32; 2] {
    [(a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0]
}

pub fn pose(p: &[Pt; 21]) -> Pose {
    let palm = d2(p[0], p[9]).max(1e-4);
    // Pinch first: thumb and index tips together, the index not folded into a fist.
    if d2(p[4], p[8]) < 0.25 * palm && d2(p[0], p[8]) > palm {
        return Pose::Pinch;
    }
    let ext = |pip: usize, tip: usize| d2(p[0], p[tip]) > 1.15 * d2(p[0], p[pip]);
    match [ext(6, 8), ext(10, 12), ext(14, 16), ext(18, 20)] {
        [true, true, true, true] => Pose::Open,
        [false, false, false, false] => Pose::Fist,
        [true, false, false, false] => Pose::Index,
        [true, true, false, false] => Pose::V,
        _ => Pose::Other,
    }
}

/// What each pose does: a drag tool (`scroll`, `window`, `pan`, `zoom`, `rotate`) or `none`; `swipe` = `series`,
/// `viewport` or `none`; `v` = an action id or `none`.
#[derive(Clone, Debug, PartialEq)]
pub struct GestureMap {
    pub index: String,
    pub pinch: String,
    pub open: String,
    pub spread: String,
    pub swipe: String,
    pub v: String,
}

pub const DEFAULT_MAP: &str = "index=scroll pinch=window open=pan spread=zoom swipe=series v=open_mpr";
const TOOLS: [&str; 6] = ["scroll", "window", "pan", "zoom", "rotate", "none"];

impl GestureMap {
    pub fn parse(text: &str) -> Result<GestureMap, String> {
        Self::apply(Self::defaults(), text)
    }

    fn defaults() -> GestureMap {
        GestureMap {
            index: "scroll".into(),
            pinch: "window".into(),
            open: "pan".into(),
            spread: "zoom".into(),
            swipe: "series".into(),
            v: "open_mpr".into(),
        }
    }

    fn apply(mut m: GestureMap, text: &str) -> Result<GestureMap, String> {
        let fix = format!("Gesture map: write pose=target pairs, e.g. \"{DEFAULT_MAP}\"");
        for pair in text.split([' ', ',', ';']).filter(|s| !s.is_empty()) {
            let (k, v) = pair.split_once('=').ok_or_else(|| format!("{fix} (got {pair:?})"))?;
            let v = v.trim().to_string();
            let tool = |v: String| {
                if TOOLS.contains(&v.as_str()) { Ok(v) } else { Err(format!("{fix}: {k} takes one of {TOOLS:?}, got {v:?}")) }
            };
            match k.trim() {
                "index" => m.index = tool(v)?,
                "pinch" => m.pinch = tool(v)?,
                "open" => m.open = tool(v)?,
                "spread" => m.spread = tool(v)?,
                "swipe" if ["series", "viewport", "none"].contains(&v.as_str()) => m.swipe = v,
                "v" if !v.is_empty() => m.v = v,
                _ => return Err(format!("{fix} (got {pair:?})")),
            }
        }
        Ok(m)
    }
}

/// What the user set in the controller's params.
#[derive(Clone, Debug, PartialEq)]
pub struct Config {
    pub hold: f64,
    pub sensitivity: f64,
    pub map: GestureMap,
    /// The host has `next_series` / `previous_series`; otherwise a swipe is `next_viewport`.
    pub series: bool,
}

impl Config {
    /// From the `params` object (defaults for missing values, as the manifest declares them).
    pub fn from_params(p: &serde_json::Map<String, Value>, series: bool) -> Result<Config, String> {
        Ok(Config {
            hold: p.get("hold_time").and_then(Value::as_f64).unwrap_or(1.0),
            sensitivity: p.get("sensitivity").and_then(Value::as_f64).unwrap_or(1.0),
            map: GestureMap::parse(p.get("gesture_map").and_then(Value::as_str).unwrap_or(DEFAULT_MAP))?,
            series,
        })
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum State {
    Searching,
    Engaging(f64),
    Armed,
    Paused,
}

/// A drag that started (past the dead zone) or waits for it.
struct Drag {
    pose: Pose,
    tool: String,
    anchor: [f32; 2],
    last: [f32; 2],
    started: bool,
}

pub struct Machine {
    cfg: Config,
    state: State,
    rest: State, // Searching or Paused: where engaging falls back to
    filters: [Option<Box<[[Euro; 3]; 21]>>; 2],
    drag: Option<Drag>,
    since: Option<(Pose, f64)>, // current pose and when it began
    fired: bool,                // the held pose already fired (V)
    lost: Option<f64>,
    prev: Option<([f32; 2], f64)>, // primary palm centre, for speed
    swipe_until: f64,
    hud: (&'static str, String, f64),
}

fn centre(p: &[Pt; 21]) -> [f32; 2] {
    let ids = [0, 5, 9, 13, 17];
    let n = ids.len() as f32;
    [ids.iter().map(|&i| p[i][0]).sum::<f32>() / n, ids.iter().map(|&i| p[i][1]).sum::<f32>() / n]
}

impl Machine {
    pub fn new(cfg: Config) -> Machine {
        Machine {
            cfg,
            state: State::Searching,
            rest: State::Searching,
            filters: [None, None],
            drag: None,
            since: None,
            fired: false,
            lost: None,
            prev: None,
            swipe_until: 0.0,
            hud: ("", String::new(), f64::NEG_INFINITY),
        }
    }

    pub fn set_config(&mut self, cfg: Config) {
        self.cfg = cfg;
    }

    /// Ends a held drag (pause from the host, stop).
    pub fn release(&mut self, out: &mut Vec<Out>) {
        if let Some(d) = self.drag.take()
            && d.started
        {
            out.push(Out::Drag { tool: d.tool, phase: "end", dx: 0.0, dy: 0.0 });
        }
    }

    fn smooth(&mut self, t: f64, hands: &[Hand]) -> Vec<Hand> {
        let mut used = [false; 2];
        let mut res = Vec::new();
        for h in hands.iter().take(2) {
            let mut slot = usize::from(h.right);
            if used[slot] {
                slot = 1 - slot; // both reported as one side: the second takes the other filter
            }
            used[slot] = true;
            let f = self.filters[slot].get_or_insert_with(|| Box::new([[Euro::default(); 3]; 21]));
            let mut points = h.points;
            for (p, fl) in points.iter_mut().zip(f.iter_mut()) {
                for (v, e) in p.iter_mut().zip(fl.iter_mut()) {
                    *v = e.filter(*v, t);
                }
            }
            res.push(Hand { right: h.right, points });
        }
        for (slot, u) in used.iter().enumerate() {
            if !u {
                self.filters[slot] = None;
            }
        }
        res
    }

    /// One camera frame at `t` seconds.
    pub fn step(&mut self, t: f64, raw: &[Hand]) -> Vec<Out> {
        let hands = self.smooth(t, raw);
        let mut out = Vec::new();
        let text = self.react(t, &hands, &mut out);
        self.show(t, &hands, text, &mut out);
        out
    }

    fn react(&mut self, t: f64, hands: &[Hand], out: &mut Vec<Out>) -> String {
        // The nearest hand (largest palm) leads; a second one only counts for the two-hand pinch.
        let Some(lead) = hands.iter().max_by(|a, b| {
            d2(a.points[0], a.points[9]).total_cmp(&d2(b.points[0], b.points[9]))
        }) else {
            self.release(out);
            self.prev = None;
            self.since = None;
            let lost = *self.lost.get_or_insert(t);
            if self.state == State::Armed && t - lost >= LOST {
                self.state = State::Paused;
                self.rest = State::Paused;
            } else if let State::Engaging(_) = self.state {
                self.state = self.rest;
            }
            return self.idle_text();
        };
        self.lost = None;
        let c = centre(&lead.points);
        let v = match self.prev {
            Some((p, pt)) if t > pt => [(c[0] - p[0]) / (t - pt) as f32, (c[1] - p[1]) / (t - pt) as f32],
            _ => [0.0, 0.0],
        };
        self.prev = Some((c, t));
        let pose = if hands.len() == 2 && hands.iter().all(|h| pose(&h.points) == Pose::Pinch) {
            Pose::TwoPinch
        } else {
            pose(&lead.points)
        };
        let held = match self.since {
            Some((p, s)) if p == pose => t - s,
            _ => {
                self.since = Some((pose, t));
                self.fired = false;
                0.0
            }
        };

        if self.state != State::Armed {
            let still = pose == Pose::Open && v[0].hypot(v[1]) < STILL;
            match (self.state, still) {
                (State::Engaging(s), true) if t - s >= self.cfg.hold => {
                    self.state = State::Armed;
                    return "Ready".into();
                }
                (State::Engaging(_), true) => {}
                (_, true) => self.state = State::Engaging(t),
                (_, false) => self.state = self.rest,
            }
            return self.idle_text();
        }

        if self.drag.as_ref().is_some_and(|d| d.pose != pose) {
            self.release(out);
        }
        match pose {
            Pose::Fist if held >= FIST_HOLD => {
                self.state = State::Paused;
                self.rest = State::Paused;
                return self.idle_text();
            }
            Pose::V if held >= V_HOLD && !self.fired && self.cfg.map.v != "none" => {
                self.fired = true;
                out.push(Out::Action(self.cfg.map.v.clone()));
                return self.cfg.map.v.clone();
            }
            Pose::Open if v[0].abs() > SWIPE && v[0].abs() > 2.0 * v[1].abs() && t >= self.swipe_until => {
                self.release(out);
                self.swipe_until = t + SWIPE_PAUSE;
                let id = match (self.cfg.map.swipe.as_str(), self.cfg.series, v[0] > 0.0) {
                    ("none", ..) => return "Ready".into(),
                    ("series", true, true) => "next_series",
                    ("series", true, false) => "previous_series",
                    _ => "next_viewport",
                };
                out.push(Out::Action(id.into()));
                return id.into();
            }
            Pose::Open if t < self.swipe_until => return "Ready".into(),
            _ => {}
        }
        let (tool, at) = match pose {
            Pose::Index => (&self.cfg.map.index, [lead.points[8][0], lead.points[8][1]]),
            Pose::Pinch => (&self.cfg.map.pinch, mid(lead.points[4], lead.points[8])),
            Pose::Open => (&self.cfg.map.open, c),
            Pose::TwoPinch => {
                let a = mid(hands[0].points[4], hands[0].points[8]);
                let b = mid(hands[1].points[4], hands[1].points[8]);
                // The spread is the "position": its growth drives the zoom.
                (&self.cfg.map.spread, [0.0, (a[0] - b[0]).hypot(a[1] - b[1])])
            }
            _ => return "Ready".into(),
        };
        if tool == "none" {
            return "Ready".into();
        }
        let tool = tool.clone();
        let d = self.drag.get_or_insert(Drag { pose, tool: tool.clone(), anchor: at, last: at, started: false });
        if !d.started {
            if (at[0] - d.anchor[0]).hypot(at[1] - d.anchor[1]) <= DEAD_ZONE {
                return "Ready".into();
            }
            d.started = true;
            d.last = at;
            out.push(Out::Drag { tool: tool.clone(), phase: "start", dx: 0.0, dy: 0.0 });
            return tool;
        }
        let (mx, my) = ((at[0] - d.last[0]) as f64, (at[1] - d.last[1]) as f64);
        d.last = at;
        let k = self.cfg.sensitivity;
        let (dx, dy) = match (tool.as_str(), pose) {
            ("zoom", Pose::TwoPinch) => (0.0, -my * 400.0 * k), // spread = zoom in = negative dy
            ("zoom", _) => (0.0, my * 400.0 * k),
            ("scroll", _) => (0.0, my * 40.0 * k),
            _ => (mx * 800.0 * k, my * 800.0 * k),
        };
        if dx.abs() + dy.abs() > 1e-3 {
            out.push(Out::Drag { tool: tool.clone(), phase: "move", dx, dy });
        }
        tool
    }

    fn idle_text(&self) -> String {
        match self.state {
            State::Engaging(_) => "Hold still".into(),
            State::Armed => "Ready".into(),
            State::Paused => "Paused: hold an open hand to resume".into(),
            State::Searching => "Show an open hand".into(),
        }
    }

    fn show(&mut self, t: f64, hands: &[Hand], text: String, out: &mut Vec<Out>) {
        let (state, progress) = match self.state {
            State::Searching => ("searching", None),
            State::Engaging(s) => ("engaging", Some(((t - s) / self.cfg.hold).clamp(0.0, 1.0))),
            State::Armed if self.drag.as_ref().is_some_and(|d| d.started) => ("active", None),
            State::Armed => ("armed", None),
            State::Paused => ("paused", None),
        };
        if state == self.hud.0 && text == self.hud.1 && t - self.hud.2 < HUD_EVERY {
            return;
        }
        self.hud = (state, text.clone(), t);
        let mut points = Vec::new();
        let mut bones = Vec::new();
        for (i, h) in hands.iter().enumerate() {
            // 4:3 frame in a square: letterboxed, never pixels.
            points.extend(h.points.iter().map(|p| [f64::from(p[0]), 0.125 + 0.75 * f64::from(p[1])]));
            bones.extend(BONES.iter().map(|[a, b]| [a + 21 * i, b + 21 * i]));
        }
        out.push(Out::Hud { state, text, progress, points, bones });
    }
}

/// A replay file: one JSON object per line, `{"t": seconds, "hands": [{"right": bool, "points": [[x, y, z] × 21]}]}`.
pub fn parse_replay(text: &str) -> Result<Vec<(f64, Vec<Hand>)>, String> {
    let mut frames = Vec::new();
    for (n, line) in text.lines().enumerate().filter(|(_, l)| !l.trim().is_empty()) {
        let bad = |why: &str| format!("replay line {}: {why}", n + 1);
        let v: Value = serde_json::from_str(line).map_err(|e| bad(&e.to_string()))?;
        let t = v["t"].as_f64().ok_or_else(|| bad("no t"))?;
        let mut hands = Vec::new();
        for h in v["hands"].as_array().ok_or_else(|| bad("no hands"))? {
            let pts = h["points"].as_array().filter(|p| p.len() == 21).ok_or_else(|| bad("a hand needs 21 points"))?;
            let mut points = [[0.0; 3]; 21];
            for (dst, src) in points.iter_mut().zip(pts) {
                for (d, s) in dst.iter_mut().zip(src.as_array().ok_or_else(|| bad("a point is [x, y, z]"))?) {
                    *d = s.as_f64().ok_or_else(|| bad("a coordinate is a number"))? as f32;
                }
            }
            hands.push(Hand { right: h["right"].as_bool().unwrap_or(true), points });
        }
        frames.push((t, hands));
    }
    Ok(frames)
}

/// Every message a replay produces.
pub fn replay(text: &str, cfg: Config) -> Result<Vec<Out>, String> {
    let mut m = Machine::new(cfg);
    let mut out = Vec::new();
    for (t, hands) in parse_replay(text)? {
        out.extend(m.step(t, &hands));
    }
    m.release(&mut out);
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cfg(series: bool) -> Config {
        Config { hold: 1.0, sensitivity: 1.0, map: GestureMap::parse(DEFAULT_MAP).unwrap(), series }
    }

    /// Drags collapsed to "tool start", "tool +move" / "tool -move" (sign of the summed moves), "tool end"; actions
    /// by id; HUD states by name when they change.
    fn compact(out: &[Out]) -> Vec<String> {
        let mut seq: Vec<String> = Vec::new();
        let mut sum = (0.0, 0.0);
        let mut state = "";
        for o in out {
            match o {
                Out::Action(id) => seq.push(id.clone()),
                Out::Drag { tool, phase: "move", dx, dy } => {
                    sum.0 += dx;
                    sum.1 += dy;
                    let _ = tool;
                }
                Out::Drag { tool, phase, .. } => {
                    if *phase == "end" {
                        let (dx, dy) = sum;
                        let main = if dx.abs() > dy.abs() { ("x", dx) } else { ("y", dy) };
                        seq.push(format!("{tool} {}{}", if main.1 > 0.0 { "+" } else { "-" }, main.0));
                        sum = (0.0, 0.0);
                    }
                    seq.push(format!("{tool} {phase}"));
                }
                Out::Hud { state: s, .. } if *s != state => {
                    state = s;
                    seq.push(format!("[{s}]"));
                }
                Out::Hud { .. } => {}
            }
        }
        seq
    }

    const FIXTURE: &str = include_str!("../tests/replay.jsonl");

    #[test]
    fn replay_gives_the_expected_messages() {
        let got = compact(&replay(FIXTURE, cfg(true)).unwrap());
        let want = [
            "[searching]", "[engaging]", "[armed]",
            "scroll start", "[active]", "scroll +y", "scroll end", "[armed]",
            "window start", "[active]", "window +x", "window end", "[armed]",
            "pan start", "[active]", "pan -y", "pan end", "next_series", "[armed]",
            "open_mpr",
            "zoom start", "[active]", "zoom -y", "zoom end", "[armed]",
            "[paused]",
        ];
        assert_eq!(got, want, "\n{got:#?}");
    }

    #[test]
    fn swipe_falls_back_to_next_viewport() {
        let got = compact(&replay(FIXTURE, cfg(false)).unwrap());
        assert!(got.contains(&"next_viewport".to_string()) && !got.iter().any(|s| s.contains("series")));
    }

    #[test]
    fn hud_carries_a_normalised_skeleton() {
        for o in replay(FIXTURE, cfg(true)).unwrap() {
            if let Out::Hud { points, bones, .. } = o {
                assert!(points.len() <= 64 && bones.len() <= 128);
                assert!(points.iter().flatten().all(|v| (0.0..=1.0).contains(v)));
                assert!(bones.iter().flatten().all(|&i| i < points.len()));
            }
        }
    }

    #[test]
    fn map_parses_and_explains_errors() {
        let m = GestureMap::parse("pinch=pan swipe=viewport v=none").unwrap();
        assert_eq!((m.pinch.as_str(), m.swipe.as_str(), m.v.as_str(), m.index.as_str()), ("pan", "viewport", "none", "scroll"));
        assert!(GestureMap::parse("pinch=fly").unwrap_err().contains("pinch takes one of"));
        assert!(GestureMap::parse("wave").unwrap_err().contains("pose=target"));
    }

    #[test]
    fn one_euro_follows_a_step_and_damps_jitter() {
        let mut e = Euro::default();
        let mut x = 0.0;
        for i in 0..30 {
            x = e.filter(if i % 2 == 0 { 0.501 } else { 0.499 }, f64::from(i) / 30.0);
        }
        assert!((x - 0.5).abs() < 0.001);
        for i in 30..60 {
            x = e.filter(0.8, f64::from(i) / 30.0);
        }
        assert!((x - 0.8).abs() < 0.01);
    }
}
