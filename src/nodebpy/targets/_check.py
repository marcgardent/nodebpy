"""Check a built node tree against a target: what its destination does not read.

The tree is read as its destination reads it, from its output: the active
Material Output of a material (and the groups the target reads as nodes, such
as glTF's ``glTF Material Output``), the Group Output of a group checked alone.
A link goes through reroutes, and through a node group into the nodes it
holds, as Blender's glTF exporter reads a group. A node nothing reads is not
checked: the destination never sees it.
"""

from __future__ import annotations

import ast
import re
import warnings
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import bpy

from . import _source
from ._source import Source
from ._target import Target, load

KINDS = {
    "ShaderNodeTree": "shader",
    "GeometryNodeTree": "geometry",
    "CompositorNodeTree": "compositor",
}
TIMES = "×"
# A group nested deeper than this is not read through (a group holding itself)
MAX_DEPTH = 32
# The node a formula of a pattern writes, by its operator
FORMULAS: dict[type[ast.operator], str] = {
    ast.Add: "ADD",
    ast.Sub: "SUBTRACT",
    ast.Mult: "MULTIPLY",
    ast.Div: "DIVIDE",
}
# The Math operation of a function a pattern calls
FUNCTIONS = {"round": "ROUND", "atan2": "ARCTAN2"}
_CONSTANT_NODES = ("ShaderNodeValue", "ShaderNodeRGB")
# The class names nodebpy gives several of: the one the rules use
_PREFERRED = {
    "ShaderNodeValue": "Value",
    "ShaderNodeGroup": "Group",
    "GeometryNodeGroup": "Group",
    "CompositorNodeGroup": "Group",
}


@dataclass(frozen=True)
class Issue:
    """Something a tree uses that its target does not read.

    ``what`` is ``kind``, ``output``, ``type``, ``node`` or ``link``;
    ``name`` what is outside: an output the target does not read (``no
    output for ALL (CYCLES, EEVEE only)``), a node, a type, ``Node.input ←
    what feeds it``, a node refused as a whole by its inputs
    (``MixShader(LightPath, TransparentBSDF, Emission)``).
    ``node`` is where: the node's name, after the group nodes read through
    (``rough/Principled BSDF``).

    ``source`` is the place in the script that wrote it, when nodebpy built
    it: the line that links what feeds a refused input, or that adds a
    refused node. ``notes`` adds the places of what it involves, as
    ``(what, source)``: the node that feeds a refused input.
    """

    what: str
    name: str
    node: str
    tree: str
    target: str
    source: Source | None = field(default=None, compare=False)
    notes: tuple[tuple[str, Source], ...] = field(default=(), compare=False)

    def __str__(self) -> str:
        where = f" (node {self.node!r})" if self.node else ""
        return (
            f"{self.tree}: {self.what} {self.name!r} outside target "
            f"{self.target!r}{where}"
        )


class TargetWarning(UserWarning):
    """A material built in a project that declares a target holds what the
    target loses; raised at the line that writes it (``issue.source``), else
    at the line that builds the material."""

    def __init__(self, message: str, issue: Issue | None = None):
        super().__init__(message)
        self.issue = issue


class EngineWarning(UserWarning):
    """A node of one engine's variant of a material or world (``with
    mat.cycles():``) feeds a node outside it, so the other engine renders it
    too; raised at the line that links them."""


@dataclass(frozen=True)
class Found:
    """An issue of a material built while :func:`collecting`, and where it
    is: ``issue.source``, else the line that builds the material."""

    issue: Issue
    at: Source


_COLLECTING: ContextVar[tuple[list[Found], str | None] | None] = ContextVar(
    "nodebpy_target_issues", default=None
)


@contextmanager
def collecting(target: str | None = None) -> Generator[list[Found]]:
    """Materials built in this block are checked against ``target``, else
    their project's, and their issues gathered in the list it gives rather
    than warned of."""
    if target is not None:
        load(target)  # an unknown target says which there are now
    found: list[Found] = []
    token = _COLLECTING.set((found, target))
    try:
        yield found
    finally:
        _COLLECTING.reset(token)


