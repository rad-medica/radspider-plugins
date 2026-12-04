"""Tests for tools/marketplace.py and tools/validate_plugins.py. Standard library only.

Run: ``python -m unittest discover -s tools -v``
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import marketplace  # noqa: E402
import validate_plugins  # noqa: E402

VECTORS = json.loads((Path(__file__).resolve().parent / "semver_vectors.json").read_text(encoding="utf-8"))


class SemverVectors(unittest.TestCase):
    def test_ascending_is_a_total_order(self):
        versions = VECTORS["ascending"]
        for i, a in enumerate(versions):
            for j, b in enumerate(versions):
                ka, kb = marketplace.version_key(a), marketplace.version_key(b)
                self.assertEqual((ka > kb) - (ka < kb), (i > j) - (i < j), f"{a} vs {b}")

    def test_equal_ignores_build_metadata(self):
        for a, b in VECTORS["equal"]:
            self.assertEqual(marketplace.version_key(a), marketplace.version_key(b), f"{a} == {b}")

    def test_invalid_is_rejected(self):
        for v in VECTORS["invalid"]:
            with self.assertRaises(ValueError, msg=repr(v)):
                marketplace.version_key(v)
            self.assertIsNone(validate_plugins.SEMVER.match(v), repr(v))

    def test_validator_accepts_every_valid_vector(self):
        for v in VECTORS["ascending"] + [x for pair in VECTORS["equal"] for x in pair]:
            self.assertTrue(validate_plugins.SEMVER.match(v), v)


class RequirementLint(unittest.TestCase):
    OK = [
        "numpy",
        "numpy>=1.26",
        "torch>=2.4,<3",
        "monai >= 1.3",
        "requests[socks]==2.32.3",
        "pkg~=1.4.2",
        "pkg==1.*",
        "pkg>=1.0; python_version < '3.12'",
        "Dynamic_Network.Architectures>=0.4",
        "pyradiomics @ git+https://github.com/AIM-Harvard/pyradiomics@67d1f268c67c2caffdbe043362f3f7333472af0f",
    ]
    BAD = [
        "-r other.txt",
        "-e .",
        "-e git+https://github.com/x/y.git#egg=y",
        "--index-url https://example.com/simple",
        "--extra-index-url https://example.com/simple",
        "--find-links ./wheels",
        "-f ./wheels",
        "--trusted-host example.com",
        "https://example.com/pkg.tar.gz",
        "git+https://github.com/x/y.git",
        "pkg @ https://example.com/pkg.whl",
        "pkg @ git+https://github.com/x/y@v1.0",
        "pkg @ git+https://github.com/x/y@main",
        "pkg @ git+https://github.com/x/y@67d1f268c67c2caffdbe043362f3f7333472af0",
        "pkg @ git+https://github.com/x/y",
        "pkg @ git+https://gitlab.com/x/y@67d1f268c67c2caffdbe043362f3f7333472af0f",
        "pkg @ git+http://github.com/x/y@67d1f268c67c2caffdbe043362f3f7333472af0f",
        "pkg @ git+ssh://git@github.com/x/y@67d1f268c67c2caffdbe043362f3f7333472af0f",
        "pkg @ git+https://github.com/x/y@67d1f268c67c2caffdbe043362f3f7333472af0f#subdirectory=z",
        "pkg @ git+https://github.com/x/y@67d1f268c67c2caffdbe043362f3f7333472af0f --hash=sha256:abc",
        "pkg @ git+https://github.com/x/y/z@67d1f268c67c2caffdbe043362f3f7333472af0f",
        "pkg @ git+https://user:token@github.com/x/y@67d1f268c67c2caffdbe043362f3f7333472af0f",
        "pkg[extra] @ git+https://github.com/x/y@67d1f268c67c2caffdbe043362f3f7333472af0f",
        "pkg@https://example.com/pkg.whl",
        "pkg==1.0@https://example.com",
        "./local",
        "../local",
        "/abs/path/pkg",
        "~/pkg",
        "C:\\pkgs\\pkg",
        "C:/pkgs/pkg",
        "wheels\\pkg",
        "pkg-1.0-py3-none-any.whl",
        "pkg.zip",
        "pkg>=1.0 --hash=sha256:abc",
        "pkg>=",
    ]

    def test_plain_requirements_pass(self):
        for line in self.OK:
            self.assertIsNone(validate_plugins.requirement_error(line), line)

    def test_unsafe_requirements_fail(self):
        for line in self.BAD:
            self.assertIsNotNone(validate_plugins.requirement_error(line), line)

    def test_reasons_are_specific(self):
        self.assertIn("option", validate_plugins.requirement_error("--extra-index-url https://x"))
        self.assertIn("URL", validate_plugins.requirement_error("pkg @ https://x/y.whl"))
        self.assertIn("path", validate_plugins.requirement_error("./local"))

    def test_check_requirements_reports_file_and_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin = Path(tmp) / "org.radspider.demo"
            plugin.mkdir()
            (plugin / "requirements.txt").write_text(
                "# c\nnumpy>=1\n--extra-index-url https://x/simple\n", encoding="utf-8"
            )
            errors: list[str] = []
            validate_plugins.check_requirements(plugin, {"requirements": "requirements.txt"}, errors)
        self.assertEqual(len(errors), 1)
        self.assertIn("requirements.txt:3", errors[0])

    def test_real_requirements_pass(self):
        for req in marketplace.ROOT.glob("org.radspider.*/requirements.txt"):
            for line in req.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    self.assertIsNone(validate_plugins.requirement_error(line), f"{req}: {line}")


class IndexExtras(unittest.TestCase):
    def test_second_volume(self):
        self.assertTrue(marketplace.has_second_volume({"tool": [{"name": "a"}, {"name": "b", "second_volume": True}]}))
        self.assertFalse(marketplace.has_second_volume({"tool": [{"name": "a"}], "segmentation": []}))

    def test_icon_is_a_phosphor_name_only(self):
        self.assertEqual(marketplace.index_icon({"icon": "flask"}), "flask")
        self.assertIsNone(marketplace.index_icon({"icon": "icons/own.png"}))
        self.assertIsNone(marketplace.index_icon({}))

    def test_extra_must_be_non_empty_strings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "extra.toml"
            path.write_text('"org.radspider.x" = 5\n', encoding="utf-8")
            with self.assertRaises(SystemExit):
                marketplace.load_extra(path)
            path.write_text('"org.radspider.x" = "  "\n', encoding="utf-8")
            with self.assertRaises(SystemExit):
                marketplace.load_extra(path)

    def test_extra_with_unknown_id_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "marketplace").mkdir()
            (root / "marketplace" / "extra.toml").write_text('"org.radspider.ghost" = "x"\n', encoding="utf-8")
            with self.assertRaises(SystemExit):
                marketplace.build_index(root)

    def test_real_index_carries_the_extras(self):
        index = json.loads(marketplace.INDEX.read_text(encoding="utf-8"))
        extra = marketplace.load_extra()
        self.assertEqual(index["schema"], 1)
        for p in index["plugins"]:
            self.assertIsInstance(p["second_volume"], bool)
            self.assertEqual(p.get("first_run_download"), extra.get(p["id"]))


def check(manifest: str, kind: str = "tool", files: dict[str, str] | None = None) -> list[str]:
    """The validator's errors for a one-entry Python plugin whose manifest ends with ``manifest``."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        plugin = root / "org.radspider.t"
        plugin.mkdir()
        (plugin / "plugin.toml").write_text(
            'id = "org.radspider.t"\nname = "T"\nversion = "1.0.0"\ndescription = "d"\n' + manifest, encoding="utf-8"
        )
        (plugin / "plugin.py").write_text(
            f"import radspider_plugin as rp\n\n\n@rp.{kind}('e')\ndef e(v, c):\n    pass\n", encoding="utf-8"
        )
        (plugin / "README.md").write_text("t\n", encoding="utf-8")
        for name, text in (files or {}).items():
            (plugin / name).write_text(text, encoding="utf-8")
        return validate_plugins.check_plugin(root, plugin, "`org.radspider.t`\n")


