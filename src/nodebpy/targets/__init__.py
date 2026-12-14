"""What each Blender version offers to node trees.

One catalog per Blender version nodebpy supports, written in that Blender by
``python -m gen.catalog``: for each tree type, its nodes by ``bl_idname``,
each with its settings (an enum's values, or the property's type), and its
input and output sockets in any mode (the types a socket takes, a menu's
items)::

    {"blender": "5.2.5 LTS",
     "trees": {"GeometryNodeTree": {"FunctionNodeRandomValue": {
         "settings": {"data_type": ["BOOLEAN", "FLOAT", "FLOAT_VECTOR", "INT"]},
         "inputs": {"Max": {"types": ["INT", "VALUE", "VECTOR"]}, ...},
         "outputs": {"Value": {"types": ["BOOLEAN", "INT", "VALUE", "VECTOR"]}}}}}}

A catalog describes Blender, not nodebpy: it holds the nodes nodebpy writes by
hand or leaves out too.
"""

from __future__ import annotations

import json
import re
from functools import cache
from importlib.resources import files
from typing import Any

__all__ = ["catalog", "versions"]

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