def warn_built(builder: Any, file: Path, line: int) -> None:
    """Check a material just built against its project's target
    (``[tool.nodebpy] target = "blender@5.2-gltf"``), and a material or world
    with engine variants (``with mat.cycles():``) against what each engine
    renders; warn of each issue at the line that writes it, else at
    ``file:line``."""
    from ..builder._engines import engines
    from ._bake import target

    owner = getattr(builder, "material", None) or getattr(builder, "world", None)
    if not isinstance(owner, (bpy.types.Material, bpy.types.World)):
        return
    collector = _COLLECTING.get()
    names = [engine.lower() for engine in engines(owner.node_tree)]
    if isinstance(owner, bpy.types.Material):
        variant = (collector[1] if collector else None) or target(file.parent)[1]
        if variant is not None and variant not in names:
            names.insert(0, variant)
    if not names:
        return
    built = Source(str(file), line)
    for issue in check(owner, *names):
        at = issue.source or built
        if collector is not None:
            collector[0].append(Found(issue, at))
            continue
        warnings.warn_explicit(
            TargetWarning(str(issue), issue), TargetWarning, at.file, at.line
        )


def check(tree: Any, *targets: str) -> list[Issue]:
    """The issues of ``tree`` against each of ``targets``: [] when it fits.

    ``tree`` is a ``bpy`` node tree, a material or world (its node tree), or
    a nodebpy ``TreeBuilder``. A target is named: ``"gltf"``.
    """
    node_tree = _node_tree(tree)
    found: list[Issue] = []
    for name in targets:
        found += _Reader(node_tree, load(name)).issues()
    return found


def _tree_name(tree: bpy.types.NodeTree) -> str:
    """A tree's name, that of its material or world for one of theirs."""
    if tree.is_embedded_data:
        for owner in (*bpy.data.materials, *bpy.data.worlds):
            if owner.node_tree == tree:
                return owner.name
    return tree.name


def _node_tree(tree: Any) -> bpy.types.NodeTree:
    owner = getattr(tree, "material", None) or getattr(tree, "world", None)
    if owner is not None and not isinstance(tree, bpy.types.ID):
        tree = owner  # a TreeBuilder of a material or world
    if isinstance(tree, bpy.types.NodeTree):
        return tree
    node_tree = getattr(tree, "node_tree", None)
    if isinstance(node_tree, bpy.types.NodeTree):
        return node_tree
    inner = getattr(tree, "tree", None)
    if isinstance(inner, bpy.types.NodeTree):
        return inner
    raise TypeError(
        f"check() takes a node tree, a material, a world or a TreeBuilder, "
        f"not {type(tree).__name__}"
    )


@cache
def _class_names(kind: str) -> dict[str, str]:
    """bl_idname -> nodebpy class name, of the nodes of a kind of tree."""
    import nodebpy

    module = getattr(nodebpy, kind)
    found: dict[str, str] = {}
    for name in sorted(dir(module)):
        idname = getattr(getattr(module, name), "_bl_idname", None)
        if name[:1].isupper() and isinstance(idname, str):
            found.setdefault(idname, name)
    found.update(_PREFERRED)
    return found


def _snake(text: str) -> str:
    return re.sub(r"\W+", "_", text.strip().lower()).strip("_")


def _enabled(sockets) -> list[bpy.types.NodeSocket]:
    return [s for s in sockets if s.enabled]


def _keys(sockets) -> dict[str, str]:
    """identifier -> key of the enabled sockets: the name in snake case, the
    identifier when another enabled socket has the same name."""
    sockets = _enabled(sockets)
    names = [s.name for s in sockets]
    return {
        s.identifier: _snake(s.name)
        if names.count(s.name) == 1
        else _snake(s.identifier)
        for s in sockets
    }


# The outputs that render a material or world, for one engine or all
_OUTPUTS = ("ShaderNodeOutputMaterial", "ShaderNodeOutputWorld")


def _active(node: bpy.types.Node) -> bool:
    return bool(getattr(node, "is_active_output", False))


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-4


# ---- What feeds an input


@dataclass(frozen=True)
class _Node:
    """A node, with the group nodes read through to reach it."""

    path: tuple[bpy.types.Node, ...]
    node: bpy.types.Node

    @property
    def key(self) -> tuple[int, ...]:
        return (*(n.as_pointer() for n in self.path), self.node.as_pointer())

    @property
    def where(self) -> str:
        return "/".join(n.name for n in (*self.path, self.node))


@dataclass(frozen=True)
class _Const:
    """A value rather than a link: an input nothing links, or a parameter of
    the group checked alone."""

    value: Any
    parameter: str | None = None