def entry(extra: str = "", kind: str = "tool", top: str = "api = 13\nscopes = []") -> str:
    return f'{top}\n[[{kind}]]\nname = "e"\nlabel = "E"\n{extra}\n'


class ManifestRules(unittest.TestCase):
    def assert_error(self, errors: list[str], text: str) -> None:
        self.assertTrue(any(text in e for e in errors), (text, errors))

    def test_only_api_13(self):
        self.assertEqual(check(entry()), [])
        for api in (6, 12, 14):
            self.assert_error(check(entry(top=f"api = {api}\nscopes = []")), "api must be 13")

    def test_scopes_are_required_known_and_unique(self):
        self.assert_error(check(entry(top="api = 13")), "scopes must be a list")
        self.assertEqual(check(entry(top='api = 13\nscopes = ["marks.read", "app.read"]')), [])
        self.assert_error(check(entry(top='api = 13\nscopes = ["marks.erase"]')), "unknown scope")
        self.assert_error(check(entry(top='api = 13\nscopes = ["marks.read", "marks.read"]')), "listed twice")

    def test_app_is_a_scope(self):
        self.assert_error(check(entry("app = true")), "app.read")

    def test_panel(self):
        self.assertEqual(check(entry(kind="panel"), kind="panel"), [])
        for key in ("window = { os = true }", 'input = "image"', "second_volume = true", "params = []"):
            self.assert_error(check(entry(key, kind="panel"), kind="panel"), f"a panel takes no {key.split()[0]}")

    def test_theme_file_must_exist(self):
        manifest = entry() + '[[theme]]\nname = "ocean"\nfile = "ocean.toml"\n'
        self.assertEqual(check(manifest, files={"ocean.toml": 'id = "ocean"\n'}), [])
        self.assert_error(check(manifest), "not a .toml file inside")

    def test_settings(self):
        good = 'api = 13\nscopes = []\nsettings = [{ name = "a", kind = "switch" }]'
        self.assertEqual(check(entry(top=good)), [])
        self.assert_error(check(entry(top=good.replace("switch", "toggle"))), "unknown kind")

    def test_input(self):
        self.assertEqual(check(entry('input = "image"')), [])
        for kind in ("segmentation", "synth_node"):
            self.assert_error(check(entry('input = "image"', kind), kind=kind), "only a tool")
        self.assert_error(check(entry('input = "movie"')), "volume")
        for extra in ("second_volume = true", 'inputs = [{ name = "mask" }]', "stack = true"):
            self.assert_error(check(entry(f'input = "image"\n{extra}')), extra.split()[0])


