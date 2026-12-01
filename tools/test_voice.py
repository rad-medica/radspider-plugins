"""Tests of org.radspider.voice/voice_core.py (loaded by path): phrase tables, grammar, text to command, confirm answers.

The audio tests run the WAV fixtures through Vosk: only when ``vosk`` imports and the unpacked models are in
RADSPIDER_VOICE_DIR (or the plugin's cache); otherwise they say so and skip.
"""

import importlib.util
import os
import sys
import unittest
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent / "org.radspider.voice"
sys.path.insert(0, str(_DIR))
_SPEC = importlib.util.spec_from_file_location("voice_core", _DIR / "voice_core.py")
V = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(V)

# A host vocabulary as `hello` sends it: `never` commands (exit, delete_*) are absent; layouts are not bindable, so
# they are absent too; undo is `ask`.
VOCAB = [
    {"id": "next_image", "label": "Imagen siguiente", "class": "allowed"},
    {"id": "previous_image", "label": "Imagen anterior", "class": "allowed"},
    {"id": "preset.2", "label": "Lung  (W 1500 / L -600)", "class": "allowed"},
    {"id": "preset.3", "label": "Bone  (W 1800 / L 400)", "class": "allowed"},
    {"id": "undo_measurement", "label": "Deshacer", "class": "ask"},
    {"id": "next_series", "label": "Serie siguiente", "class": "allowed"},
]
TOOLS = ["scroll", "window", "pan", "zoom"]


def commands(lang="es", prefix=False, extra=""):
    return V.Commands(V.load_table(lang, extra), VOCAB, TOOLS, prefix=prefix)


class Mapping(unittest.TestCase):
    def test_phrases_map_to_commands(self):
        c = commands()
        self.assertEqual(c.parse("siguiente"), ("action", "next_image", "allowed", 1))
        self.assertEqual(c.parse("Siguiente cinco"), ("action", "next_image", "allowed", 5))
        self.assertEqual(c.parse("ventana pulmón"), ("action", "preset.2", "allowed", 1))
        self.assertEqual(c.parse("más ancho"), ("drag", ("window", 40.0, 0.0), "allowed", 1))
        self.assertEqual(c.parse("más estrecho"), ("drag", ("window", -40.0, 0.0), "allowed", 1))
        self.assertEqual(c.parse("deshacer"), ("action", "undo_measurement", "ask", 1))
        self.assertEqual(c.parse("ayuda"), ("help", None, "allowed", 1))
        self.assertEqual(c.parse("imagen anterior"), ("action", "previous_image", "allowed", 1))  # a host label
        self.assertIsNone(c.parse("ventana cerebro"))  # no such preset in this vocabulary
        self.assertIsNone(c.parse("hola"))

    def test_absent_commands_never_reach_the_grammar(self):
        g = commands().grammar()
        self.assertIn("siguiente veinte", g)
        self.assertEqual(g[-1], "[unk]")
        for phrase in ("dos por dos", "cine", "vista axial", "ventana cerebro"):  # not in this vocabulary
            self.assertNotIn(phrase, g)
        self.assertNotIn("más ancho", V.Commands(V.load_table("es"), VOCAB, ["scroll"]).grammar())  # no window drag

    def test_prefix_mode(self):
        c = commands(prefix=True)
        self.assertTrue(all(p.startswith("visor ") for p in c.grammar()[:-1]))
        self.assertEqual(c.parse("visor anterior"), ("action", "previous_image", "allowed", 1))
        self.assertEqual(c.parse("anterior")[0], "ignore")  # ambient speech without the prefix

    def test_confirm_answers(self):
        c = commands()
        self.assertEqual([c.answer(w) for w in ("sí", "si", "no", "cancelar", "quizá")], [True, True, False, False, None])
        self.assertEqual(commands("en").answer("yes"), True)
        self.assertEqual(set(c.answer_grammar()), {"sí", "si", "vale", "no", "cancelar", "[unk]"})

    def test_user_phrases(self):
        c = commands(extra="pulmones = preset.2; siguiente serie = next_series")
        self.assertEqual(c.parse("pulmones")[1], "preset.2")
        with self.assertRaisesRegex(ValueError, "phrase = command id"):
            commands(extra="sin igual")

    def test_both_tables_name_the_same_targets(self):
        es, en = V.load_table("es"), V.load_table("en")
        self.assertEqual(sorted(es["phrases"].values()), sorted(en["phrases"].values()))
        self.assertEqual(len(es["numbers"]), len(en["numbers"]))


def model(key):
    try:
        import vosk  # noqa: F401
    except ImportError:
        return None
    path = V.model_dir(key)
    return path if V.installed(key) else None


class Audio(unittest.TestCase):
    """Synthetic speech (SVOX Pico, Apache-2.0) through the real recogniser."""

    def replay(self, key, wav, grammar):
        path = model(key)
        if path is None:
            self.skipTest("vosk or the %s model is not available (set RADSPIDER_VOICE_DIR)" % key)
        return V.recognise(path, grammar, V.wav_chunks(str(_DIR / "tests" / wav)))

    def test_spanish_commands(self):
        c = V.Commands(V.load_table("es"), V.replay_vocabulary(V.load_table("es")), TOOLS)
        texts = self.replay("es-small", "es_commands.wav", c.grammar())
        self.assertEqual([c.parse(t) for t in texts], [
            ("action", "next_image", "allowed", 5),
            ("action", "preset.2", "allowed", 1),
            ("drag", ("window", 40.0, 0.0), "allowed", 1),
            ("action", "undo_measurement", "ask", 1),
        ])

    def test_spanish_yes_with_the_confirm_grammar(self):
        c = commands()
        self.assertEqual([c.answer(t) for t in self.replay("es-small", "es_yes.wav", c.answer_grammar())], [True])

    def test_english_commands(self):
        c = V.Commands(V.load_table("en"), V.replay_vocabulary(V.load_table("en")), TOOLS)
        texts = self.replay("en-small", "en_commands.wav", c.grammar())
        self.assertEqual([c.parse(t) for t in texts], [
            ("action", "preset.3", "allowed", 1),
            ("action", "next_image", "allowed", 3),
            ("action", "zoom_in", "allowed", 1),
        ])


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    unittest.main()
