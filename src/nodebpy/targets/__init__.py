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
glTF exporter; ``cycles.json`` and ``eevee.json``: what each render engine
renders, from the output that renders for it). :func:`check` reads a built tree as that destination does and
reports what it would not read::

    issues = nodebpy.targets.check(material, "gltf")
    # [Issue(what="link", name="PrincipledBSDF.roughness ← Math(NoiseTexture)", ...)]

A project names its target once, in its ``pyproject.toml``, like a container
image tag: the oldest Blender it supports and where its materials go::

    [tool.nodebpy]
    target = "blender@5.2-gltf"     # or "blender@5.2", or "gltf"

Every material it builds is then checked as its ``with`` block ends, each
issue a :class:`TargetWarning` at the line that writes it (``Issue.source``):
the line that links what feeds a refused input, or adds a refused node.
A material can also hold one branch per reader, glTF, Cycles or EEVEE
(``with mat.gltf() as n:``, ``with mat.cycles() as n:``, ``with
mat.eevee() as n:``, ``n`` its nodes narrowed by the stubs), each
checked against its variant's target from the output its reader reads; the
project's target is the variant of what is written outside a block. A node
of one variant feeding one outside it is a :class:`VariantWarning`.
``nodebpy targets check script.py`` prints those issues for an editor or a CI.
And ``nodebpy stubs`` (:func:`install_stubs`) writes nodebpy's API narrowed to
both in the project's environment, so the editor underlines what either lacks
as the line is typed.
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
    from ._check import Issue, TargetWarning, VariantWarning
    from ._source import Source

__all__ = [
    "Divergence",
    "Issue",
    "Source",
    "TargetWarning",
    "VariantWarning",
    "catalog",
    "check",
    "defaults",
    "divergences",
    "install_stubs",
    "names",
    "versions",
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
    """The targets a tree can be checked against: ``["cycles", "eevee", "gltf"]``."""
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


def install_stubs(
    target: str | None = None,
    blender: tuple[int, int] | str | None = None,
    *,
    site=None,
):
    """Write nodebpy's API narrowed to Blender ``blender`` and to ``target``
    as the stub-only package ``nodebpy-stubs`` in ``site`` (the running
    environment's site-packages), which type checkers read ahead of nodebpy
    with no configuration; returns its folder.

    Left out, both come from the project in the current folder,
    ``[tool.nodebpy] target = "blender@5.2-gltf"`` (an extension's
    ``blender_version_min`` before the target's Blender). With neither, the
    stubs are removed and ``None`` returned.

    The editor then underlines a node, an input or a setting value the older
    Blender has not, and one the target does not read."""
    import sysconfig
    from pathlib import Path

    from . import _bake, _stubs

    site = Path(site or sysconfig.get_path("purelib"))
    if target is None and blender is None:
        here = Path.cwd().resolve()
        target = _bake.target(here)[1]
        blender = _bake.minimum(here)
    version = _version(blender) if blender is not None else None
    if target is None and version is None:
        _stubs.remove(site)
        return None
    return _stubs.install(target, version, site)


def __getattr__(name: str):
    if name in ("Issue", "Source", "TargetWarning", "VariantWarning"):
        from . import _check

        return getattr(_check, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def defaults(version: tuple[int, int] | str):
    """A context manager: trees built inside take the defaults of Blender
    ``version`` for every parameter their script leaves out, over what the
    project declares (``[tool.nodebpy] defaults``, the extension's
    ``blender_version_min``, the Blender of ``[tool.nodebpy] target``)::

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
        help="Compare Blender versions, check scripts against a target.",
        description=(
            "divergences: list the defaults that differ between Blender "
            "versions. names: the targets a project's [tool.nodebpy] target "
            "can name. versions: the Blender versions with a catalog. check: "
            "run scripts and report, at the line that writes it, what their "
            "materials lose on their target. check-blend: the same for the "
            "materials of .blend files, opened in the background."
        ),
    )
    what = parser.add_subparsers(dest="what", required=True)
    divergences_parser = what.add_parser(
        "divergences",
        help="The defaults that differ between Blender versions.",
        description=(
            "List the defaults that differ between Blender versions, the "
            "values a script leaves to Blender (a setting not passed, an "
            "input left at UNSET) getting another value on one of them. "
            "Exits with 1 when there are some."
        ),
    )
    divergences_parser.add_argument(
        "versions", nargs="*", help="Blender versions to compare (5.2 5.3)"
    )
    what.add_parser(
        "names", help="The variants a project's target can name (blender@5.2-gltf)."
    )
    what.add_parser("versions", help="The Blender versions with a catalog.")
    from . import _report

    _report.add_arguments(
        what.add_parser(
            "check",
            help="Report what the materials of scripts lose, at their lines.",
            description=(_report.__doc__ or "").split("\n\n")[1].replace("\n", " "),
        )
    )
    from . import _blend

    _blend.add_arguments(
        what.add_parser(
            "check-blend",
            help="Report what the materials of .blend files lose, headless.",
            description=(_blend.__doc__ or "").split("\n\n")[0].replace("\n", " "),
        )
    )
    sub.add_parser(
        "stubs",
        help="Narrow nodebpy to the project's Blender and target, for the editor.",
        description=(
            "Write nodebpy's API narrowed to the target the project in the "
            'current folder declares ([tool.nodebpy] target = "gltf" in '
            "pyproject.toml) as the stub-only package nodebpy-stubs in this "
            "environment: the editor then underlines what the target loses. "
            "Removes them when the project declares no target. Run it again "
            "after updating nodebpy."
        ),
    )


def run(args: argparse.Namespace) -> None:
    if args.what == "names":
        print("\n".join(names()))
        return
    if args.what == "versions":
        print("\n".join(f"{major}.{minor}" for major, minor in versions()))
        return
    if args.what == "check-blend":
        from . import _blend

        _blend.run(args)
        return
    if args.what == "check":
        from . import _report

        _report.run(args)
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


def run_stubs(args: argparse.Namespace) -> None:
    try:
        path = install_stubs()
    except ValueError as error:
        raise SystemExit(str(error)) from None
    if path is None:
        print("No [tool.nodebpy] target here: no nodebpy stubs.")
    else:
        print(f"nodebpy narrowed to the project, in {path}")
