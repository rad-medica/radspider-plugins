# Architecture

## TL;DR

- What this repository relies on from radspider; radspider's `docs/PLUGINS.md` wins on disagreement.
- One folder per plugin at the repository root; the folder name is the plugin id.
- Each plugin gets its own venv and runs in a separate process through the host-provided `rp` SDK.
- `api = 13`, the only one radspider runs. Entry kinds: `synth_node`, `segmentation`, `tool`, `panel`, `controller`, plus `theme` files; manifest and module must declare the same names.
- A plugin gets only what its `scopes` ask for and the user grants.

What this repository relies on from radspider. The authority is `docs/PLUGINS.md` in the radspider repository; if the two disagree, radspider wins and this file is the bug.

## Layout

```
radspider-plugins/
├── org.radspider.<name>/      one folder per plugin; the folder name IS the plugin id
│   ├── plugin.toml            manifest: id, name, version, api, scopes, settings, entries
│   ├── plugin.py              module (or the file named by `module = "…"`)
│   └── requirements.txt       optional; installed into the plugin's own venv
├── docs/                      this documentation
├── tools/validate_plugins.py  manifest ↔ module consistency checks
├── tools/marketplace.py       packages and version index builder
└── marketplace/index.json     versions, package URLs and SHA-256 per plugin
```

The plugin folders sit at the repository root because radspider's integration tests and `RADSPIDER_PLUGIN_EXAMPLES` resolve `<checkout>/<id>`. Do not move them under a subdirectory without changing radspider first.

## Runtime model

1. radspider copies the plugin folder to `<config>/plugins/<id>/` and creates a venv for it.
2. `requirements.txt` is `pip install`ed into that venv, so plugins never share dependencies and a heavy one (torch) never leaks into another.
3. radspider runs the module in a separate process and talks to it through the `radspider_plugin` SDK, imported as `rp`. The SDK is provided by the host: it is not on PyPI and not in this repository.
4. The process is isolated: a crash, an error result or a cancel ends that run, not the viewer.

## Entry kinds

| Manifest table | Decorator | Receives | Returns |
|---|---|---|---|
| `[[synth_node]]` | `@rp.synth_node("name")` | `volume`, `ctx` | new voxel values (series builder node) |
| `[[segmentation]]` | `@rp.segmentation("name")` | `volume`, `ctx` | `(labels, names)` |
| `[[tool]]` | `@rp.tool("name")` | `volume`, `ctx` | `rp.Result(table=…, …)` |
| `[[panel]]` | `@rp.panel("name")` | `volume`, `ctx` | `rp.Result(windows=[…])`: a dockable widget of the viewer |
| `[[controller]]` | `@rp.controller("name")` | `ctl` | nothing: it runs from *Start* to *Stop* |
| `[[theme]]` | none | — | a theme file (`name`, `file`) |

- `ctx.params` holds the values of the manifest `params` (`name`, optional `label`, `default`, `min`, `max`).
- `ctx.progress(fraction, message)` reports progress; cancel is cooperative.
- `volume` exposes `values`, `dims`, `spacing`, `origin`, `row`, `col`, `normal`, `unit`, `numpy()`.
- API level: `13`. radspider refuses any other; there is no "lowest level that has it" to choose.
- The manifest and the module must declare the same entry names. `tools/validate_plugins.py` enforces it.

## Permissions, settings, state

| Thing | Rule |
|---|---|
| `scopes = [...]` | Always written, `[]` when `image.read` (always held) is enough. The minimum the code uses: `marks.*` ROIs and markups, `segments.*` segments and labels, `image.write` returned series and node output, `view.write` view requests, meshes, fibres and transforms, `view.read` a controller's context |
| `ctx.granted` | What is not granted is **absent** from the call (`ctx.rois == []`, `ctx.segments is None`): check before saying "there is none" |
| Writes | An answer that writes something not granted is refused whole: leave an optional write out, or let the refusal name the scope |
| `ctx.settings` | The typed `settings = [...]` of the manifest, a page of Settings → Plugins |
| `ctx.plugin_state` | A free JSON object per plugin (`Result(plugin_state=…)`) |
| `ctx.state` | A JSON object per plugin and study |

## Conventions between plugins

| Topic | Rule |
|---|---|
| Weights | Never in the repository. Downloaded on first run into a cache; an `RADSPIDER_<NAME>_…` environment variable points to a local file for offline use |
| Integrity | A downloaded pickle/checkpoint is verified (pinned SHA-256) before it is loaded; `torch.load(weights_only=True)` whenever the file is a plain state dict |
| Units | Plugins that need HU refuse other units instead of guessing |
| Memory | Large volumes are processed in bands along z; document the RAM cost in the plugin's page |
| Docs | Every plugin has a `README.md` in its folder (it ships in the package); model plugins give Model, Pipeline, Limits, Speed, Licence and a **Verified** row that says what was and was not run |

## Test layers

| Layer | Where | Covers |
|---|---|---|
| Static | `tools/validate_plugins.py`, `ruff` (before a push) | Manifest ↔ module, requirements, docs, syntax, pyflakes |
| Integration | radspider `tests/plugins.rs` (run from a radspider checkout) | `examples`, `numpy-demo`, `testkit` end to end; manifests of `sam` and `auto-segmentation` |
| By hand | the plugin page's "Verified" row | Model plugins: weights and minutes of CPU make automated runs impractical |
