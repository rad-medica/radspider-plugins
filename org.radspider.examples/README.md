# Examples

Plugin id: `org.radspider.examples`

TL;DR: one entry of each kind, standard library only, no `requirements.txt`. The plugin to copy when writing a new one
(see `docs/DEVELOPING.md`).

| Entry | Kind | Params | Does |
|---|---|---|---|
| *window_clip* | synth node | `lo` (−100), `hi` (300) | Values outside [lo, hi] become no data (NaN) |
| *threshold* | segmentation | `threshold` (200) | Label 1: voxels at or above the threshold |
| *stats* | tool | none | Count, mean, minimum, maximum and the volume of voxels with data |

| Item | |
|---|---|
| API | `api = 12` (icons since 6). Icons (Phosphor): plugin `book-open`, *window_clip* `scissors`, *threshold* `sliders-horizontal`, *stats* `chart-bar`. Spanish catalog `lang/es.toml` |
| Verified | Covered end to end by radspider's `tests/plugins.rs` (needs a `../radspider-plugins` checkout and a Python ≥ 3.10). This page was written without rerunning it |

## API 12 (2.0.0)

| | |
|---|---|
| API | `api = 12` (was 6): needs radspider with plugin API 12 (rad-medica/radspider#15); an older viewer refuses the plugin (`api 12 is not supported`). No code change. |
| Verified (2.0.0) | `tools/validate_plugins.py` (manifest). Not rerun after the bump. GUI not checked |

## API 13 (3.0.0)

| | |
|---|---|
| API | `api = 13` (radspider runs no other) |
| Scopes | `image.write`, `segments.write`. `image.read` is always held; radspider asks the user for the rest |
| Verified | radspider `ui-architecture` (`ba10aa7`), `cargo test --test plugins` with `RADSPIDER_PLUGIN_PIP=1` on a local copy patched to grant each plugin the scopes of its manifest (unpatched, the tests grant only `image.read` and fail with `Not granted`): 28 of 28 pass, including `stdlib_example_plugin_runs_every_kind`. GUI not checked |
