"""The targets: what one destination reads of a node tree, one JSON file each.

A target names the kinds of tree, the socket types and the nodes a destination
takes, and, for a destination that reads patterns rather than nodes, the
``rules`` on what may feed each input of a node. ``gltf.json`` is Blender's glTF
exporter; ``cycles.json`` and ``eevee.json`` are Blender's render engines,
each reading the output that renders for it. Node names are nodebpy's (the shader classes, ``PrincipledBSDF``);
an input is named by its socket's name in snake case (``base_color``), by its
identifier when several inputs of the node share the name (``value_001``).
"""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass, field
from functools import cache
from importlib.resources import files
from typing import Any

# The catalogs of Blender's versions share the folder: they are not targets
_CATALOG_PREFIX = "blender-"


@dataclass(frozen=True)
class Target:
    """What one destination reads of a node tree.

    ``rules`` maps ``"Node.input"`` (``"Node.*"`` for its other inputs, a node
    setting by its property name, ``"Node.a+b"`` for several inputs read
    together, ``"Node"`` for the node as a whole) to the feeds it accepts:
    ``constant``, ``any``, ``Node``, ``Node.output``, ``a × b``, a literal
    (``0.0``, ``true``), ``≠ 0.0``, a tuple ``(0.0, 0.0, constant)``,
    ``named`` (a Value node) or the name of one of ``patterns``.
    """

    name: str
    description: str = ""
    # The kinds of tree it takes: shader, geometry, compositor
    kinds: tuple[str, ...] = ()
    # The socket types the interface of a tree or group it reads may have;
    # left empty, any
    types: tuple[str, ...] = ()
    # The nodes it takes, by nodebpy class name; left empty, every node but
    # those ``refused``
    nodes: tuple[str, ...] = ()
    # What it does not read: a node (``Bevel``) or one output of a node
    # (``LightPath.ray_length``), by nodebpy class name and output key
    refused: tuple[str, ...] = ()
    # The render engine it reads for, ``CYCLES`` or ``EEVEE``: the tree is read
    # from the output that renders for that engine, as Blender picks it (one
    # of that engine first, else one for all); empty, from the active output
    engine: str = ""
    # Node groups the destination reads as nodes: the start of the group's
    # name -> {"node": the name the rules give it, "inputs": those it reads}
    groups: dict[str, dict[str, Any]] = field(default_factory=dict)
    # The placeholders of each pattern, which its rules name
    placeholders: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # Expressions a rule names as a feed, in Python syntax: a call is a node,
    # its settings in brackets (``Math[GREATER_THAN](value, threshold)``), a
    # formula a Math node (``1.0 - x``, ``round(x)``, ``atan2(y, x)``)
    patterns: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # The nodes the destination computes when their inputs are values
    folded: tuple[str, ...] = ()
    # The nodes the destination reads one of: the last its output reaches
    once: tuple[str, ...] = ()
    rules: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def takes(self, node: str) -> bool:
        """Whether it reads node ``node``, a nodebpy class name."""
        if node in self.refused:
            return False
        return node in self.nodes if self.nodes else True

    def pattern(self, name: str) -> list[ast.expr]:
        """The expressions of pattern ``name``, parsed."""
        return [_parsed(text) for text in self.patterns[name]]


@cache
def _parsed(text: str) -> ast.expr:
    return ast.parse(text, mode="eval").body


def names() -> list[str]:
    """The targets nodebpy has, by name."""
    return sorted(
        entry.name.removesuffix(".json")
        for entry in files(__package__).iterdir()
        if entry.name.endswith(".json") and not entry.name.startswith(_CATALOG_PREFIX)
    )


@cache
def load(name: str) -> Target:
    """The target of that name; ``ValueError`` naming those there are."""
    if name not in names():
        raise ValueError(f"unknown target {name!r}; targets: {', '.join(names())}")
    data = json.loads((files(__package__) / f"{name}.json").read_text())
    tuples = ("kinds", "types", "nodes", "refused", "folded", "once")
    return Target(
        name=data["name"],
        description=data.get("description", ""),
        engine=data.get("engine", ""),
        groups=data.get("groups", {}),
        placeholders={k: tuple(v) for k, v in data.get("placeholders", {}).items()},
        patterns={k: tuple(v) for k, v in data.get("patterns", {}).items()},
        rules={k: tuple(v) for k, v in data.get("rules", {}).items()},
        **{k: tuple(data.get(k, ())) for k in tuples},
    )
