"""Voice: viewer commands spoken into the microphone, recognised offline by Vosk (api 10 controller), and the window
that downloads its two models."""

import json
import queue

import radspider_plugin as rp
import voice_core as vc

TITLE = "Voice"


class Listener:
    """The microphone, open only between ``open()`` and ``close()``: 16 kHz mono 16-bit blocks into a queue."""

    def __init__(self):
        self.stream = None
        self.blocks = queue.Queue()

    def open(self):
        import sounddevice as sd

        if self.stream is None:
            self.stream = sd.RawInputStream(samplerate=16000, channels=1, dtype="int16", blocksize=1600,
                                            callback=lambda data, frames, t, status: self.blocks.put(bytes(data)))
            self.stream.start()

    def close(self):
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None


def level(block):
    """0..1 loudness of a block (RMS, log scale) for the HUD meter."""
    import array
    import math

    a = array.array("h", block)
    rms = math.sqrt(sum(x * x for x in a) / max(len(a), 1))
    return min(max((20 * math.log10(rms + 1) - 30) / 50, 0.0), 1.0)


def run(ctl, cmds, text, pending):
    """Acts on one recognised utterance. ``pending`` holds the confirm the host asked for, if any."""
    if pending.get("confirm") is not None:
        yes = cmds.answer(text)
        if yes is None:
            ctl.hud(state="warning", title=TITLE, text=rp.tr("Say yes or no"))
            return
        ctl.answer(pending.pop("confirm"), yes)
        ctl.hud(state="armed", title=TITLE, text=rp.tr("Yes") if yes else rp.tr("No"))
        return
    found = cmds.parse(text)
    if found is None:
        ctl.hud(state="warning", title=TITLE, text=rp.tr("Not understood"))
        return
    kind, value, cls, repeat = found
    if kind == "ignore":
        return
    if kind == "help":
        ctl.hud(state="armed", title=TITLE, text=cmds.help()[:200])
    elif kind == "drag":
        tool, dx, dy = value
        ctl.drag(tool, dx, dy, "start")
        ctl.drag(tool, dx, dy, "move")
        ctl.drag(tool, 0, 0, "end")
        ctl.hud(state="armed", title=TITLE, text=text)
    else:
        sent = ctl.action(value, repeat)
        if cls == "ask":
            # The ack of an `ask` command comes once it is settled: never wait for it on this thread.
            pending["ask"] = sent
            ctl.hud(state="armed", title=TITLE, text=text)
            return
        ack = sent.wait(2)
        ok = ack is not None and ack.ok
        ctl.hud(state="armed" if ok else "warning", title=TITLE,
                text=text if ok else rp.tr("{text}: {why}", text=text, why=ack.reason if ack else "no answer"))


def recogniser(model, grammar):
    import vosk

    vosk.SetLogLevel(-1)
    return vosk.KaldiRecognizer(model, 16000, json.dumps(grammar, ensure_ascii=False))


