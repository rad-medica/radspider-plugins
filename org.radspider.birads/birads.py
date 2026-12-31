"""BI-RADS structured breast report: exam, breast composition, up to four findings described with the BI-RADS
lexicon (mammography, ultrasound, MRI), the reader's assessment category per finding, the overall assessment, its
management and likelihood of malignancy. BI-RADS has no scoring algorithm: every category is the reader's choice; the
plugin only applies the ACR hierarchy for the overall assessment and the standard wording.

Findings are drawn on a schematic of both breasts (sketch); the breast, clock position and retroareolar site come
from where the mark sits. The viewer holds the marks; each mark's descriptors live in its ``data``, edited through
controls named <key>_<mark id> that every run writes back into their mark. The report is a two-column table; *Copy
table* puts it on the clipboard as tab-separated lines."""

import math

import radspider_plugin as rp

W, H = 460, 270  # schematic units: both breasts facing the reader, the right one on the left
BREASTS = (120, 340)  # centre x of the right and left breast (y 140, radius 100)
CY, RADIUS, NIPPLE = 140, 100, 10  # a mark within NIPPLE units of the centre is retroareolar

MAMMO, US, BOTH, MRI = rp.tr("Mammography"), rp.tr("Ultrasound"), rp.tr("Mammography and ultrasound"), rp.tr("MRI")
MODALITIES = [MAMMO, US, BOTH, MRI]
INDICATIONS = [rp.tr("Screening"), rp.tr("Diagnostic"), rp.tr("Follow-up"), rp.tr("Staging of known cancer")]
SIDES = [rp.tr("Bilateral"), rp.tr("Right"), rp.tr("Left")]
COMPOSITION = [
    rp.tr("a. The breasts are almost entirely fatty"),
    rp.tr("b. There are scattered areas of fibroglandular density"),
    rp.tr("c. The breasts are heterogeneously dense, which may obscure small masses"),
    rp.tr("d. The breasts are extremely dense, which lowers the sensitivity of mammography"),
]
ECHOTEXTURE = [
    rp.tr("Homogeneous background echotexture: fat"),
    rp.tr("Homogeneous background echotexture: fibroglandular"),
    rp.tr("Heterogeneous background echotexture"),
]
FGT = [
    rp.tr("a. Almost entirely fat"),
    rp.tr("b. Scattered fibroglandular tissue"),
    rp.tr("c. Heterogeneous fibroglandular tissue"),
    rp.tr("d. Extreme fibroglandular tissue"),
]
BPE = [rp.tr("Minimal"), rp.tr("Mild"), rp.tr("Moderate"), rp.tr("Marked")]

MASS, CALC, NME = rp.tr("Mass"), rp.tr("Calcifications"), rp.tr("Non-mass enhancement")
FINDING_TYPES = [
    MASS,
    CALC,
    rp.tr("Asymmetry"),
    rp.tr("Focal asymmetry"),
    rp.tr("Global asymmetry"),
    rp.tr("Developing asymmetry"),
    rp.tr("Architectural distortion"),
    rp.tr("Focus"),
    NME,
    rp.tr("Simple cyst"),
    rp.tr("Complicated cyst"),
    rp.tr("Clustered microcysts"),
    rp.tr("Intramammary lymph node"),
    rp.tr("Axillary lymph node"),
    rp.tr("Skin lesion"),
    rp.tr("Solitary dilated duct"),
]
FINDING_SIDES = [rp.tr("Right"), rp.tr("Left")]
RETROAREOLAR = rp.tr("Retroareolar")  # clock positions stay plain "h:00" text
DEPTHS = [rp.tr("Not stated"), rp.tr("Anterior third"), rp.tr("Middle third"), rp.tr("Posterior third")]

