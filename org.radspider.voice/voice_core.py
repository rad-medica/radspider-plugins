"""Phrases to viewer commands, Vosk grammar, model files. No radspider SDK here: the tests and ``--replay`` use it alone.

``python voice_core.py --replay <wav> --model <model dir> [--lang es]`` prints the commands a 16 kHz mono WAV gives.
"""

import hashlib
import json
import os
import re
import tomllib
import unicodedata
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))

# The only two models: both Apache 2.0 on alphacephei.com/vosk/models (most others there are AGPL, LGPL or NC).
MODELS = {
    "es-small": ("vosk-model-small-es-0.42", "es", 39817833,
                 "09b239888f633ef2f0b4e09736e3d9936acfd810bc65d53fad45261762c6511f"),
    "en-small": ("vosk-model-small-en-us-0.15", "en", 41205931,
                 "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"),
}
URL = "https://alphacephei.com/vosk/models/%s.zip"
MAX_REPEAT = 50


def cache_dir():
    d = os.environ.get("RADSPIDER_VOICE_DIR") or os.path.join(os.path.expanduser("~"), ".cache", "radspider", "voice")
    os.makedirs(d, exist_ok=True)
    return d


def model_dir(key):
    """Where a model is unpacked; it may not be there yet."""
    return os.path.join(cache_dir(), MODELS[key][0])


def installed(key):
    return os.path.isfile(os.path.join(model_dir(key), "am", "final.mdl"))


def download(key, progress=lambda f: None):
    """Downloads the model's zip, checks the pinned SHA-256 before unpacking, unpacks it into the cache."""
    name, _, size, sha = MODELS[key]
    part = os.path.join(cache_dir(), name + ".zip.part")
    h = hashlib.sha256()
    with urllib.request.urlopen(URL % name, timeout=60) as r, open(part, "wb") as f:
        done = 0
        while chunk := r.read(1 << 20):
            h.update(chunk)
            f.write(chunk)
            done += len(chunk)
            progress(min(done / size, 1.0))
    if h.hexdigest() != sha:
        os.remove(part)
        raise ValueError("The downloaded %s does not match its pinned SHA-256 (got %s); nothing was unpacked"
                         % (name, h.hexdigest()))
    with zipfile.ZipFile(part) as z:
        root = os.path.realpath(cache_dir())
        for m in z.namelist():  # a member outside the cache folder is refused, not written
            if not os.path.realpath(os.path.join(root, m)).startswith(root + os.sep) or not m.startswith(name + "/"):
                raise ValueError("Unexpected file %r in %s.zip; nothing was unpacked" % (m, name))
        z.extractall(root)
    os.remove(part)


def delete(key):
    import shutil

    shutil.rmtree(model_dir(key), ignore_errors=True)


def normalise(text):
    """Lower case, letters and spaces only, accents kept (Vosk's Spanish words carry them)."""
    text = unicodedata.normalize("NFC", text.lower())
    return " ".join(re.sub(r"[^\w\s]|\d|_", " ", text).split())


def load_table(lang, extra=""):
    """The phrase table of ``lang`` (``es`` or ``en``) plus the user's ``phrase = target`` additions (one per line or
    ``;``-separated)."""
    with open(os.path.join(HERE, "phrases", lang + ".toml"), "rb") as f:
        table = tomllib.load(f)
    for item in re.split(r"[;\n]", extra or ""):
        if not item.strip():
            continue
        phrase, sep, target = item.partition("=")
        if not sep or not normalise(phrase) or not target.strip():
            raise ValueError("Phrase additions: write phrase = command id, separated by ';' (got %r)" % item.strip())
        table["phrases"][normalise(phrase)] = target.strip()
    return table


