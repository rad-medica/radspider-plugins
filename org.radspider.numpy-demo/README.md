# NumPy demo

Plugin id: `org.radspider.numpy-demo`

TL;DR: the three entry kinds of `org.radspider.examples`, vectorised with numpy. The plugin to copy when a new one needs
a `requirements.txt`.

| Entry | Kind | Params | Does |
|---|---|---|---|
| *zscore* | synth node | none | (x − mean) / standard deviation over the voxels with data |
| *largest_above* | segmentation | `threshold` (200) | Largest 6-connected region at or above the threshold (flood fill without scipy) |
| *percentiles* | tool | none | 5th, 25th, 50th, 75th and 95th percentile of the voxels with data |

| Item | |
|---|---|
| Requirements | `numpy>=1.26` |
| Change | Icons (Phosphor): plugin and *zscore* `function`, *largest_above* `cube`, *percentiles* `percent`. Spanish catalog `lang/es.toml` |
| Verified | Covered end to end by radspider's `tests/plugins.rs` with `RADSPIDER_PLUGIN_PIP=1` (pip installs numpy). This page was written without rerunning it |

## 2.0.0

| | |
|---|---|
| Verified (2.0.0) | `tools/validate_plugins.py` (manifest). Not rerun after the bump. GUI not checked |

## 3.0.0

| | |
|---|---|
| Scopes | `image.write`, `segments.write`. `image.read` is always held; radspider asks the user for the rest |
| Verified | radspider `ui-architecture` (`ba10aa7`), `cargo test --test plugins` with `RADSPIDER_PLUGIN_PIP=1` on a local copy patched to grant each plugin the scopes of its manifest (unpatched, the tests grant only `image.read` and fail with `Not granted`): 28 of 28 pass, including `numpy_example_installs_its_requirements`. GUI not checked |

## 4.0.0

| | |
|---|---|
| Change | Plugin API reset to 1 (`api = 1`). No code change in what runs |
| Verified | Not rerun after the reset to plugin API 1 |