SHAPE = [rp.tr("Oval"), rp.tr("Round"), rp.tr("Irregular")]
MARGIN = {
    "mammo": [
        rp.tr("Circumscribed"),
        rp.tr("Obscured"),
        rp.tr("Microlobulated"),
        rp.tr("Indistinct"),
        rp.tr("Spiculated"),
    ],
    "us": [rp.tr("Circumscribed"), rp.tr("Indistinct"), rp.tr("Angular"), rp.tr("Microlobulated"), rp.tr("Spiculated")],
    "both": [
        rp.tr("Circumscribed"),
        rp.tr("Obscured"),
        rp.tr("Indistinct"),
        rp.tr("Angular"),
        rp.tr("Microlobulated"),
        rp.tr("Spiculated"),
    ],
    "mri": [rp.tr("Circumscribed"), rp.tr("Irregular"), rp.tr("Spiculated")],
}
DENSITY = [rp.tr("Equal density"), rp.tr("High density"), rp.tr("Low density"), rp.tr("Fat-containing")]
ORIENTATION = [rp.tr("Parallel"), rp.tr("Not parallel")]
ECHO = [
    rp.tr("Anechoic"),
    rp.tr("Hyperechoic"),
    rp.tr("Complex cystic and solid"),
    rp.tr("Hypoechoic"),
    rp.tr("Isoechoic"),
    rp.tr("Heterogeneous"),
]
POSTERIOR = [
    rp.tr("No posterior features"),
    rp.tr("Posterior enhancement"),
    rp.tr("Posterior shadowing"),
    rp.tr("Combined posterior pattern"),
]
MASS_ENHANCEMENT = [
    rp.tr("Homogeneous"),
    rp.tr("Heterogeneous"),
    rp.tr("Rim enhancement"),
    rp.tr("Dark internal septations"),
]
MORPHOLOGY = [
    rp.tr("Typically benign: skin"),
    rp.tr("Typically benign: vascular"),
    rp.tr("Typically benign: coarse or popcorn-like"),
    rp.tr("Typically benign: large rod-like"),
    rp.tr("Typically benign: round"),
    rp.tr("Typically benign: rim"),
    rp.tr("Typically benign: dystrophic"),
    rp.tr("Typically benign: milk of calcium"),
    rp.tr("Typically benign: suture"),
    rp.tr("Suspicious: amorphous"),
    rp.tr("Suspicious: coarse heterogeneous"),
    rp.tr("Suspicious: fine pleomorphic"),
    rp.tr("Suspicious: fine linear or fine-linear branching"),
]
DISTRIBUTION = [rp.tr("Grouped"), rp.tr("Diffuse"), rp.tr("Regional"), rp.tr("Linear"), rp.tr("Segmental")]
NME_DISTRIBUTION = [
    rp.tr("Focal"),
    rp.tr("Linear"),
    rp.tr("Segmental"),
    rp.tr("Regional"),
    rp.tr("Multiple regions"),
    rp.tr("Diffuse"),
]
NME_ENHANCEMENT = [rp.tr("Homogeneous"), rp.tr("Heterogeneous"), rp.tr("Clumped"), rp.tr("Clustered ring")]
INITIAL = [rp.tr("Not assessed"), rp.tr("Slow"), rp.tr("Medium"), rp.tr("Fast")]
DELAYED = [rp.tr("Not assessed"), rp.tr("Persistent"), rp.tr("Plateau"), rp.tr("Washout")]

# (option, management, likelihood of malignancy), ACR BI-RADS Atlas 5th edition (2013), assessment categories.
CATEGORIES = {
    "0": (
        rp.tr("BI-RADS 0: incomplete, needs additional imaging evaluation and/or prior examinations for comparison"),
        rp.tr("Recall for additional imaging and/or comparison with prior examination(s)"),
        rp.tr("Not applicable"),
    ),
    "1": (rp.tr("BI-RADS 1: negative"), rp.tr("Routine screening"), rp.tr("Essentially 0%")),
    "2": (rp.tr("BI-RADS 2: benign"), rp.tr("Routine screening"), rp.tr("Essentially 0%")),
    "3": (
        rp.tr("BI-RADS 3: probably benign"),
        rp.tr("Short-interval (6-month) follow-up or continued surveillance"),
        rp.tr("More than 0% but 2% or less"),
    ),
    "4": (rp.tr("BI-RADS 4: suspicious"), rp.tr("Tissue diagnosis"), rp.tr("More than 2% but less than 95%")),
    "4A": (rp.tr("BI-RADS 4A: low suspicion for malignancy"), rp.tr("Tissue diagnosis"), rp.tr("More than 2% to 10%")),
    "4B": (
        rp.tr("BI-RADS 4B: moderate suspicion for malignancy"),
        rp.tr("Tissue diagnosis"),
        rp.tr("More than 10% to 50%"),
    ),
    "4C": (
        rp.tr("BI-RADS 4C: high suspicion for malignancy"),
        rp.tr("Tissue diagnosis"),
        rp.tr("More than 50% to less than 95%"),
    ),
    "5": (rp.tr("BI-RADS 5: highly suggestive of malignancy"), rp.tr("Tissue diagnosis"), rp.tr("95% or more")),
    "6": (
        rp.tr("BI-RADS 6: known biopsy-proven malignancy"),
        rp.tr("Surgical excision when clinically appropriate"),
        rp.tr("Not applicable"),
    ),
}
# The ACR order for the overall assessment, least to most worrying: 1, 2, 3, 6, 0, 4, 5 (4A < 4B < 4C).
HIERARCHY = ["1", "2", "3", "6", "0", "4A", "4", "4B", "4C", "5"]
HIGHEST = rp.tr("Highest of the findings")
NOT_ASSIGNED = rp.tr("Not assigned")


