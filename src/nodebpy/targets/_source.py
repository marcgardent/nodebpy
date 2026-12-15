"""Where the script writes each node, link and interface socket of a tree.

As nodebpy adds a node, a link or an interface socket, it notes the place in
the script that asked for it: the first frame of the call stack outside
nodebpy, its line and the columns of the expression running there. A check
of the tree against a target (:mod:`._check`) reads those places back, so an
issue points at the line that wrote what the target refuses, not at the
``with`` that builds the material.

Nothing is written into the tree: the places live here, beside it, keyed by
the address of what they describe and checked against its name when read, so
an address Blender reuses for another node is not mistaken for the first.

A link is keyed by what it joins, its consumer's input and the output that
feeds it through reroutes, not by the link itself: arranging a tree replaces
links with reroutes and builds them anew, the place stays.
"""

from __future__ import annotations

import linecache
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from types import CodeType, FrameType
from typing import Any

import bpy

_PACKAGE = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Source:
    """A place in a script: ``file``, ``line`` and, when known, the columns
    of the expression that runs there, counted from 1, ``end_column`` the
    first one after it (0: unknown)."""

    file: str
    line: int
    column: int = 0
    end_line: int = 0
    end_column: int = 0

    def __str__(self) -> str:
        if self.column:
            return f"{self.file}:{self.line}:{self.column}"
        return f"{self.file}:{self.line}"


@dataclass(frozen=True)
class _Mark:
    """A frame's place, resolved to a :class:`Source` only when read."""

    code: CodeType
    offset: int
    line: int
    # The name of what is marked when it was marked: an address Blender gives
    # again to another node is not that node
    name: str

    def source(self) -> Source:
        return _source(self.code, self.offset, self.line)


_NODES: dict[int, _Mark] = {}
_LINKS: dict[tuple[int, str, Any, str], _Mark] = {}
_ITEMS: dict[int, _Mark] = {}


@cache
def _outside(filename: str) -> bool:
    """Whether a frame of ``filename`` is the script's, not nodebpy's."""
    if filename.startswith("<"):
        return False
    return _PACKAGE not in Path(filename).resolve().parents


def script_frame() -> FrameType | None:
    """The first frame of the call stack outside nodebpy: the script's."""
    frame = sys._getframe(1)
    while frame is not None and not _outside(frame.f_code.co_filename):
        frame = frame.f_back
    return frame


def _mark(name: str) -> _Mark | None:
    frame = script_frame()
    if frame is None:
        return None
    return _Mark(frame.f_code, frame.f_lasti, frame.f_lineno, name)


def _source(code: CodeType, offset: int, line: int) -> Source:
    """The place of the instruction at ``offset`` of ``code``: its line, and
    the columns of its expression when Python knows them."""
    file = code.co_filename
    positions = list(code.co_positions())
    index = offset // 2
    if not 0 <= index < len(positions):
        return Source(file, line)
    start, end_line, column, end_column = positions[index]
    if start is None or column is None:
        return Source(file, line)
    end_line = end_line or start
    return Source(
        file,
        start,
        _character(file, start, column) + 1,
        end_line,
        _character(file, end_line, end_column) + 1 if end_column is not None else 0,
    )


def _character(filename: str, line: int, byte: int) -> int:
    """The column, in characters, of UTF-8 ``byte`` of a line of a file."""
    text = linecache.getline(filename, line)
    if not text:
        return byte
    return len(text.encode()[:byte].decode(errors="ignore"))


# ---- Noting


def node(node: bpy.types.Node) -> None:
    """Note where the script adds ``node``."""
    found = _mark(node.name)
    if found is not None:
        _NODES[node.as_pointer()] = found


def link(link: bpy.types.NodeLink) -> None:
    """Note where the script links ``link``'s output to its input."""
    key = _link_key(link.to_socket, link.from_socket)
    to_node = link.to_node
    if key is None or to_node is None:
        return
    found = _mark(to_node.name)
    if found is not None:
        _LINKS[key] = found


def item(item: Any) -> None:
    """Note where the script adds an interface socket."""
    found = _mark(item.name)
    if found is not None:
        _ITEMS[item.as_pointer()] = found


def forget(tree: bpy.types.NodeTree) -> None:
    """Forget the nodes, links and interface of ``tree``, about to be built
    anew."""
    for n in tree.nodes:
        pointer = n.as_pointer()
        _NODES.pop(pointer, None)
        for key in [k for k in _LINKS if k[0] == pointer]:
            del _LINKS[key]
    if tree.interface is not None:
        for i in tree.interface.items_tree:
            _ITEMS.pop(i.as_pointer(), None)


def _origin(socket: Any) -> tuple[Any, str] | None:
    """What an output stands for, through reroutes: (its node's address,
    its identifier); a Group Input instance as the group's parameter."""
    seen = 0
    while socket is not None and socket.node is not None and seen < 64:
        n = socket.node
        if n.bl_idname == "NodeReroute":
            links = [ln for ln in n.inputs[0].links or () if ln.is_valid]
            if not links:
                return None
            socket, seen = links[0].from_socket, seen + 1
            continue
        if n.bl_idname == "NodeGroupInput":
            return "parameter", socket.identifier
        return n.as_pointer(), socket.identifier
    return None


def _link_key(to_socket: Any, from_socket: Any) -> tuple[int, str, Any, str] | None:
    if to_socket is None or to_socket.node is None:
        return None
    origin = _origin(from_socket)
    if origin is None:
        return None
    return (to_socket.node.as_pointer(), to_socket.identifier, *origin)


# ---- Reading


def of_node(n: bpy.types.Node) -> Source | None:
    """Where the script adds node ``n``, None when nodebpy did not."""
    found = _NODES.get(n.as_pointer())
    if found is None or found.name != n.name:
        return None
    return found.source()


def of_input(socket: bpy.types.NodeSocket) -> Source | None:
    """Where the script links what feeds input ``socket``, else where it adds
    its node (which sets an input's value), None when nodebpy did neither."""
    for ln in socket.links or ():
        if ln.is_muted or not ln.is_valid:
            continue
        key = _link_key(ln.to_socket, ln.from_socket)
        found = _LINKS.get(key) if key is not None else None
        node = socket.node
        if found is not None and node is not None and found.name == node.name:
            return found.source()
        break
    return of_node(socket.node) if socket.node is not None else None


def of_item(item: Any) -> Source | None:
    """Where the script adds an interface socket."""
    found = _ITEMS.get(item.as_pointer())
    if found is None or found.name != item.name:
        return None
    return found.source()
