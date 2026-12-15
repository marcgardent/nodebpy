"""The defaults a tree gets for what its script leaves out.

A parameter left out (``UNSET``) gets the default of one Blender version, the
*reference*, whatever Blender runs the script, so a script builds the same
tree on every Blender it targets. The reference is, by precedence:

1. ``with nodebpy.targets.defaults("5.3"):`` around the tree's construction;
2. ``[tool.nodebpy] defaults = "5.3"`` in the project's ``pyproject.toml``;
3. ``blender_version_min`` in the project's ``blender_manifest.toml``, the
   oldest Blender an extension supports;
4. the Blender of the project's target, ``[tool.nodebpy] target =
   "blender@5.2-gltf"`` in its ``pyproject.toml``: the oldest Blender a
   project that is not an extension supports;
5. the Blender the node classes are generated from.

The project is the nearest folder above the file that builds the tree holding
a ``pyproject.toml`` or a ``blender_manifest.toml``. Its ``[tool.nodebpy]
target`` names, like a container image tag, the oldest Blender it supports and
where its materials go (:func:`target`). A version without a
catalog falls back on the oldest catalog after it, else the newest.
"""

from __future__ import annotations

import re
import sys
import tomllib
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
from pathlib import Path
from typing import Any

import bpy

from . import catalog, versions

type Version = tuple[int, int]

MISSING: Any = object()

_OVERRIDE: ContextVar[Version | None] = ContextVar("nodebpy_defaults", default=None)
_PACKAGE = Path(__file__).resolve().parents[1]


def running() -> Version:
    return bpy.app.version[0], bpy.app.version[1]


def _parse(version: str | tuple[int, ...]) -> Version:
    if isinstance(version, str):
        parts = version.split(".")
        return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    return version[0], version[1]


@contextmanager
def defaults(version: str | tuple[int, int]) -> Generator[None]:
    """Trees built in this block take the defaults of Blender ``version``
    for what their script leaves out, over the project's declaration."""
    token = _OVERRIDE.set(_with_catalog(_parse(version)))
    try:
        yield
    finally:
        _OVERRIDE.reset(token)


def _with_catalog(version: Version) -> Version:
    known = versions()
    later = [v for v in known if v >= version]
    return later[0] if later else known[-1]


def caller() -> tuple[Path, int] | None:
    """The first file outside nodebpy on the call stack, and the line it is
    at: the script building the tree."""
    frame = sys._getframe(1)
    while frame is not None:
        name = frame.f_code.co_filename
        if not name.startswith("<"):
            path = Path(name).resolve()
            if _PACKAGE not in path.parents:
                return path, frame.f_lineno
        frame = frame.f_back
    return None


def caller_file() -> Path | None:
    """The script building the tree: see :func:`caller`."""
    found = caller()
    return found[0] if found is not None else None


def _toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return {}


@cache
def project(folder: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """The ``[tool.nodebpy]`` table and the ``blender_manifest.toml`` of the
    project holding ``folder``: the nearest folder above with either file."""
    for directory in (folder, *folder.parents):
        pyproject = directory / "pyproject.toml"
        manifest = directory / "blender_manifest.toml"
        if pyproject.is_file() or manifest.is_file():
            table = (
                _toml(pyproject).get("tool", {}).get("nodebpy", {})
                if pyproject.is_file()
                else {}
            )
            return table, _toml(manifest) if manifest.is_file() else {}
    return {}, {}


@cache
def declared(folder: Path) -> Version | None:
    """The reference the project holding ``folder`` declares, if any."""
    table, manifest = project(folder)
    if "defaults" in table:
        return _parse(str(table["defaults"]))
    if "blender_version_min" in manifest:
        return _parse(str(manifest["blender_version_min"]))
    return target(folder)[0]


def minimum(folder: Path) -> Version | None:
    """The oldest Blender the project holding ``folder`` supports: its
    extension's ``blender_version_min``, else its target's Blender."""
    manifest = project(folder)[1]
    if "blender_version_min" in manifest:
        return _parse(str(manifest["blender_version_min"]))
    return target(folder)[0]


_TARGET = re.compile(
    r"blender@(?P<version>\d+\.\d+)(?:-(?P<variant>\w+))?|(?P<alone>\w+)"
)


def parse_target(text: str) -> tuple[Version | None, str | None]:
    """``"blender@5.2-gltf"`` → ``((5, 2), "gltf")``: a Blender, a variant,
    or both, like a container image tag."""
    found = _TARGET.fullmatch(text)
    if found is None:
        raise ValueError(
            f"target {text!r}: write blender@5.2-gltf, blender@5.2 or gltf"
        )
    version = found["version"]
    return (
        _parse(version) if version else None,
        found["variant"] or found["alone"],
    )


def target(folder: Path) -> tuple[Version | None, str | None]:
    """The target the project holding ``folder`` declares, ``[tool.nodebpy]
    target = "blender@5.2-gltf"``: the oldest Blender it supports, and where
    every material it builds goes."""
    declared = project(folder)[0].get("target")
    return parse_target(str(declared)) if declared is not None else (None, None)


def reference(file: Path | None) -> Version:
    """The Blender whose defaults a tree built from ``file`` takes."""
    override = _OVERRIDE.get()
    if override is not None:
        return override
    from ..nodes._blender import GENERATED_FOR

    found = declared(file.parent) if file is not None else None
    return _with_catalog(found or GENERATED_FOR)


def _node(version: Version, tree_type: str, bl_idname: str) -> dict[str, Any] | None:
    return catalog(version)["trees"].get(tree_type, {}).get(bl_idname)


def setting(version: Version, tree_type: str, bl_idname: str, identifier: str) -> Any:
    """A setting's value on a fresh node in ``version``, or ``MISSING``."""
    node = _node(version, tree_type, bl_idname)
    if node is None:
        return MISSING
    return node["defaults"].get(identifier, MISSING)


def input_value(
    version: Version, tree_type: str, bl_idname: str, identifier: str, socket_type: str
) -> Any:
    """An input's value, as ``socket_type``, on a fresh node in ``version``,
    or ``MISSING``."""
    node = _node(version, tree_type, bl_idname)
    if node is None or identifier not in node["inputs"]:
        return MISSING
    return node["inputs"][identifier].get("defaults", {}).get(socket_type, MISSING)