def codes(modality):
    """The categories offered: BI-RADS subdivides 4 into 4A-4C for mammography and ultrasound, not for MRI."""
    return [c for c in CATEGORIES if (c == "4") == (modality == "mri") or not c.startswith("4")]


def overall(categories):
    """The overall assessment of the findings' categories (ACR hierarchy); "1" without findings, None while a finding
    has no category (None)."""
    if None in categories:
        return None
    return max(categories, key=HIERARCHY.index, default="1")


def pick(c, name, options):
    """The option whose English id `c` holds for `name`, else the first."""
    return next((o for o in options if str(o) == c.get(name)), options[0])


def kind(modality):
    return {str(MAMMO): "mammo", str(US): "us", str(BOTH): "both", str(MRI): "mri"}[str(modality)]


def locate(x, y):
    """(breast index 0 right / 1 left, clock position "h:00" or RETROAREOLAR) of a schematic point, else None. Clock
    as the reader faces the patient: 12 up, 3 to the reader's right on both breasts."""
    for side, cx in enumerate(BREASTS):
        dx, dy = x - cx, y - CY
        d = math.hypot(dx, dy)
        if d <= RADIUS:
            if d < NIPPLE:
                return side, RETROAREOLAR
            return side, "%d:00" % (round(math.degrees(math.atan2(dx, -dy)) % 360 / 30) % 12 or 12)
    return None


def encode(value):
    """A control value as mark data: one-line strings."""
    return "%g" % value if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)


DATA_KEYS = ["type", "depth", "nipple", "size", "shape", "margin", "density", "orient", "echo", "post", "inner", "morph",
             "dist", "nmedist", "nmeinner", "initial", "delayed", "notes", "cat"]


class Form:
    """Controls built from `c` (ctx.controls, or a mark's data with controls named <key><suffix>) and the report rows
    they produce, in the same order, appended to `rows`."""

    def __init__(self, c, rows, suffix=""):
        self.c, self.rows, self.suffix = c, rows, suffix

    def choice(self, name, label, options, report=None):
        value = pick(self.c, name, options)
        if report is not False:
            self.rows.append([report or label, value])
        return rp.Choice(name + self.suffix, label, options, str(value)), value

    def number(self, name, label, unit, lo, hi, step):
        try:
            value = min(max(float(self.c.get(name, 0.0)), lo), hi)
        except (TypeError, ValueError):
            value = 0.0
        if value > 0:
            self.rows.append([label, "%g %s" % (round(value, 1), unit)])
        return rp.Number(name + self.suffix, label, value, min=lo, max=hi, step=step), value

    def text(self, name, label, max_length=500):
        value = str(self.c.get(name, "")).strip()
        if value:
            self.rows.append([label, value])
        return rp.TextField(name + self.suffix, label, value, max_length=max_length)