@dataclass(frozen=True)
class _Out:
    """An output of a node."""

    at: _Node
    socket: bpy.types.NodeSocket


@dataclass(frozen=True)
class _Whole:
    """A node itself, as a placeholder of a pattern holds it (``s`` of ``s.z``)."""

    at: _Node


@dataclass(frozen=True)
class _Values:
    """The values of several inputs that a rule reads together."""

    items: tuple[Any, ...]
    colors: tuple[bool, ...]


ABSENT = object()  # the input of a node the tree does not have


@dataclass
class _State:
    """What a match found: what its placeholders hold, the nodes it reads."""

    held: dict[str, Any] = field(default_factory=dict)
    eaten: set[tuple[int, ...]] = field(default_factory=set)

    def copy(self) -> _State:
        return _State(dict(self.held), set(self.eaten))

    def take(self, other: _State) -> None:
        self.held, self.eaten = other.held, other.eaten


def _value(socket: Any) -> Any:
    value = getattr(socket, "default_value", None)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    try:
        return tuple(value)
    except TypeError:
        return value


def _word(value: Any) -> str:
    """A setting's value as the rules write it."""
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, bpy.types.ID):
        return value.name
    return str(value)


class _Reader:
    """A tree read against one target."""

    def __init__(self, tree: bpy.types.NodeTree, target: Target):
        self.tree, self.target = tree, target
        self.tree_name = _tree_name(tree)
        self.kind = KINDS.get(tree.bl_idname, tree.bl_idname)
        self.one: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {}
        self.many: dict[str, list[tuple[list[str], tuple[str, ...]]]] = {}
        self.whole: dict[str, tuple[str, ...]] = {}
        for k, feeds in target.rules.items():
            node, dot, inp = k.partition(".")
            if not dot:
                self.whole[node] = feeds
            elif "+" in inp:
                inputs = [i.strip().lower() for i in inp.split("+")]
                self.many.setdefault(node, []).append((inputs, feeds))
            else:
                self.one.setdefault(node, {})[inp.lower()] = (inp, feeds)

    # -- The tree as its destination reads it

    def group_of(self, node: bpy.types.Node) -> dict[str, Any] | None:
        """What the target reads a group node as, None for another node."""
        tree = getattr(node, "node_tree", None)
        if (
            node.bl_idname not in ("ShaderNodeGroup", "GeometryNodeGroup")
            or tree is None
        ):
            return None
        name = tree.name.lower()
        return next(
            (
                g
                for start, g in self.target.groups.items()
                if name.startswith(start.lower())
            ),
            None,
        )

    def name(self, at: _Node) -> str:
        group = self.group_of(at.node)
        if group is not None:
            return group["node"]
        return _class_names(self.kind).get(at.node.bl_idname, at.node.bl_idname)

    def keys(self, at: _Node) -> dict[str, str]:
        """identifier -> key of the enabled inputs of a node: those of a group
        the target reads as a node by their names, as the destination does."""
        group = self.group_of(at.node)
        if group is None:
            return _keys(at.node.inputs)
        return {
            s.identifier: s.name
            if s.name in group["inputs"]
            else f"{s.name} (not read)"
            for s in _enabled(at.node.inputs)
        }

    def inputs(self, at: _Node) -> list[tuple[str, bpy.types.NodeSocket]]:
        keys = self.keys(at)
        return [(keys[s.identifier], s) for s in _enabled(at.node.inputs)]

    def input(self, at: _Node, key: str) -> bpy.types.NodeSocket | None:
        return next((s for k, s in self.inputs(at) if k.lower() == key.lower()), None)

    def feed(self, path: tuple, socket: bpy.types.NodeSocket) -> Any:
        """What feeds an input: a value, or an output of a node."""
        links = [
            link for link in socket.links or () if not link.is_muted and link.is_valid
        ]
        if not links or links[0].from_node is None or links[0].from_socket is None:
            return _Const(_value(socket))
        return self.source(path, links[0].from_node, links[0].from_socket)

    def source(
        self, path: tuple, node: bpy.types.Node, out: bpy.types.NodeSocket
    ) -> Any:
        if node.bl_idname == "NodeReroute":
            return self.feed(path, node.inputs[0])
        if node.bl_idname == "NodeGroupInput":
            if not path:
                return _Const(self.parameter_default(out), parameter=out.name)
            group = path[-1]
            outer = next(s for s in group.inputs if s.identifier == out.identifier)
            return self.feed(path[:-1], outer)
        inner = getattr(node, "node_tree", None)
        if (
            inner is not None
            and node.bl_idname.endswith("NodeGroup")
            and self.group_of(node) is None
            and len(path) < MAX_DEPTH
        ):
            output = next(
                (
                    n
                    for n in inner.nodes
                    if n.bl_idname == "NodeGroupOutput" and _active(n)
                ),
                None,
            )
            if output is None:
                return _Const(None)
            socket = next(s for s in output.inputs if s.identifier == out.identifier)
            return self.feed((*path, node), socket)
        return _Out(_Node(path, node), out)

    def parameter_default(self, out: bpy.types.NodeSocket) -> Any:
        interface = self.tree.interface
        if interface is None:
            return None
        for item in interface.items_tree:
            if getattr(item, "identifier", None) == out.identifier:
                return _value(item)
        return None

    def roots(self) -> list[_Node]:
        """The nodes the destination starts reading from."""
        nodes = self.tree.nodes
        rendered = self.rendered()
        outputs = [rendered] if rendered is not None else []
        outputs = (
            outputs
            or [
                n
                for n in nodes
                if n.bl_idname == "ShaderNodeOutputMaterial"
                and _active(n)
                and getattr(n, "target", "ALL") in ("ALL", "EEVEE")
            ]
            or [
                n
                for n in nodes
                if n.bl_idname == "ShaderNodeOutputMaterial" and _active(n)
            ]
        )
        if not outputs:
            outputs = [
                n for n in nodes if n.bl_idname == "NodeGroupOutput" and _active(n)
            ]
        groups = [n for n in nodes if self.group_of(n) is not None]
        return [_Node((), n) for n in outputs[:1] + groups]

    def rendered(self) -> bpy.types.Node | None:
        """The output a target read for one engine reads, as Blender picks it
        for that engine: one of the engine, else one for all (for ``ALL``,
        one for all only), the active one first. None for another target, or
        a tree without one."""
        engine = self.target.engine
        if not engine or not isinstance(self.tree, bpy.types.ShaderNodeTree):
            return None
        return self.tree.get_output_node(engine)  # ty: ignore[invalid-argument-type]

    def unread(self) -> list[Issue]:
        """A material or world whose outputs all render for another engine
        than the one the target reads: it reads nothing of it."""
        engine = self.target.engine
        outputs = [n for n in self.tree.nodes if n.bl_idname in _OUTPUTS]
        if not engine or not outputs or self.rendered() is not None:
            return []
        targets = ", ".join(sorted({getattr(n, "target", "ALL") for n in outputs}))
        return [
            Issue(
                "output",
                f"no output for {engine} ({targets} only)",
                outputs[0].name,
                self.tree_name,
                self.target.name,
                _source.of_node(outputs[0]),
            )
        ]

    def reached(self) -> list[_Node]:
        """The nodes the destination reads, each once, in the order it reaches
        them: from each root, its inputs in order, depth first."""
        out: list[_Node] = []
        seen: set[tuple[int, ...]] = set()

        def walk(at: _Node) -> None:
            if at.key in seen:
                return
            seen.add(at.key)
            out.append(at)
            for socket in _enabled(at.node.inputs):
                v = self.feed(at.path, socket)
                if isinstance(v, _Out):
                    walk(v.at)

        for root in self.roots():
            walk(root)
        return out

    # -- The issues

    def issues(self) -> list[Issue]:
        target = self.target
        if self.kind not in target.kinds:
            return [Issue("kind", self.kind, "", self.tree_name, target.name)]
        reached = self.reached()
        out: list[Issue] = self.unread()
        out += self.type_issues(reached)
        for at in reached:
            # The Group Output of a group checked alone is its output, not a node
            if (
                at.node.bl_idname == "NodeGroupOutput"
                or self.group_of(at.node) is not None
            ):
                continue
            if not target.takes(self.name(at)):
                out.append(
                    Issue(
                        "node",
                        self.name(at),
                        at.where,
                        self.tree_name,
                        target.name,
                        _source.of_node(at.node),
                    )
                )
        out += self.output_issues(reached)
        out += self.link_issues(reached)
        return out

    def output_issues(self, reached: list[_Node]) -> list[Issue]:
        """The links from an output the target refuses (``LightPath.ray_length``)
        into the nodes it reads, at the line that links them."""
        refused = {r for r in self.target.refused if "." in r}
        if not refused:
            return []
        out: list[Issue] = []
        for at in reached:
            for key, socket in self.inputs(at):
                fed = self.feed(at.path, socket)
                if not isinstance(fed, _Out):
                    continue
                keys = _keys(fed.at.node.outputs)
                output = f"{self.name(fed.at)}.{keys.get(fed.socket.identifier)}"
                if output in refused:
                    out.append(
                        Issue(
                            "link",
                            f"{self.name(at)}.{key} ← {output}",
                            at.where,
                            self.tree_name,
                            self.target.name,
                            _source.of_input(socket),
                            self.notes(fed),
                        )
                    )
        return out

    def type_issues(self, reached: list[_Node]) -> list[Issue]:
        """The interface sockets of the tree and of the groups read through
        whose type the target does not take."""
        out: list[Issue] = []
        groups: dict[int, bpy.types.Node] = {}
        for at in reached:
            for g in at.path:
                groups[g.as_pointer()] = g
        # The interface of the tree, a group checked alone
        sockets = [
            (n.name, s, self.interface_source(s))
            for n in self.tree.nodes
            if n.bl_idname in ("NodeGroupInput", "NodeGroupOutput")
            for s in (*n.inputs, *n.outputs)
        ]
        for g in groups.values():
            sockets += [
                (g.name, s, _source.of_node(g)) for s in (*g.inputs, *g.outputs)
            ]
        seen = set()
        for where, s, source in sockets:
            if (
                s.bl_idname == "NodeSocketVirtual"
                or not self.target.types
                or s.type in self.target.types
            ):
                continue
            if (where, s.type) not in seen:
                seen.add((where, s.type))
                out.append(
                    Issue(
                        "type",
                        s.type,
                        where,
                        self.tree_name,
                        self.target.name,
                        source,
                    )
                )
        return out

    def interface_source(self, socket: bpy.types.NodeSocket) -> Source | None:
        """Where the script adds the interface socket a Group Input or Group
        Output socket shows."""
        interface = self.tree.interface
        if interface is None:
            return None
        for item in interface.items_tree:
            if getattr(item, "identifier", None) == socket.identifier:
                return _source.of_item(item)
        return None

    def link_issues(self, reached: list[_Node]) -> list[Issue]:
        target = self.target
        eaten: set[tuple[int, ...]] = set()
        refused_whole: dict[tuple[int, ...], str] = {}
        for at in reached:
            feeds = self.whole.get(self.name(at))
            if feeds is None:
                continue
            st = _State()
            whole = self.whole_value(at)
            if self.accepts(whole, feeds, False, st):
                eaten |= st.eaten - {at.key}
            else:
                refused_whole[at.key] = self.describe(whole)
        found: list[tuple[tuple[int, ...], Issue]] = []
        for at in reached:
            if at.key in refused_whole:
                issue = Issue(
                    "link",
                    refused_whole[at.key],
                    at.where,
                    self.tree_name,
                    target.name,
                    _source.of_node(at.node),
                )
                found.append((at.key, issue))
                continue
            name = self.name(at)
            mine = self.one.get(name)
            if mine is None:
                continue
            st = _State()
            for what, socket, fed in self.refused(
                at, mine, self.many.get(name, []), reached, st
            ):
                issue = Issue(
                    "link",
                    f"{name}.{what}",
                    at.where,
                    self.tree_name,
                    target.name,
                    _source.of_input(socket)
                    if socket is not None
                    else _source.of_node(at.node),
                    self.notes(fed),
                )
                found.append((at.key, issue))
            eaten |= st.eaten
        out = [issue for key, issue in found if key not in eaten]
        for node in target.once:
            reads = [
                at for at in reached if self.name(at) == node and at.key not in eaten
            ]
            out += [
                Issue(
                    "link",
                    f"{node} (not the one read)",
                    at.where,
                    self.tree_name,
                    target.name,
                    _source.of_node(at.node),
                )
                for at in reads[:-1]
            ]
        return out

    def whole_value(self, at: _Node) -> Any:
        outputs = _enabled(at.node.outputs)
        return _Out(at, outputs[0]) if outputs else _Whole(at)

    def refused(
        self, at, mine, many, reached, st
    ) -> list[tuple[str, bpy.types.NodeSocket | None, Any]]:
        """``input ← what feeds it`` of each input and setting the rules of a
        node refuse, less those a rule on several inputs takes together; with
        the input (None for a setting) and what feeds it."""
        refused: list[tuple[str, str, bpy.types.NodeSocket | None, Any]] = []
        values: dict[str, Any] = {}
        colors: dict[str, bool] = {}
        for key, socket in self.inputs(at):
            v = values[key.lower()] = self.feed(at.path, socket)
            colors[key.lower()] = self.color(socket)
            written, feeds = mine.get(key.lower(), mine.get("*", (None, None)))
            if feeds is None:
                continue
            if not self.accepts(v, feeds, colors[key.lower()], st):
                what = key if written == "*" else written
                refused.append((what, self.describe(v), socket, v))
        properties = at.node.bl_rna.properties
        for k, (written, feeds) in sorted(mine.items()):
            if k == "*" or k in values or k not in properties:
                continue
            value = getattr(at.node, k)
            word = _word(value)
            # `any` is any value set: a setting left empty (an image) is `none`
            takes = "any" in feeds and value is not None
            if not takes and word.lower() not in (f.lower() for f in feeds):
                refused.append((written, word, None, None))
        for inputs, feeds in many:
            if not any(r[0].lower() in inputs for r in refused):
                continue
            items, item_colors = [], []
            for i in inputs:
                if "." in i:
                    v, c = self.elsewhere(i, reached)
                else:
                    v, c = values.get(i, ABSENT), colors.get(i, False)
                items.append(v)
                item_colors.append(c)
            if self.accepts(
                _Values(tuple(items), tuple(item_colors)), feeds, False, st
            ):
                refused = [r for r in refused if r[0].lower() not in inputs]
        return [(f"{what} ← {fed}", socket, v) for what, fed, socket, v in refused]

    def elsewhere(self, name: str, reached: list[_Node]) -> tuple[Any, bool]:
        """``Node.input``: that input of the first node of that name, ABSENT
        when the tree has none."""
        node, _, inp = name.partition(".")
        at = next((a for a in reached if self.name(a).lower() == node), None)
        socket = self.input(at, inp) if at is not None else None
        if at is None or socket is None:
            return ABSENT, False
        return self.feed(at.path, socket), self.color(socket)

    @staticmethod
    def color(socket: bpy.types.NodeSocket) -> bool:
        return socket.type in ("RGBA", "VECTOR")

    # -- Values

    def constant(self, v: Any) -> bool:
        """Whether ``v`` is a value rather than a link: an input nothing links,
        a Value or RGB node, or a node the destination computes on values."""
        if isinstance(v, _Const):
            return True
        if not isinstance(v, _Out):
            return False
        if v.at.node.bl_idname in _CONSTANT_NODES:
            return True
        return self.name(v.at) in self.target.folded and all(
            self.constant(self.feed(v.at.path, s)) for s in _enabled(v.at.node.inputs)
        )

    def number(self, v: Any) -> float | None:
        if isinstance(v, _Out) and v.at.node.bl_idname == "ShaderNodeValue":
            return float(v.socket.default_value)
        if isinstance(v, _Const) and isinstance(v.value, (int, float)):
            return float(v.value)
        return None

    def multiply(self, v: Any, color: bool) -> tuple[Any, Any] | None:
        """The two values ``v`` multiplies as the destination reads it: on a
        color a Mix that multiplies colors with a factor of 1, on a number a
        Math that multiplies. None when it is not such a multiply."""
        if not isinstance(v, _Out):
            return None
        node, name = v.at.node, self.name(v.at)
        factor = self.input(v.at, "factor")
        if not color and name == "Math" and node.operation == "MULTIPLY":
            a, b = "value", "value_001"
        elif (
            color
            and name == "Mix"
            and node.blend_type == "MULTIPLY"
            and node.data_type == "RGBA"
            and factor is not None
            and self.number(self.feed(v.at.path, factor)) == 1.0
        ):
            a, b = "a", "b"
        else:
            return None
        sa, sb = self.input(v.at, a), self.input(v.at, b)
        if sa is None or sb is None:
            return None
        return self.feed(v.at.path, sa), self.feed(v.at.path, sb)

    # -- Matching a feed

    def accepts(self, v: Any, feeds, color: bool, st: _State) -> bool:
        """Whether one of ``feeds`` takes ``v``; ``st`` keeps what it found."""
        for feed in feeds:
            trial = st.copy()
            terms = [t.strip() for t in feed.split(TIMES)]
            if self.match(v, terms[0], terms[1:], color, trial):
                st.take(trial)
                return True
        return False

    def match(self, v, core: str, around: list[str], color: bool, st: _State) -> bool:
        """Whether ``v`` is ``core`` multiplied by each of ``around``, peeled
        one at a time from the outside, in any order."""
        if not around:
            return self.term(v, core, color, st)
        m = self.multiply(v, color)
        if m is None:
            return False
        x, y = m
        for i, t in enumerate(around):
            rest = around[:i] + around[i + 1 :]
            for one, other in ((x, y), (y, x)):
                trial = st.copy()
                if self.term(one, t, color, trial) and self.match(
                    other, core, rest, color, trial
                ):
                    st.take(trial)
                    return True
        return False

    def term(self, v, t: str, color: bool, st: _State) -> bool:
        if t == "constant":
            return self.constant(v)
        if t == "any":
            self.eat(v, st)
            return True
        if t.startswith("("):
            return self.tuple_of(v, [i.strip() for i in t.strip("()").split(",")])
        if t.startswith("≠"):
            n = self.number(v)
            return self.constant(v) and not (n is not None and _close(n, float(t[1:])))
        if t == "named":
            return isinstance(v, _Out) and v.at.node.bl_idname == "ShaderNodeValue"
        if t in ("true", "false"):
            return isinstance(v, _Const) and v.value is (t == "true")
        if _is_number(t):
            n = self.number(v)
            return n is not None and _close(n, float(t))
        if t in self.target.patterns:
            return self.pattern(v, t, color, st)
        name, _, out = t.partition(".")
        if isinstance(v, _Whole):
            return not out and self.name(v.at) == name
        if not isinstance(v, _Out) or self.name(v.at) != name:
            return False
        return not out or self.output_key(v) == out.lower()

    def output_key(self, v: _Out) -> str:
        return _keys(v.at.node.outputs).get(v.socket.identifier, "")

    def tuple_of(self, v, items: list[str]) -> bool:
        if not isinstance(v, _Const) or not isinstance(v.value, tuple):
            return False
        if len(v.value) != len(items):
            return False
        return all(
            want == "constant" or _close(float(x), float(want))
            for x, want in zip(v.value, items)
        )

    def pattern(self, v, name: str, color: bool, st: _State) -> bool:
        for p in self.target.pattern(name):
            trial = st.copy()
            if self.shape(v, p, name, color, trial):
                st.take(trial)
                return True
        return False

    def shape(self, v, p: ast.expr, name: str, color: bool, st: _State) -> bool:
        """Whether ``v`` has the shape of ``p``, an expression of pattern
        ``name`` whose placeholders take what their rules take, the same value
        wherever they appear."""
        if isinstance(p, ast.Name) and p.id in self.target.placeholders.get(name, ()):
            if p.id in st.held:
                return self.same(v, st.held[p.id])
            st.held[p.id] = v
            feeds = self.target.rules.get(f"{name}.{p.id}")
            return feeds is None or self.accepts(v, feeds, color, st)
        if isinstance(v, _Values):
            return (
                isinstance(p, ast.Tuple)
                and len(p.elts) == len(v.items)
                and all(
                    self.shape(x, q, name, c, st)
                    for x, q, c in zip(v.items, p.elts, v.colors)
                )
            )
        if v is ABSENT:
            return False
        number = _literal(p)
        if number is not None:
            n = self.number(v)
            return n is not None and _close(n, number)
        if isinstance(p, ast.Tuple):
            if not isinstance(v, _Const) or not isinstance(v.value, tuple):
                return False
            return len(v.value) == len(p.elts) and all(
                self.shape(_Const(x), q, name, False, st)
                for x, q in zip(v.value, p.elts)
            )
        if isinstance(p, ast.Attribute):
            if not isinstance(v, _Out) or self.output_key(v) != p.attr.lower():
                return False
            return self.shape(_Whole(v.at), p.value, name, False, st)
        if isinstance(p, (ast.Call, ast.BinOp)):
            return self.shape_node(v, p, name, st)
        return False

    def shape_node(self, v, p: ast.Call | ast.BinOp, name: str, st: _State) -> bool:
        """Whether ``v`` is the node ``p`` writes, taken whole, with the
        settings it writes and its inputs of the shapes it writes."""
        if isinstance(v, _Out):
            outputs = _enabled(v.at.node.outputs)
            if not outputs or outputs[0].identifier != v.socket.identifier:
                return False
            at = v.at
        elif isinstance(v, _Whole):
            at = v.at
        else:
            return False
        node, settings, args = _written(p)
        if self.name(at) != node:
            return False
        for setting, value in settings:
            prop = setting or _enum_of(at.node, value)
            if prop is None or str(getattr(at.node, prop, "")).lower() != value.lower():
                return False
        inputs = self.inputs(at)
        for i, (key, q) in enumerate(args):
            if key is None:
                socket = inputs[i][1] if i < len(inputs) else None
            else:
                socket = self.input(at, key)
            if socket is None:
                return False
            if not self.shape(
                self.feed(at.path, socket), q, name, self.color(socket), st
            ):
                return False
        st.eaten.add(at.key)
        return True

    def same(self, a, b) -> bool:
        """Whether two values a placeholder takes are one."""
        if isinstance(a, (_Out, _Whole)) and type(a) is type(b):
            if a.at.key != b.at.key:
                return False
            return not isinstance(a, _Out) or a.socket.identifier == b.socket.identifier
        na, nb = self.number(a), self.number(b)
        return na is not None and nb is not None and _close(na, nb)

    def eat(self, v, st: _State) -> None:
        """Every node ``v`` reads: a placeholder the destination does not read
        speaks for them."""
        todo = [v]
        while todo:
            x = todo.pop()
            if not isinstance(x, (_Out, _Whole)) or x.at.key in st.eaten:
                continue
            st.eaten.add(x.at.key)
            todo += [self.feed(x.at.path, s) for s in _enabled(x.at.node.inputs)]

    # -- What an issue says

    def notes(self, v: Any) -> tuple[tuple[str, Source], ...]:
        """Where the script adds the node that feeds a refused input."""
        if self.constant(v) or not isinstance(v, (_Out, _Whole)):
            return ()
        source = _source.of_node(v.at.node)
        if source is None:
            return ()
        return ((f"{self.describe(v)} is added here", source),)

    def describe(self, v) -> str:
        """What feeds an input, in short: ``constant``, ``NoiseTexture``,
        ``Math(ImageTexture, ImageTexture)``."""
        if self.constant(v):
            return "constant"
        if not isinstance(v, (_Out, _Whole)):
            return "value"
        inner = []
        for s in _enabled(v.at.node.inputs):
            fed = self.feed(v.at.path, s)
            if not self.constant(fed) and isinstance(fed, (_Out, _Whole)):
                inner.append(self.name(fed.at))
        node = self.name(v.at)
        return f"{node}({', '.join(inner)})" if inner else node


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def _literal(p: ast.expr) -> float | None:
    if isinstance(p, ast.Constant) and isinstance(p.value, (int, float)):
        return float(p.value)
    if isinstance(p, ast.UnaryOp) and isinstance(p.op, ast.USub):
        inner = _literal(p.operand)
        return None if inner is None else -inner
    return None


