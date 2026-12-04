# Voice

Plugin id: `org.radspider.voice`

TL;DR: a **controller** (api 13, Python): hold **F9**, say a command (*siguiente cinco*, *ventana pulmón*, *más
ancho*), release. Vosk recognises it offline against a fixed grammar; nothing is recorded or sent. Spanish and English.
A *Voice models* window downloads the two models. Needs radspider with plugin API 13.

| Path | What |
|---|---|
| `plugin.toml` | `[[controller]]` `voice` (device `microphone`, grants `actions`, `drag`, trigger `talk` = F9 hold, three params); `[[tool]]` `models` |
| `plugin.py` | The controller (microphone, recogniser, confirm) and the models window |
| `voice_core.py` | Phrase tables → grammar and commands, model download; `--replay`. No SDK |
| `phrases/es.toml`, `phrases/en.toml` | Phrase tables (not `lang/`: that folder is the host's translation catalogs) |
| `tests/*.wav` | Synthetic speech fixtures (SVOX Pico TTS, 16 kHz mono) |

## Pipeline

| Step | |
|---|---|
| Microphone | `sounddevice` 16 kHz mono 16-bit, 0.1 s blocks. Open **only** while `talk` is held, or all the time with *Spoken prefix* on. Closed on pause and stop |
| Grammar | Built from the host's `vocabulary` (labels, already in the user's language) plus the phrase table of the model's language plus `[unk]`. A phrase enters only if its target is in the vocabulary now (`preset:<name>` by the preset label, `drag:` only if the host offers that drag tool): a `never` command, a module that is off, an id this radspider lacks (layouts are not bindable) is never in the grammar. *siguiente* / *anterior* also take a number 1–20 (`repeat`) |
| Recogniser | Vosk `KaldiRecognizer` with that grammar; on release, `FinalResult`. With the prefix on, every utterance (Vosk end-pointing) must start with *visor* / *viewer*; other speech is ignored |
| Mapping | Exact phrase → `action` (with `repeat`), `drag` (`start`, `move`, `end`) or *help* (HUD lists phrases). Anything else or only `[unk]` → HUD *Not understood*. A refused command shows its reason |
| Confirm | An `ask` command (*deshacer*, *imagen clave*): the host sends `confirm`; HUD *<label>? Say yes or no*; the next utterance (talk key again, or prefix) is recognised with a yes / no grammar and sent as `answer`. Settled by a click or the host's 6 s timeout: dropped |
| HUD | `armed` with the hint, `listening` with the microphone level, `warning` for not understood / refused / say yes or no |

## Phrases

| Spanish | English | Sends |
|---|---|---|
| siguiente [uno…veinte], anterior [n] | next [one…twenty], previous [n] | `next_image` / `previous_image`, `repeat` n |
| primera, última | first, last | `first_image`, `last_image` |
| siguiente serie, serie anterior; siguiente fase, fase anterior | next series, previous series; next phase, previous phase | `next_series`, `previous_series`, `next_phase`, `previous_phase` |
| ventana abdomen / pulmón / hueso / cerebro / tórax / ictus / hematoma / hígado / vascular | window abdomen / lung / bone / brain / chest / stroke / hematoma / liver / vascular | `preset.N` whose label is Abdomen, Lung, Bone, Brain, Mediastinum, Stroke, Subdural, Liver, Angio |
| ventana por defecto | default window | `default_window` |
| más ancho, más estrecho | wider, narrower | `drag` `window` dx +40 / −40 |
| zoom más, zoom menos, ajustar, reiniciar, invertir | zoom in, zoom out, fit, reset, invert | `zoom_in`, `zoom_out`, `fit`, `reset_view`, `invert` |
| vista axial / frontal / sagital / tres de; abrir reconstrucción | axial / coronal / sagittal / three d view; open m p r | `view_as.axial` / `coronal` / `sagittal` / `3d`; `open_mpr` |
| dos por dos, uno por dos, uno por uno | two by two, one by two, one by one | `layout.2x2` … (only if the host offers them: today it does not) |
| herramienta ventana / mover / zoom / regla / ángulo / elipse | window / pan / zoom tool, ruler, angle / ellipse tool | `tool.*` |
| siguiente visor, maximizar, cine | next panel, maximize, cine | `next_viewport`, `toggle_maximize`, `toggle_cine` |
| deshacer, imagen clave (ask) | undo, key image (ask) | `undo_measurement`, `toggle_key_image` |
| ayuda | help | HUD: the phrases it knows now |
| sí, si, vale / no, cancelar | yes, okay / no, cancel | `answer` to a pending `confirm` |

The small models lack some words, which therefore cannot be heard: *coronal* (es), *mediastino*, *subdural*,
*angio*, *multiplanar*, *viewport*; the tables use *frontal*, *tórax*, *hematoma*, *vascular*, *reconstrucción*,
*panel* instead. Host labels with unknown words lose those words (Vosk logs them).

| Param | Kind | Default | |
|---|---|---|---|
| `model` | choice | `es-small` | `es-small` (Spanish table) or `en-small` (English table). Change: stop and start |
| `prefix` | bool | off | Microphone always open; commands start with *visor* / *viewer* |
| `phrases` | text ≤ 1000 | empty | User additions, `phrase = target; …` (targets as in the tables: a command id, `preset:<name>`, `drag:<tool>:<dx>:<dy>`) |

