"""What each Blender version offers to node trees.

One catalog per Blender version nodebpy supports, written in that Blender by
``python -m gen.catalog``: for each tree type, its nodes by ``bl_idname``,
each with its settings (an enum's values, or the property's type), and its
input and output sockets in any mode (the types a socket takes, a menu's
items), and the value each setting and input starts with on a fresh node::

    {"blender": "5.2.5 LTS",
     "trees": {"GeometryNodeTree": {"FunctionNodeRandomValue": {
         "settings": {"data_type": ["BOOLEAN", "FLOAT", "FLOAT_VECTOR", "INT"]},
         "defaults": {"data_type": "FLOAT"},
         "inputs": {"Max": {"types": ["INT", "VALUE", "VECTOR"],
                            "defaults": {"INT": 100, "VALUE": 1.0, ...}}, ...},
         "outputs": {"Value": {"types": ["BOOLEAN", "INT", "VALUE", "VECTOR"]}}}}}}

A catalog describes Blender, not nodebpy: it holds the nodes nodebpy writes by
hand or leaves out too.

:func:`divergences` compares the defaults of two versions: a value left to
Blender (a setting not passed, an input left at ``UNSET``) differs from one
to the other. ``nodebpy targets divergences 5.2 5.3`` prints them.

A target is what one destination reads of a tree (``gltf.json``: Blender's
glTF exporter). :func:`check` reads a built tree as that destination does and
reports what it would not read::

    issues = nodebpy.targets.check(material, "gltf")
    # [Issue(what="link", name="PrincipledBSDF.roughness ← Math(NoiseTexture)", ...)]

``nodebpy targets check trees.py --target gltf`` runs a script (or opens a
``.blend``) and checks every material it holds.

:func:`write_stubs` brings a target into the editor: nodebpy's API as stubs,
less what the target does not read, which a project puts ahead of nodebpy for
its type checker (``nodebpy targets stubs --target gltf``).
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ._check import Issue

__all__ = [
    "Divergence",
    "Issue",
    "catalog",
    "check",
    "defaults",
    "divergences",
    "names",
    "versions",
    "write_stubs",
]

_FILE = re.compile(r"blender-(\d+)\.(\d+)\.json")


def versions() -> list[tuple[int, int]]:
    """The Blender versions with a catalog, oldest first."""
    found = []
    for entry in files(__name__).iterdir():
        match = _FILE.fullmatch(entry.name)
        if match:
            found.append((int(match[1]), int(match[2])))
    return sorted(found)


def _version(version: tuple[int, int] | str) -> tuple[int, int]:
    if isinstance(version, str):
        major, _, minor = version.partition(".")
        return int(major), int(minor)
    return version[0], version[1]


@cache
def catalog(version: tuple[int, int] | str) -> dict[str, Any]:
    """The catalog of one Blender version, as ``(5, 2)`` or ``"5.2"``.

    Raises ``LookupError`` for a version without one, naming those there are.
    """
    major, minor = _version(version)
    entry = files(__name__) / f"blender-{major}.{minor}.json"
    if not entry.is_file():
        known = ", ".join(f"{a}.{b}" for a, b in versions())
        raise LookupError(f"No catalog for Blender {major}.{minor}; there are: {known}")
    return json.loads(entry.read_text())


def names() -> list[str]:
    """The targets a tree can be checked against: ``["gltf"]``."""
    from ._target import names as _names

    return _names()


def check(tree, *targets: str) -> list[Issue]:
    """The issues of ``tree`` against each of ``targets``: [] when it fits.

    ``tree`` is a ``bpy`` node tree, a material or world, or a nodebpy
    ``TreeBuilder``. The tree is read as the destination reads it, from its
    output: a node nothing reads is not checked. An unknown target raises
    ``ValueError`` naming those there are.
    """
    from ._check import check as _check

    return _check(tree, *targets)


def write_stubs(target: str, folder="stubs"):
    """Write nodebpy's API as ``.pyi`` stubs narrowed to ``target`` in
    ``folder/<target>/nodebpy``, and return ``folder/<target>``: the path a
    project puts ahead of nodebpy for its type checker
    (``[tool.ty.environment] extra-paths``, pyright's ``extraPaths``). The
    editor then underlines a node the target has not, a setting value it
    refuses, a link to an input it reads only as a value."""
    from ._stubs import write_stubs as _write

    return _write(target, folder)


def __getattr__(name: str):
    if name == "Issue":
        from ._check import Issue

        return Issue
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def defaults(version: tuple[int, int] | str):
    """A context manager: trees built inside take the defaults of Blender
    ``version`` for every parameter their script leaves out, over what the
    project declares (``[tool.nodebpy] defaults``, the extension's
    ``blender_version_min``, ``[tool.nodebpy] blender``)::

        with nodebpy.targets.defaults("5.3"), g.tree():
            ...
    """
    from ._bake import defaults as _defaults

    return _defaults(version)


@dataclass(frozen=True)
class Divergence:
    """A default that differs between two Blender versions: the ``setting``
    or the input ``socket`` (for its ``socket_type``) of ``node`` starts with
    ``values[i]`` in the i-th version compared."""

    tree: str
    node: str
    setting: str | None
    socket: str | None
    socket_type: str | None
    values: tuple[Any, ...]

    def __str__(self) -> str:
        where = (
            self.setting
            if self.setting is not None
            else f"input {self.socket!r} ({self.socket_type})"
        )
        values = " -> ".join(json.dumps(value) for value in self.values)
        return f"{self.tree} {self.node}: {where}: {values}"


def divergences(*versions: tuple[int, int] | str) -> list[Divergence]:
    """The defaults that differ between Blender ``versions`` (two or more),
    for the nodes, settings and inputs they all have."""
    if len(versions) < 2:
        raise ValueError("divergences() compares two versions or more")
    trees = [catalog(version)["trees"] for version in versions]
    found = []
    for tree in sorted(set.intersection(*(set(t) for t in trees))):
        nodes = [t[tree] for t in trees]
        for node in sorted(set.intersection(*(set(n) for n in nodes))):
            entries = [n[node] for n in nodes]
            settings = set.intersection(*(set(e["defaults"]) for e in entries))
            for setting in sorted(settings):
                values = tuple(e["defaults"][setting] for e in entries)
                if len({json.dumps(v) for v in values}) > 1:
                    found.append(Divergence(tree, node, setting, None, None, values))
            inputs = set.intersection(*(set(e["inputs"]) for e in entries))
            for socket in sorted(inputs):
                defaults = [e["inputs"][socket].get("defaults", {}) for e in entries]
                for socket_type in sorted(
                    set.intersection(*(set(d) for d in defaults))
                ):
                    values = tuple(d[socket_type] for d in defaults)
                    if len({json.dumps(v) for v in values}) > 1:
                        found.append(
                            Divergence(tree, node, None, socket, socket_type, values)
                        )
    return found


def add_parser(sub) -> None:
    parser = sub.add_parser(
        "targets",
        help="Compare what Blender versions offer to node trees, check trees.",
        description=(
            "divergences: list the defaults that differ between Blender "
            "versions, the values a script leaves to Blender (a setting not "
            "passed, an input left at UNSET) getting another value on one "
            "of them. check: run a script (or open a .blend) and check every "
            "material it holds against --target (gltf: what Blender's glTF "
            "exporter reads). Both exit with 1 when they find something. "
            "stubs: write nodebpy's API narrowed to --target, for the editor."
        ),
    )
    parser.add_argument(
        "what", choices=["check", "divergences", "names", "stubs", "versions"]
    )
    parser.add_argument(
        "versions",
        nargs="*",
        help="divergences: Blender versions to compare (5.2 5.3); check: the "
        "script or .blend file",
    )
    parser.add_argument(
        "--target",
        action="append",
        default=[],
        help="check: a target to check against (repeatable); stubs: the "
        "target to write the stubs of",
    )
    parser.add_argument(
        "--out",
        default=".nodebpy/stubs",
        help="stubs: the folder to write them in (default .nodebpy/stubs)",
    )


def run(args: argparse.Namespace) -> None:
    if args.what == "names":
        print("\n".join(names()))
        return
    if args.what == "check":
        _run_check(args.versions, args.target)
        return
    if args.what == "stubs":
        _run_stubs(args.target, args.out)
        return
    if args.what == "versions":
        print("\n".join(f"{major}.{minor}" for major, minor in versions()))
        return
    chosen = args.versions or [f"{a}.{b}" for a, b in versions()]
    try:
        found = divergences(*chosen)
    except (LookupError, ValueError) as error:
        raise SystemExit(str(error)) from None
    for divergence in found:
        print(f"warning: default value divergence: {divergence}")
    print(f"{len(found)} default value divergences between {', '.join(chosen)}")
    if found:
        raise SystemExit(1)


def _run_check(paths: list[str], chosen: list[str]) -> None:
    """Run each script (or open each .blend) and check its materials."""
    import runpy

    import bpy

    if len(paths) != 1:
        raise SystemExit("targets check takes one script or .blend file")
    if not chosen:
        raise SystemExit(f"targets check needs --target ({', '.join(names())})")
    path = paths[0]
    if path.endswith(".blend"):
        bpy.ops.wm.open_mainfile(filepath=path)
    else:
        runpy.run_path(path, run_name="__main__")
    try:
        found = [
            issue
            for material in bpy.data.materials
            if material.node_tree is not None
            for issue in check(material, *chosen)
        ]
    except ValueError as error:
        raise SystemExit(str(error)) from None
    for issue in found:
        print(issue)
    print(f"{len(found)} issues against {', '.join(chosen)}")
    if found:
        raise SystemExit(1)


def _run_stubs(chosen: list[str], out: str) -> None:
    if len(chosen) != 1:
        raise SystemExit(f"targets stubs needs one --target ({', '.join(names())})")
    try:
        path = write_stubs(chosen[0], out)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    print(f"Stubs of nodebpy for target {chosen[0]!r} written to {path}")
    print("Put them ahead of nodebpy for the type checker, in pyproject.toml:")
    print(f'  [tool.ty.environment]\n  extra-paths = ["{path}"]')
