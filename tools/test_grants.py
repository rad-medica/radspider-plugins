"""What the plugins do with a scope the user has not granted. Needs numpy and scipy (skipped without them).

Run: ``python -m unittest discover -s tools -v``
"""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HAVE = all(importlib.util.find_spec(n) for n in ("numpy", "scipy"))


def load(plugin):
    """``plugin.py`` of ``org.radspider.<plugin>`` with a stand-in SDK: decorators that keep the function."""
    rp = types.ModuleType("radspider_plugin")
    rp.tool = rp.segmentation = rp.synth_node = lambda *a, **k: lambda f: f
    rp.tr = lambda text, **k: text
    folder = ROOT / ("org.radspider." + plugin)
    spec = importlib.util.spec_from_file_location("grants_" + plugin.replace("-", "_"), folder / "plugin.py")
    module = importlib.util.module_from_spec(spec)
    before = sys.modules.get("radspider_plugin")
    sys.modules["radspider_plugin"] = rp  # not patch.dict: it would drop numpy, which cannot be imported twice
    try:
        with mock.patch.object(sys, "path", [str(folder), *sys.path]):
            spec.loader.exec_module(module)
    finally:
        sys.modules.pop("radspider_plugin")
        if before:
            sys.modules["radspider_plugin"] = before
    return module


def ctx(*granted, event=None):
    return types.SimpleNamespace(granted=list(granted), event=event, rois=[], segments=None, params={}, controls={})


@unittest.skipUnless(HAVE, "numpy and scipy not installed")
class NotGranted(unittest.TestCase):
    def test_reading_tools_name_the_missing_scope(self):
        cases = [("roi-tools", "export_rois", "marks.read"), ("roi-tools", "count_points", "marks.read"),
                 ("sam", "bidirectional", "segments.read"), ("sam", "prompt", "marks.read"),
                 ("radiomics", "radiomics", "segments.read")]
        for plugin, entry, scope in cases:
            with self.assertRaisesRegex(ValueError, "Not granted: " + scope):
                getattr(load(plugin), entry)(None, ctx())

    def test_volume_tools_segment_needs_its_scope(self):
        with self.assertRaisesRegex(ValueError, "Not granted: segments.read"):
            load("volume-tools").segment_by_number(ctx("marks.read"), 1)

    def test_skeletal_stamps_without_asking_only_with_marks_write(self):
        stamp = load("skeletal-radiology")._should_stamp_rois
        self.assertFalse(stamp(ctx()))
        self.assertTrue(stamp(ctx("marks.write")))
        self.assertTrue(stamp(ctx(event="stamp")))  # asked for: the host refuses and says why
        self.assertFalse(stamp(ctx("marks.write", event="slice")))


if __name__ == "__main__":
    unittest.main()