## Models and licences

| Piece | Licence | Evidence |
|---|---|---|
| `vosk-model-small-es-0.42` (39.8 MB zip), `vosk-model-small-en-us-0.15` (41.2 MB zip) | Apache-2.0 | alphacephei.com/vosk/models table, licence column "Apache 2.0" for both rows (read 2026-12-01; on the same page other models are AGPL, LGPL-3.0, GPLv3, CC-BY-NC-SA: not used). Spanish zip README: "Copyright 2022-2050 AC Technologies LLC" |
| Model download | | *Voice models* window (Advanced › Plugins › Voice): download (progress) or delete each; `~/.cache/radspider/voice` (`RADSPIDER_VOICE_DIR`). SHA-256 `09b23988…511f` (es), `30f26242…0942498` (en), checked before unpacking; members outside the model folder refused |
| `vosk` 0.3.45 | Apache-2.0 | PyPI classifier "Apache Software License" (no licence file in the wheel). Wheel bundles `libvosk` (Kaldi, OpenFST: Apache-2.0). The **Windows** wheel also bundles `libstdc++-6.dll`, `libgcc_s_seh-1.dll` (GPL-3.0 with the GCC Runtime Library Exception, which allows use from non-GPL programs) and `libwinpthread-1.dll` (MIT-style, MinGW-w64) |
| `vosk` dependencies | | `cffi` (MIT-0), `requests` (Apache-2.0), `srt` (MIT), `websockets` (BSD-3-Clause), **`tqdm` (MPL-2.0 AND MIT)**: installed unmodified as a separate package, never shipped by us; MPL-2.0 is file-level copyleft. Accepted by the owner 2026-12-01 against `AGENTS.md`'s MPL rule, documented here. Vosk imports it; this plugin does not |
| `sounddevice` 0.5.6 | MIT | Wheel `licenses/LICENSE`. The Windows and macOS wheels bundle PortAudio (MIT) DLLs; the Linux wheel uses the system's `libportaudio2` |
| Test fixtures `tests/*.wav` | | Made here with SVOX Pico `pico2wave` (Debian `libttspico-utils`, Apache-2.0): *siguiente cinco, ventana pulmón, más ancho, deshacer*; *sí*; *window bone, next three, zoom in*. Synthetic voice, no person |

```bash
python voice_core.py --replay tests/es_commands.wav --model <unpacked vosk-model-small-es-0.42> --lang es
```

prints one JSON line per utterance: the text and the command it maps to.

| Item | |
|---|---|
| Limits | Grammar mode only: no dictation, no free text. Synthetic speech is clean; real voices, accents, room noise and microphone quality are untested. Push-to-talk works only while radspider has the keyboard focus (host rule). A changed `model` needs a restart. HUD texts are English (marked `rp.tr`, no catalog yet) |

| Verified | |
|---|---|
| Mapping | `python -m unittest tools.test_voice`: phrases → commands, numbers → `repeat`, absent / `never` commands out of the grammar, no `drag` without the tool, prefix mode, yes / no, user additions, both tables name the same targets. 6 tests pass without Vosk |
| Audio | Same file with `vosk` 0.3.45 and both real models: the Spanish WAV gives `next_image` ×5, `preset.2` (Lung), `drag window +40`, `undo_measurement` (ask); *sí* through the confirm grammar gives yes; the English WAV gives `preset.3` (Bone), `next_image` ×3, `zoom_in`. 9 passed. Synthetic speech only |
| Models | Both zips downloaded from alphacephei.com, SHA-256 pinned from that download; `voice_core.download` run once more for `es-small` into an empty folder (38 progress calls, unpacked, `installed`), then `delete` |
| Host | radspider `plugin-api-10` (`17b0e5b`), a temporary test (not committed) on its `tests/plugins.rs` helpers: `Registry::install` accepts the manifest (controller `voice`, tool `models`); `prepare` pip-installs the requirements into the plugin venv; `Controller::start`: `hello`, *Loading the model*, *Ready*, HUD *Hold F9 and speak*; a `talk` down then reports *Microphone unavailable (PortAudio library not found)* as an `error` (no audio device here) and the controller stays running |
| Not run | A real microphone and voice, the GUI (F9 trigger, HUD, confirm card, *Voice models* window, consent), Windows and macOS |

## API 12 (2.0.0)

| | |
|---|---|
| API | `api = 12` (was 10): needs radspider with plugin API 12 (rad-medica/radspider#15); an older viewer refuses the plugin (`api 12 is not supported`). *Voice models*: model state as a pill (*Ready* ok, *Not downloaded* muted) with the button pushed to the right edge (spacer); the result of a download or delete as a state card. |
| Verified (2.0.0) | The *Voice models* window built with the real SDK of radspider `claude/happy-goldberg-sc4uae` (API 12) with a stand-in `voice_core` (one model ready, one not, after a delete), serialisable as JSON. Not run in radspider. GUI not checked |

## API 13 (3.0.0)

| | |
|---|---|
| API | `api = 13` (radspider runs no other) |
| Scopes | `view.read`, `view.write`, `marks.write`. `image.read` is always held; radspider asks the user for the rest |
| Verified | Not rerun after the move to API 13 |