def finding(f, n, where, mod):
    """The editor controls of one finding (they fill `f.rows`) and its category code; `where` from locate()."""
    blocks = []
    ctl, ftype = f.choice("type", rp.tr("Finding"), FINDING_TYPES, rp.tr("Finding {n}", n=n))
    blocks.append(ctl)
    f.rows += [[rp.tr("Breast"), FINDING_SIDES[where[0]]], [rp.tr("Location"), where[1]]]
    blocks.append(
        rp.Row(
            [
                f.choice("depth", rp.tr("Depth"), DEPTHS)[0],
                f.number("nipple", rp.tr("Distance from the nipple"), "cm", 0, 30, 0.5)[0],
                f.number("size", rp.tr("Largest diameter"), "mm", 0, 300, 1)[0],
            ]
        )
    )
    mammo, us, mri = mod in ("mammo", "both"), mod in ("us", "both"), mod == "mri"
    described = []
    if str(ftype) == str(MASS):
        described += [
            f.choice("shape", rp.tr("Shape"), SHAPE)[0],
            f.choice("margin", rp.tr("Margin"), MARGIN[mod])[0],
        ]
        if mammo:
            described.append(f.choice("density", rp.tr("Density"), DENSITY)[0])
        if us:
            described += [
                f.choice("orient", rp.tr("Orientation"), ORIENTATION)[0],
                f.choice("echo", rp.tr("Echo pattern"), ECHO)[0],
                f.choice("post", rp.tr("Posterior features"), POSTERIOR)[0],
            ]
        if mri:
            described.append(f.choice("inner", rp.tr("Internal enhancement"), MASS_ENHANCEMENT)[0])
    elif str(ftype) == str(CALC):
        described += [
            f.choice("morph", rp.tr("Morphology"), MORPHOLOGY)[0],
            f.choice("dist", rp.tr("Distribution"), DISTRIBUTION)[0],
        ]
    elif str(ftype) == str(NME):
        described += [
            f.choice("nmedist", rp.tr("Distribution"), NME_DISTRIBUTION)[0],
            f.choice("nmeinner", rp.tr("Internal enhancement"), NME_ENHANCEMENT)[0],
        ]
    if mri and str(ftype) in (str(MASS), str(NME), "Focus"):
        described += [
            f.choice("initial", rp.tr("Kinetics: initial phase"), INITIAL)[0],
            f.choice("delayed", rp.tr("Kinetics: delayed phase"), DELAYED)[0],
        ]
    if described:
        blocks.append(
            rp.Section(rp.tr("Descriptors"), [rp.Row(described[k : k + 3]) for k in range(0, len(described), 3)])
        )
    blocks.append(f.text("notes", rp.tr("Associated features and notes"), 200))  # mark data values hold 200
    options = [NOT_ASSIGNED] + [CATEGORIES[k][0] for k in codes(mod)]
    ctl, cat = f.choice("cat", rp.tr("Assessment"), options, rp.tr("BI-RADS"))
    blocks.append(ctl)
    return blocks, next((k for k in CATEGORIES if CATEGORIES[k][0] is cat), None)


def schematic():
    """Both breasts with their clock axes, the inner ring and the nipple; clock numbers and breast names."""
    shapes = []
    for cx, name in zip(BREASTS, (rp.tr("Right breast"), rp.tr("Left breast"))):
        shapes += [
            {"kind": "ellipse", "x": cx, "y": CY, "rx": RADIUS, "ry": RADIUS, "style": "area"},
            {"kind": "line", "points": [[cx, CY - RADIUS], [cx, CY + RADIUS]], "style": "guide"},
            {"kind": "line", "points": [[cx - RADIUS, CY], [cx + RADIUS, CY]], "style": "guide"},
            {"kind": "ellipse", "x": cx, "y": CY, "rx": 50, "ry": 50, "style": "guide"},
            {"kind": "ellipse", "x": cx, "y": CY, "rx": 7, "ry": 7, "style": "line"},
            {"kind": "text", "x": cx, "y": 20, "text": name, "style": "label", "size": 12},
        ]
        shapes += [{"kind": "text", "x": x, "y": y, "text": t, "style": "muted", "size": 10}
                   for x, y, t in ((cx, 32, "12"), (cx + 108, CY, "3"), (cx, 252, "6"), (cx - 108, CY, "9"))]
    return shapes


TONES = {"0": "warn", "1": "ok", "2": "ok", "3": "warn", "6": "error"}  # 4, 4A-4C, 5: error


