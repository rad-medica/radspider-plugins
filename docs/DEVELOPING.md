# Developing a plugin

## TL;DR

- How to write a plugin: copy `org.radspider.examples`, folder name = `id`.
- Checks: `python tools/validate_plugins.py`, `ruff check .`, `python tools/marketplace.py update`.
- Any change inside a plugin folder needs a higher `version`; `marketplace.py check --base` enforces it.
- Install it in radspider (Settings → Modules → *Install folder…*), run it once, document what you ran.

## Start from the examples

- `org.radspider.examples`: stdlib only, one entry of each kind, 40 lines. Copy it.
- `org.radspider.numpy-demo`: the same with numpy and a `requirements.txt`.
- `org.radspider.rust-example`: the same in Rust, a native plugin (`command`, api ≥ 4); its README says how the executables are built and committed.
- `org.radspider.volume-tools`: two-volume tools (`ctx.other`, api ≥ 3); `rigid_register` is the registration one.
- `org.radspider.testkit`: every feature, as a reference for progress, cancel, charts, ROIs, windows.

## New plugin checklist

1. `cp -r org.radspider.examples org.radspider.<name>` and edit. Folder name = `id`.
2. `plugin.toml`: `id`, `name`, `version = "1.0.0"`, `api = 12` (all plugins target the current host API; older radspider builds are not supported), `description`, `requirements` if any.
3. Declare every entry with `name`, `label`, `description` and `params` (each with a `default`; bounds when they mean something).
4. Register the same names in the module with `@rp.<kind>("name")`.
5. `requirements.txt`: lower-bound every package (`numpy>=1.26`). Heavy one-time dependencies get a comment saying so. No URLs, options or paths; the one exception is a package with no usable PyPI release, as `name @ git+https://github.com/<owner>/<repo>@<40-hex commit>` with a comment saying why (`SECURITY.md`).
6. Every plugin has `README.md` in its folder; a model plugin's copies the structure of `org.radspider.sam/README.md` (Model, Pipeline, Limits, Speed, Licence, Verified). No weights in git; pin a SHA-256 for anything unpickled.
7. Add the row to the README table and a line to `CHANGELOG.md`.
8. Run the checks and regenerate the index:

```bash
python tools/validate_plugins.py
ruff check .
python tools/marketplace.py update
```

9. Install it in radspider (Settings → Modules → *Install folder…*) and run it once. Say in the docs what you ran it on, and what you did not.

## Style

- Python ≥ 3.10 syntax, 120 columns, `ruff` clean. stdout goes to the plugin log: fine for diagnostics, never for control flow.
- Errors that the user can fix raise with a message that says how ("No Probe measurements: place at least one"). The viewer shows it verbatim.
- Do not catch broad exceptions to hide failures. Cancel and error paths are the host's job.
- Prefer numpy over Python loops for anything per-voxel: pure Python on a 512×512×300 CT takes minutes.
- Comments explain why (a deviation from the reference implementation, a unit assumption), not what.

## Versioning

Every change to a file inside a plugin folder needs a higher `version` and a regenerated `marketplace/index.json` (`python tools/marketplace.py update`). `marketplace.py check --base` enforces it ([MARKETPLACE.md](MARKETPLACE.md)). Docs-only changes under `docs/` do not.

- `version` in `plugin.toml` is semver per plugin. Behaviour change that alters results → minor; breaking param or entry rename → major; fix → patch.
- Raising `api` is a compatibility break for older radspider builds: major bump, say so in `CHANGELOG.md`. When the host gains a new API, every plugin moves to it together.

## Window UI (API 12)

Use the widgets, not hand-built look-alikes (reference: radspider `docs/PLUGINS.md` → *API 12 blocks and controls*; every one in `org.radspider.testkit` `widgets_demo`).

| Hand-built | Widget |
|---|---|
| Status or result text | `rp.Note(text, tone)` |
| 2–4 numbers in a table | `rp.Value` tiles in `rp.Grid` |
| "Nothing yet" / no match label | `rp.Empty(text, hint, action)` |
| Checkbox that is an on/off setting | `rp.Switch` (findings and data stay `Checkbox`) |
| State word beside a row | `rp.Pill(text, tone)`; `rp.Progress` while it runs |
| Main action | `rp.Button(..., primary=True)`, one per window |

Tones are theme roles (`info`, `ok`, `warn`, `error`, `accent`, `muted`), never colours. A disabled control needs `.disabled(reason)`. `rp.Segmented`: 2–5 options ≤ 24 characters. `rp.Spacer` only inside a row.