@rp.controller("voice")
def voice(ctl):
    import vosk

    key = ctl.params.get("model", "es-small")
    if not vc.installed(key):
        ctl.error(rp.tr("The {model} model is not downloaded: open Advanced › Plugins › Voice › Voice models and "
                        "download it, then start Voice again", model=key))
        for msg in ctl.messages():
            pass  # stays listed as running with its error until Stop
        return
    ctl.status(rp.tr("Loading the model"), 0.3)
    model = vosk.Model(vc.model_dir(key))
    mic = Listener()
    pending = {}
    talk = False
    rec = None
    cmds = None

    def rebuild():
        nonlocal cmds
        table = vc.load_table(vc.MODELS[key][1], ctl.params.get("phrases", ""))
        cmds = vc.Commands(table, ctl.vocabulary, ctl.drag_tools, prefix=bool(ctl.params.get("prefix")))

    def listen():
        """Opens the microphone with the grammar of the moment; False (and the error shown) when it cannot."""
        nonlocal rec
        g = cmds.answer_grammar() if pending.get("confirm") is not None else cmds.grammar()
        try:
            mic.open()
        except Exception as e:  # noqa: BLE001 - PortAudio missing, no input device, device busy: shown, not fatal
            rec = None
            ctl.error(rp.tr("Microphone unavailable ({why}): connect one, close programs that use it (Linux: "
                            "install libportaudio2), then press the talk key again", why="%s: %s" % (type(e).__name__, e)))
            return False
        rec = recogniser(model, g)
        return True

    rebuild()
    ctl.status(rp.tr("Ready"), 1.0)
    hint = rp.tr("Hold {key} and speak", key=(ctl.triggers or [{"key": "F9"}])[0]["key"])
    if ctl.params.get("prefix"):
        listen()
        hint = rp.tr("Say \"{prefix}\" and a command", prefix=cmds.prefix)
    ctl.hud(state="armed", title=TITLE, text=hint)
    try:
        while not ctl.stopped:
            msg = ctl.poll(0.05)
            if msg is not None:
                if msg.kind == "stop":
                    return
                if msg.kind in ("vocabulary", "params"):
                    if msg.kind == "params" and msg.params.get("model", key) != key:
                        ctl.error(rp.tr("Model changed: stop and start Voice again"))
                    rebuild()
                    if rec is not None:
                        listen()
                elif msg.kind == "trigger" and msg.trigger == "talk":
                    talk = bool(msg.down)
                    if talk:
                        if listen():
                            ctl.hud(state="listening", title=TITLE, text=rp.tr("Listening"))
                    elif not ctl.params.get("prefix") and rec is not None:
                        mic.close()
                        while not mic.blocks.empty():
                            rec.AcceptWaveform(mic.blocks.get())
                        text = json.loads(rec.FinalResult())["text"].replace("[unk]", "").strip()
                        rec = None
                        if text:
                            run(ctl, cmds, text, pending)
                        else:
                            ctl.hud(state="warning", title=TITLE, text=rp.tr("Not understood"))
                elif msg.kind == "confirm":
                    pending["confirm"] = msg.confirm["id"]
                    ctl.hud(state="warning", title=TITLE, text=rp.tr("{label}? Say yes or no", label=msg.confirm["label"]))
                    if rec is not None:
                        listen()  # the yes / no grammar from now on
                elif msg.kind == "paused" and msg.paused:
                    mic.close()
                    rec = None
                elif msg.kind == "paused" and ctl.params.get("prefix"):
                    listen()
            while rec is not None and not mic.blocks.empty():
                block = mic.blocks.get()
                if talk:
                    ctl.hud(state="listening", title=TITLE, text=rp.tr("Listening"), level=level(block))
                if rec.AcceptWaveform(block) and ctl.params.get("prefix"):
                    text = json.loads(rec.Result())["text"].replace("[unk]", "").strip()
                    if text:
                        run(ctl, cmds, text, pending)
                        listen()
            ask = pending.get("ask")
            if ask is not None and ask.wait(0) is not None:
                pending.pop("ask")
                if pending.get("confirm") is not None:
                    pending.pop("confirm")  # settled by a click or the 6 s timeout
                    if rec is not None:
                        listen()
    finally:
        mic.close()


def human(n):
    return "%.0f MB" % (n / 1e6)


@rp.tool("models")
def models(volume, ctx):
    note = None
    event = ctx.event or ""
    for key in vc.MODELS:
        if event == "dl_" + key:
            vc.download(key, lambda f: ctx.progress(f, rp.tr("Downloading {model}", model=key)))
            note = rp.tr("{model} downloaded and checked", model=key)
        elif event == "del_" + key:
            vc.delete(key)
            note = rp.tr("{model} deleted", model=key)
    blocks = [rp.Label(rp.tr("Speech models for Voice. Apache 2.0 (alphacephei.com/vosk/models); the download is "
                             "checked against a pinned SHA-256. Recognition runs on this computer."))]
    if note is not None:
        blocks.append(rp.Note(note, "ok"))
    for key, (name, lang, size, _) in vc.MODELS.items():
        if vc.installed(key):
            state, button = rp.Pill(rp.tr("Ready"), "ok"), rp.Button("del_" + key, rp.tr("Delete"), icon="trash")
        else:
            state, button = rp.Pill(rp.tr("Not downloaded")), rp.Button("dl_" + key, rp.tr("Download {size}", size=human(size)),
                                                               icon="download-simple")
        blocks.append(rp.Row([rp.Label(name), state, rp.Spacer(), button]))
    blocks.append(rp.Label(rp.tr("Folder: {dir}", dir=vc.cache_dir()), weak=True))
    return rp.Result(windows=[rp.Window("main", rp.tr("Voice models"), blocks, icon="microphone")])
