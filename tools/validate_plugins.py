#!/usr/bin/env python3
"""Static validation of every plugin in the repository. Standard library only, Python >= 3.11.

Checks, per ``org.radspider.*`` folder:

* ``plugin.toml`` parses, folder name equals ``id``, ``version`` is semver, ``api`` is 13 (the only one radspider
  runs);
* ``scopes`` is present (``[]`` = ``image.read`` only) and lists known scope names once each; ``app = true`` is not
  used (``app.read`` is a scope);
* the module (``module`` key, default ``plugin``) exists and compiles; or, for a native plugin (``command`` key), the
  command name is valid, there is no ``module`` or ``requirements``, an executable ``[bin/<os>-<arch>/]<command>[.exe]``
  exists, and ``src/**/*.rs`` registers the entries with ``.<kind>("name", …)``;
* ``requirements`` points at an existing file, and every line is a plain pip requirement (a name, extras, version
  specifiers, an environment marker): no options (``-r``, ``-e``, ``--index-url``, ``--extra-index-url``,
  ``--find-links``), no URLs or direct references, no local paths;
* every ``[[synth_node]]`` / ``[[segmentation]]`` / ``[[tool]]`` / ``[[panel]]`` / ``[[controller]]`` has a unique
  ``name`` and a ``label``, and the module registers exactly the same names with ``@rp.<kind>("name")``;
* a ``[[panel]]`` takes no ``window``, ``params``, ``inputs``, ``second_volume`` or ``input``;
* a ``[[theme]]`` has a unique ``name`` and a ``.toml`` ``file`` inside the folder; ``settings`` fields have a unique
  ``name`` and a known ``kind`` (radspider checks their values);
* parameter ``name`` is unique per entry and ``min <= default <= max`` when bounds are given;
* ``input`` (tools only) is ``"volume"`` or ``"image"``; ``"image"`` takes no ``second_volume``, ``inputs`` or
  ``stack``;
* a PNG ``icon`` (plugin and entries) is a file inside the plugin folder;
* the plugin has its own ``README.md`` in its folder and is listed in the README table.

Exit status 0 when clean, 1 otherwise. Usage: ``python tools/validate_plugins.py [repo_root]``.
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

API = 13  # the only plugin API radspider runs
KINDS = ("synth_node", "segmentation", "tool", "panel", "controller")
SCOPES = {  # radspider src/grants.rs
    "app.read", "image.read", "image.write", "view.read", "view.write", "session.read", "session.write",
    "marks.read", "marks.write", "segments.read", "segments.write", "reports.read", "reports.write",
    "identity.read", "export.write", "network.write", "settings.read",
}
SETTING_KINDS = {"switch", "number", "slider", "choice", "segmented", "text", "color", "color_map", "file", "secret"}
SEMVER = re.compile(  # semver.org 2.0.0; same rules as tools/marketplace.py
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*)?"
    r"(?:\+[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*)?\Z"
)
_SPEC = r"(?:>=|==|~=|<=|<|>|!=)\s*[A-Za-z0-9][A-Za-z0-9.*+!_-]*"
REQUIREMENT = re.compile(
    rf"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9,._-]+\])?\s*(?:{_SPEC}(?:\s*,\s*{_SPEC})*)?\s*(?:;[^@\\]*)?\Z"
)
# The one direct reference allowed: a GitHub repository over https, pinned to a full commit (a tag or a branch can
# move, a commit cannot). For a package with no usable release on PyPI; no extras, markers, options or fragments.
PINNED_GIT = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*\s*@\s*git\+https://github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+@[0-9a-f]{40}\Z"
)
COMMAND = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")  # radspider's rule for `command`
NATIVE_ENTRY = re.compile(r'\.(synth_node|segmentation|tool|panel|controller)\(\s*"([^"]+)"')
LOCAL_PATH = re.compile(r"^(?:\.{1,2}[/\\]|[/\\~]|[A-Za-z]:[/\\])")


def registered_entries(module: Path, errors: list[str]) -> dict[str, set[str]]:
    """Names registered with ``@rp.<kind>("name")`` in ``module``, by kind."""
    found: dict[str, set[str]] = {k: set() for k in KINDS}
    try:
        tree = ast.parse(module.read_text(encoding="utf-8"), filename=str(module))
    except SyntaxError as exc:
        errors.append(f"{module}: syntax error: {exc}")
        return found
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)):
                continue
            if dec.func.attr in KINDS and dec.args and isinstance(dec.args[0], ast.Constant):
                found[dec.func.attr].add(str(dec.args[0].value))
    return found


def native_entries(plugin: Path, command: object, manifest: dict, errors: list[str]) -> dict[str, set[str]]:
    """A native plugin (``command``): the executable and the entries its Rust source registers with
    ``.<kind>("name", …)`` on ``rp::Plugin``."""
    found: dict[str, set[str]] = {k: set() for k in KINDS}
    if not isinstance(command, str) or not COMMAND.match(command):
        errors.append(f"{plugin.name}: command {command!r} must match [A-Za-z0-9][A-Za-z0-9._-]*, at most 64 characters")
        return found
    for key in ("module", "requirements"):
        if key in manifest:
            errors.append(f"{plugin.name}: a native plugin (command) takes no {key!r}")
    names = (command, command + ".exe")
    if not any((plugin / n).is_file() for n in names) and not any(
        (d / n).is_file() for d in (plugin / "bin").glob("*") for n in names
    ):
        errors.append(f"{plugin.name}: no executable {command!r} in the folder or in bin/<os>-<arch>/")
    sources = sorted((plugin / "src").rglob("*.rs"))
    if not sources:
        errors.append(f"{plugin.name}: native plugin without Rust sources in src/")
    for path in sources:
        for kind, name in NATIVE_ENTRY.findall(path.read_text(encoding="utf-8")):
            found[kind].add(name)
    return found


def check_params(where: str, entry: dict, errors: list[str]) -> None:
    seen: set[str] = set()
    for p in entry.get("params", []):
        name = p.get("name")
        if not name:
            errors.append(f"{where}: parameter without name")
            continue
        if name in seen:
            errors.append(f"{where}: duplicate parameter {name!r}")
        seen.add(name)
        if "default" not in p:
            errors.append(f"{where}: parameter {name!r} has no default")
            continue
        lo, hi, d = p.get("min"), p.get("max"), p["default"]
        if lo is not None and hi is not None and lo > hi:
            errors.append(f"{where}: parameter {name!r} has min > max")
        if lo is not None and d < lo or hi is not None and d > hi:
            errors.append(f"{where}: parameter {name!r} default {d} outside [{lo}, {hi}]")


def requirement_error(line: str) -> str | None:
    """Why ``line`` (stripped, not blank, not a comment) is not a plain pip requirement, or None when it is."""
    if line.startswith("-"):
        return "pip option (-r, -e, --index-url, --extra-index-url, --find-links, ...) is not allowed"
    if PINNED_GIT.match(line):
        return None
    if "://" in line or "@" in line:
        return "URL or direct reference is not allowed (except name @ git+https://github.com/<owner>/<repo>@<40-hex commit>)"
    if LOCAL_PATH.match(line) or "\\" in line or line.endswith((".whl", ".zip", ".tar.gz")):
        return "local path or archive is not allowed"
    if not REQUIREMENT.match(line):
        return "not a plain pip requirement"
    return None


def check_requirements(plugin: Path, manifest: dict, errors: list[str]) -> None:
    req = manifest.get("requirements")
    if req is None:
        return
    path = plugin / req
    if not path.is_file():
        errors.append(f"{plugin.name}: requirements file {req!r} missing")
        return
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if line and not line.startswith("#") and (why := requirement_error(line)):
            errors.append(f"{plugin.name}/{path.name}:{n}: {why}: {line!r}")


def check_plugin(root: Path, plugin: Path, readme: str) -> list[str]:
    errors: list[str] = []
    manifest_path = plugin / "plugin.toml"
    if not manifest_path.is_file():
        return [f"{plugin.name}: plugin.toml missing"]
    try:
        manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        return [f"{plugin.name}/plugin.toml: {exc}"]

    if manifest.get("id") != plugin.name:
        errors.append(f"{plugin.name}: id {manifest.get('id')!r} differs from the folder name")
    for key in ("name", "version", "api", "description"):
        if key not in manifest:
            errors.append(f"{plugin.name}: missing {key!r}")
    if "version" in manifest and not SEMVER.match(str(manifest["version"])):
        errors.append(f"{plugin.name}: version {manifest['version']!r} is not semver")
    if "api" in manifest and manifest["api"] != API:
        errors.append(f"{plugin.name}: api must be {API}, got {manifest['api']!r}")
    check_scopes(plugin.name, manifest, errors)
    check_icon(plugin, plugin.name, manifest, errors)

    module = plugin / f"{manifest.get('module', 'plugin')}.py"
    if "command" in manifest:
        registered = native_entries(plugin, manifest["command"], manifest, errors)
    elif not module.is_file():
        errors.append(f"{plugin.name}: module {module.name} missing")
        registered = {k: set() for k in KINDS}
    else:
        registered = registered_entries(module, errors)

    check_requirements(plugin, manifest, errors)

    declared: dict[str, set[str]] = {k: set() for k in KINDS}
    for kind in KINDS:
        for entry in manifest.get(kind, []):
            name = entry.get("name")
            where = f"{plugin.name}: {kind} {name!r}"
            if not name:
                errors.append(f"{plugin.name}: {kind} without name")
                continue
            if name in declared[kind]:
                errors.append(f"{where}: declared twice")
            declared[kind].add(name)
            if not entry.get("label"):
                errors.append(f"{where}: no label")
            if "app" in entry:
                errors.append(f'{where}: use scopes = ["app.read"] instead of app')
            if kind == "panel":
                for key in ("window", "params", "inputs", "second_volume", "input"):
                    if key in entry:
                        errors.append(f"{where}: a panel takes no {key}")
            check_icon(plugin, where, entry, errors)
            check_input(where, kind, entry, errors)
            check_params(where, entry, errors)
        for name in sorted(declared[kind] - registered[kind]):
            errors.append(f"{plugin.name}: {kind} {name!r} is in plugin.toml but not registered in the module")
        for name in sorted(registered[kind] - declared[kind]):
            errors.append(f"{plugin.name}: {kind} {name!r} is registered in the module but not in plugin.toml")
    check_themes(plugin, manifest, errors)
    check_settings(plugin.name, manifest, errors)
    if not any(declared.values()) and not manifest.get("theme"):
        errors.append(f"{plugin.name}: declares no entries")

    if f"`{plugin.name}`" not in readme:
        errors.append(f"{plugin.name}: not listed in README.md")
    if not (plugin / "README.md").is_file():
        errors.append(f"{plugin.name}: README.md missing")
    return errors


def check_scopes(where: str, manifest: dict, errors: list[str]) -> None:
    """Without the key radspider hands a plugin everything of the old APIs, so it is required here."""
    scopes = manifest.get("scopes")
    if not isinstance(scopes, list):
        errors.append(f"{where}: scopes must be a list ([] for image.read only)")
        return
    for scope in scopes:
        if scope not in SCOPES:
            errors.append(f"{where}: unknown scope {scope!r}")
        elif scopes.count(scope) > 1:
            errors.append(f"{where}: scope {scope!r} listed twice")


def check_themes(plugin: Path, manifest: dict, errors: list[str]) -> None:
    seen: set[str] = set()
    for theme in manifest.get("theme", []):
        name, file = theme.get("name"), theme.get("file")
        if not name or name in seen:
            errors.append(f"{plugin.name}: theme name {name!r} is missing or repeated")
        seen.add(name)
        path = (plugin / str(file)).resolve()
        if not str(file).endswith(".toml") or not path.is_relative_to(plugin.resolve()) or not path.is_file():
            errors.append(f"{plugin.name}: theme {name!r}: file {file!r} is not a .toml file inside the plugin folder")


def check_settings(where: str, manifest: dict, errors: list[str]) -> None:
    seen: set[str] = set()
    for field in manifest.get("settings", []):
        name, kind = field.get("name"), field.get("kind")
        if not name or name in seen:
            errors.append(f"{where}: setting name {name!r} is missing or repeated")
        seen.add(name)
        if kind not in SETTING_KINDS:
            errors.append(f"{where}: setting {name!r}: unknown kind {kind!r}")


def check_input(where: str, kind: str, entry: dict, errors: list[str]) -> None:
    """``input`` (radspider's manifest rules): a tool only, ``"volume"`` or ``"image"``; ``"image"`` runs on the
    one image on screen, so it takes no ``second_volume``, ``inputs`` or ``stack``."""
    if "input" not in entry:
        return
    if kind != "tool":
        errors.append(f"{where}: input: only a tool takes an image")
    value = entry["input"]
    if value not in ("volume", "image") or not isinstance(value, str):
        errors.append(f'{where}: input must be "volume" or "image", got {value!r}')
    elif value == "image":
        for key in ("second_volume", "inputs", "stack"):
            if entry.get(key):
                errors.append(f'{where}: input = "image" takes no {key}')


def check_icon(plugin: Path, where: str, table: dict, errors: list[str]) -> None:
    """A PNG ``icon`` must be a file inside the plugin folder (radspider checks the rest: a known
    Phosphor name, size, alpha)."""
    icon = table.get("icon")
    if icon is None:
        return
    if not isinstance(icon, str) or not icon:
        errors.append(f"{where}: icon must be a non-empty string")
    elif icon.lower().endswith(".png"):
        path = (plugin / icon).resolve()
        if not path.is_relative_to(plugin.resolve()) or not path.is_file():
            errors.append(f"{where}: icon {icon!r} is not a file inside the plugin folder")


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
    plugins = sorted(p for p in root.glob("org.radspider.*") if p.is_dir())
    if not plugins:
        print(f"no plugins under {root}", file=sys.stderr)
        return 1
    readme = (root / "README.md").read_text(encoding="utf-8")
    errors = [e for p in plugins for e in check_plugin(root, p, readme)]
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    print(f"{len(plugins)} plugins checked, {len(errors)} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