def _written(p: ast.Call | ast.BinOp):
    """(node, [(setting or None, value)], [(input key or None, expression)]) of
    what a pattern writes: a call, or a formula, which is a Math node."""
    if isinstance(p, ast.BinOp):
        return (
            "Math",
            [("operation", FORMULAS[type(p.op)])],
            [(None, p.left), (None, p.right)],
        )
    func, settings = p.func, []
    if isinstance(func, ast.Subscript):
        words = func.slice.elts if isinstance(func.slice, ast.Tuple) else [func.slice]
        settings = [(None, w.id) for w in words if isinstance(w, ast.Name)]
        func = func.value
    assert isinstance(func, ast.Name), ast.dump(p)
    args = [(None, a) for a in p.args] + [(k.arg, k.value) for k in p.keywords]
    if func.id in FUNCTIONS:
        return "Math", [("operation", FUNCTIONS[func.id])], args
    return func.id, settings, args


def _enum_of(node: bpy.types.Node, value: str) -> str | None:
    """The one enum setting of ``node`` that has ``value``, by position as a
    pattern writes it (``Math[GREATER_THAN]`` is its operation)."""
    found = [
        prop.identifier
        for prop in node.bl_rna.properties
        if prop.type == "ENUM"
        and value in {item.identifier for item in getattr(prop, "enum_items", ())}
    ]
    return found[0] if len(found) == 1 else None