@rp.tool("report")
def report(volume, ctx):
    c = ctx.controls
    rows = []
    f = Form(c, rows)
    ctl_mod, modality = f.choice("modality", rp.tr("Exam"), MODALITIES)
    mod = kind(modality)
    head = [
        rp.Row(
            [
                ctl_mod,
                f.choice("indication", rp.tr("Indication"), INDICATIONS)[0],
                f.choice("side", rp.tr("Breasts"), SIDES)[0],
            ]
        )
    ]
    if mod in ("mammo", "both"):
        head.append(f.choice("composition", rp.tr("Breast composition"), COMPOSITION)[0])
    if mod in ("us", "both"):
        head.append(f.choice("echotexture", rp.tr("Tissue composition (ultrasound)"), ECHOTEXTURE)[0])
    if mod == "mri":
        head.append(
            rp.Row(
                [
                    f.choice("fgt", rp.tr("Fibroglandular tissue"), FGT)[0],
                    f.choice("bpe", rp.tr("Background parenchymal enhancement"), BPE)[0],
                ]
            )
        )

    sketch = c.get("breasts") or {"marks": [], "selected": None}
    marks = sorted(sketch.get("marks", []), key=lambda m: m["id"])
    if ctx.event == "delete":
        marks = [m for m in marks if m["id"] != sketch.get("selected")]
    selected = next((m for m in marks if m["id"] == sketch.get("selected")), None)
    found, editor, outside, n = [], [], False, 0
    for m in marks:
        named = {k: c["%s_%d" % (k, m["id"])] for k in DATA_KEYS if "%s_%d" % (k, m["id"]) in c}
        if named:  # editor controls of this mark were on screen: they hold its descriptors
            m["data"] = {k: encode(v) for k, v in named.items()}
        where = locate(m["x"], m["y"])
        if where is None:
            outside = True
            m["label"], m["tone"], m["title"] = "?", "muted", None
            continue
        n += 1
        blocks, code = finding(Form(m.setdefault("data", {}), rows, "_%d" % m["id"]), n, where, mod)
        found.append(code)
        m["label"] = ("F%d %s" % (n, code or "")).strip()
        m["tone"] = "accent" if code is None else TONES.get(code, "error")
        m["title"] = rp.tr("Finding {n}", n=n)
        if m is selected:
            editor = blocks
    if not n:
        rows.append([rp.tr("Findings"), rp.tr("None")])

    auto = overall(found)
    options = [HIGHEST] + [CATEGORIES[k][0] for k in codes(mod)]
    final = pick(c, "overall", options)
    code = auto if final is HIGHEST else next(k for k in CATEGORIES if CATEGORIES[k][0] is final)
    if code not in codes(mod):  # a category of another modality left from before the exam changed
        code = auto
    if code is None:
        rows.append([rp.tr("Overall assessment"), rp.tr("Not assigned: a finding has no category yet")])
    else:
        name, management, likelihood = CATEGORIES[code]
        rows += [
            [rp.tr("Overall assessment"), name],
            [rp.tr("Management"), management],
            [rp.tr("Likelihood of malignancy"), likelihood],
        ]

    value = {"marks": [{k: m[k] for k in ("id", "x", "y", "r", "label", "tone", "form", "data") if k in m}
                       for m in marks],
             "selected": selected["id"] if selected is not None else None}
    blocks = head + [
        rp.Sketch("breasts", rp.tr("Findings"), W, H, schematic(), value=value, max_marks=16),
        rp.Label(rp.tr("Drag on a breast to draw a finding; click a mark to describe it."), weak=True),
    ]
    if outside:
        blocks.append(rp.Note(rp.tr("A mark outside the breasts is not reported: move it or delete it."), "warn"))
    if selected is not None:
        blocks.append(rp.Card(editor, title=selected["title"] or rp.tr("Outside the schematic"),
                              icon="circle" if selected["title"] else "question",
                              actions=[rp.Button("delete", rp.tr("Delete"), icon="trash")]))
    blocks += [
        rp.Separator(),
        rp.Choice("overall", rp.tr("Overall assessment"), options, str(final)),
        f.text("comment", rp.tr("Comment")),
        rp.Card(([] if code is None else [rp.Value(rp.tr("Overall assessment"), CATEGORIES[code][0],
                                                   tone=TONES.get(code, "error"))]) + [rp.Table(rows)],
                title=rp.tr("Report"), icon="clipboard-text"),
        rp.Label(
            rp.tr(
                "Categories are the reader's choice; the overall assessment follows the ACR hierarchy "
                "(1, 2, 3, 6, 0, 4, 5). Lexicon and wording: ACR BI-RADS Atlas, 5th edition. Not a medical "
                "device: check every line before signing."
            ),
            weak=True,
        ),
    ]
    return rp.Result(windows=[rp.Window("main", rp.tr("BI-RADS report"), blocks, size=(560, 900))])
