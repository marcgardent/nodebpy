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
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import Any

__all__ = ["Divergence", "catalog", "defaults", "divergences", "versions"]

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
        help="Compare what Blender versions offer to node trees.",
        description=(
            "divergences: list the defaults that differ between Blender "
            "versions, the values a script leaves to Blender (a setting not "
            "passed, an input left at UNSET) getting another value on one "
            "of them. Exits with 1 when there are some."
        ),
    )
    parser.add_argument("what", choices=["divergences", "versions"])
    parser.add_argument(
        "versions", nargs="*", help="Blender versions to compare (5.2 5.3)"
    )


def run(args: argparse.Namespace) -> None:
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