class NativePlugin(unittest.TestCase):
    """A plugin with ``command``: Rust registrations, an executable, no module or requirements."""

    def errors(self, extra: str = "", exe: str | None = "bin/windows-x86_64/demo.exe",
               source: str = '.tool("e", e)') -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin = root / "org.radspider.t"
            (plugin / "src").mkdir(parents=True)
            (plugin / "plugin.toml").write_text(
                'id = "org.radspider.t"\nname = "T"\nversion = "1.0.0"\napi = 13\nscopes = []\ndescription = "d"\n'
                f'command = "demo"\n{extra}\n[[tool]]\nname = "e"\nlabel = "E"\n',
                encoding="utf-8",
            )
            (plugin / "src" / "main.rs").write_text(f"fn main() {{ rp::Plugin::new(){source}.run(); }}\n", encoding="utf-8")
            if exe:
                (plugin / exe).parent.mkdir(parents=True, exist_ok=True)
                (plugin / exe).write_bytes(b"MZ")
            (plugin / "README.md").write_text("t\n", encoding="utf-8")
            return validate_plugins.check_plugin(root, plugin, "`org.radspider.t`\n")

    def test_complete_native_plugin_is_clean(self):
        self.assertEqual(self.errors(), [])
        self.assertEqual(self.errors(exe="demo"), [])

    def test_needs_an_executable(self):
        self.assertTrue(any("no executable" in e for e in self.errors(exe=None)))

    def test_entries_must_match_the_rust_registrations(self):
        errors = self.errors(source='.tool("other", e)')
        self.assertTrue(any("'e' is in plugin.toml but not registered" in e for e in errors), errors)
        self.assertTrue(any("'other' is registered in the module but not in plugin.toml" in e for e in errors), errors)

    def test_takes_no_python_keys(self):
        self.assertTrue(any("takes no 'requirements'" in e for e in self.errors('requirements = "r.txt"')))

    def test_command_name_rule(self):
        self.assertTrue(validate_plugins.COMMAND.match("rust-example"))
        self.assertFalse(validate_plugins.COMMAND.match("../evil"))
        self.assertFalse(validate_plugins.COMMAND.match("a" * 65))


if __name__ == "__main__":
    unittest.main()