class Commands:
    """What the user can say now: the phrase table filtered by the host's ``vocabulary`` and ``drag_tools``, plus the
    vocabulary's own labels. ``never`` commands are not in the vocabulary, so they never reach the grammar."""

    def __init__(self, table, vocabulary, drag_tools, prefix=False):
        self.table = table
        self.prefix = normalise(table["prefix"]) if prefix else ""
        words = {w["id"]: w for w in vocabulary}
        presets = {re.split(r"\s*\(", w["label"])[0].strip().lower(): i for i, w in words.items() if i.startswith("preset.")}
        self.say = {}  # phrase -> (kind, value, class)
        for phrase, target in table["phrases"].items():
            phrase = normalise(phrase)
            if target == "help":
                self.say[phrase] = ("help", None, "allowed")
            elif target.startswith("preset:"):
                i = presets.get(target[7:].lower())
                if i:
                    self.say[phrase] = ("action", i, words[i]["class"])
            elif target.startswith("drag:"):
                _, tool, dx, dy = target.split(":")
                if tool in drag_tools:
                    self.say[phrase] = ("drag", (tool, float(dx), float(dy)), "allowed")
            elif target in words:
                self.say[phrase] = ("action", target, words[target]["class"])
        for i, w in words.items():
            label = normalise(re.split(r"\s*\(", w["label"])[0])
            if label and label not in self.say:
                self.say[label] = ("action", i, w["class"])
        self.numbers = [normalise(n) for n in table["numbers"]]
        self.repeatable = [normalise(r) for r in table["repeatable"] if normalise(r) in self.say]
        self.yes = [normalise(w) for w in table["yes"]]
        self.no = [normalise(w) for w in table["no"]]

    def grammar(self):
        """The Vosk grammar: every phrase (with the prefix when it is on), numbered repeats, and ``[unk]``."""
        phrases = list(self.say) + ["%s %s" % (r, n) for r in self.repeatable for n in self.numbers]
        p = self.prefix + " " if self.prefix else ""
        return sorted(p + x for x in phrases) + ["[unk]"]

    def answer_grammar(self):
        p = self.prefix + " " if self.prefix else ""
        return [p + w for w in self.yes + self.no] + ["[unk]"]

    def parse(self, text):
        """``(kind, value, class, repeat)`` for recognised text, ``None`` when not understood. Kinds: ``action``,
        ``drag``, ``help``. Without the prefix (when it is on) the text is ignored: ``("ignore", …)``."""
        text = normalise(text)
        if self.prefix:
            if not text.startswith(self.prefix + " "):
                return ("ignore", None, None, 1)
            text = text[len(self.prefix) + 1:]
        if text in self.say:
            return self.say[text] + (1,)
        head, _, last = text.rpartition(" ")
        if head in self.repeatable and last in self.numbers:
            return self.say[head] + (min(self.numbers.index(last) + 1, MAX_REPEAT),)
        return None

    def answer(self, text):
        """True for yes, False for no, None otherwise."""
        text = normalise(text)
        if self.prefix and text.startswith(self.prefix + " "):
            text = text[len(self.prefix) + 1:]
        return True if text in self.yes else False if text in self.no else None

    def help(self):
        return ", ".join(sorted(p for p, (kind, _, _) in self.say.items() if kind != "help")[:40])


def recognise(model_path, grammar, pcm_chunks):
    """Texts Vosk recognises in 16 kHz mono 16-bit PCM chunks, one per utterance (``[unk]`` and silence dropped)."""
    import vosk

    vosk.SetLogLevel(-1)
    rec = vosk.KaldiRecognizer(vosk.Model(model_path), 16000, json.dumps(grammar, ensure_ascii=False))
    texts = []
    for chunk in pcm_chunks:
        if rec.AcceptWaveform(chunk):
            texts.append(json.loads(rec.Result())["text"])
    texts.append(json.loads(rec.FinalResult())["text"])
    return [t for t in (t.replace("[unk]", "").strip() for t in texts) if t]


def wav_chunks(path, size=4000):
    import wave

    with wave.open(path, "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
            raise ValueError("%s: a replay WAV is 16 kHz, mono, 16-bit" % path)
        while data := w.readframes(size):
            yield data


# A vocabulary like the host's, for --replay without a host: every id the phrase tables name, as `allowed`.
def replay_vocabulary(table):
    names = ["Abdomen", "Lung", "Bone", "Brain", "Mediastinum", "Stroke", "Subdural", "Liver", "Angio"]
    vocab = [{"id": "preset.%d" % (i + 1), "label": "%s  (W 0 / L 0)" % n, "class": "allowed"} for i, n in enumerate(names)]
    ask = {"undo_measurement", "toggle_key_image"}
    ids = {t for t in table["phrases"].values() if ":" not in t and t != "help"}
    return vocab + [{"id": i, "label": "", "class": "ask" if i in ask else "allowed"} for i in sorted(ids)]


def main(argv):
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--replay", required=True)
    ap.add_argument("--model", required=True, help="an unpacked Vosk model folder")
    ap.add_argument("--lang", default="es", choices=["es", "en"])
    a = ap.parse_args(argv)
    table = load_table(a.lang)
    cmds = Commands(table, replay_vocabulary(table), ["scroll", "window", "pan", "zoom"])
    for text in recognise(a.model, cmds.grammar(), wav_chunks(a.replay)):
        print(json.dumps({"text": text, "command": cmds.parse(text)}, ensure_ascii=False))


if __name__ == "__main__":
    import sys

    main(sys.argv[1:])
