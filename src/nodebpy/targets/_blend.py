"""``nodebpy targets check-blend``: open ``.blend`` files in the background and
report what their materials lose on their target, in the format of
``nodebpy targets check``.

Each file is opened without a window or an interface (as the ``bpy`` module
does, or ``blender --background``), and every material that uses nodes is
checked against the targets it is written for:

- ``--target gltf`` (repeat it for several), else the target of the project
  holding the file (``[tool.nodebpy] target``);
- the variants it holds a block of (``with mat.cycles():``, kept in the file
  as a labelled frame);
- the render engines it has a dedicated Material Output for: a Cycles output
  is checked against ``cycles``, an EEVEE output against ``eevee``.

The output for all engines is what glTF reads, so it is checked against the
project's target, ``gltf`` when the project declares one.

Issues are printed as ``file.blend: warning: ... [target]`` (``--format gcc``),
as one JSON object (``json``) or as GitHub Actions annotations (``github``).
The command exits with 0 when every material fits, 1 when there are issues,
2 when a file cannot be read or no target is known for a material.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import bpy

from ._check import Issue, check

FORMATS = ("gcc", "json", "github")
# The render engine a dedicated Material Output renders for -> its target
_ENGINES = {"CYCLES": "cycles", "EEVEE": "eevee"}


@dataclass(frozen=True)
class BlendIssue:
    """An issue of a material of a ``.blend`` file."""

    file: Path
    issue: Issue

    @property
    def message(self) -> str:
        issue = self.issue
        node = f", node {issue.node!r}" if issue.node else ""
        return (
            f"{issue.what} {issue.name!r} outside target {issue.target!r} "
            f"(material {issue.tree!r}{node})"
        )


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "blends", nargs="+", type=Path, help="The .blend files to check."
    )
    parser.add_argument(
        "--target",
        action="append",
        help=(
            "Check against this target (gltf, cycles, eevee; repeat it for "
            "several) rather than the one the project of each file declares."
        ),
    )
    parser.add_argument(
        "--format",
        choices=FORMATS,
        default="gcc",
        help="gcc (default): file: warning: ...; json; github.",
    )


def run(args: argparse.Namespace) -> None:
    from ._target import load

    found: list[BlendIssue] = []
    failed = False
    for target in args.target or ():
        try:
            load(target)
        except ValueError as error:  # an unknown target
            raise SystemExit(str(error)) from None
    for blend in args.blends:
        try:
            found += check_file(blend, args.target)
        except (OSError, RuntimeError, ValueError) as error:
            failed = True
            print(f"{blend}: error: {error}", file=sys.stderr)
    print(render(found, args.format), end="")
    if failed:
        raise SystemExit(2)
    if found:
        raise SystemExit(1)


def check_file(blend: Path, targets: list[str] | None = None) -> list[BlendIssue]:
    """The issues of the materials of ``blend``, against ``targets`` else the
    project's, plus the variants and engines each material is written for."""
    path = blend.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"No file {blend}")
    from ._bake import target

    project = None if targets else target(path.parent)[1]
    try:
        with _stdout_to_stderr():
            bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    except RuntimeError as error:
        raise RuntimeError(f"cannot open: {_first_line(error)}") from None
    found: list[BlendIssue] = []
    for material in bpy.data.materials:
        if material.library is not None or material.node_tree is None:
            continue
        names = _targets(material, list(targets or ()), project)
        if not names:
            raise ValueError(
                f"material {material.name!r}: no target to check it against; "
                "pass --target gltf or declare [tool.nodebpy] target in "
                "pyproject.toml"
            )
        found += [BlendIssue(blend, i) for i in check(material, *names)]
    return found


def _targets(
    material: bpy.types.Material, chosen: list[str], project: str | None
) -> list[str]:
    """The targets ``material`` is checked against, each once, in order."""
    from ..builder._variants import variants

    names = chosen or ([project] if project else [])
    outputs = material.node_tree.nodes if material.node_tree else ()
    engines = [
        _ENGINES[n.target]
        for n in outputs
        if n.bl_idname == "ShaderNodeOutputMaterial" and n.target in _ENGINES
    ]
    return list(dict.fromkeys([*names, *variants(material.node_tree), *engines]))


@contextmanager
def _stdout_to_stderr() -> Generator[None]:
    """Blender writes ``Read blend: ...`` to the process's stdout, from C:
    keep it out of the report a CI parses."""
    sys.stdout.flush()
    saved = os.dup(1)
    try:
        os.dup2(2, 1)
        yield
    finally:
        os.dup2(saved, 1)
        os.close(saved)


def _first_line(error: Exception) -> str:
    return (str(error).strip().splitlines() or ["unknown error"])[0]


def render(found: list[BlendIssue], format: str = "gcc") -> str:
    """The issues, written in ``format``: ``gcc``, ``json`` or ``github``."""
    found = sorted(
        found, key=lambda f: (str(f.file), f.issue.tree, f.issue.target, f.issue.name)
    )
    if format == "json":
        return json.dumps({"issues": [_json(f) for f in found]}, indent=2) + "\n"
    lines = []
    for f in found:
        if format == "github":
            text = f.message.replace("%", "%25").replace("\r", "%0D")
            text = text.replace("\n", "%0A")
            title = f"nodebpy target {f.issue.target}"
            lines.append(f"::warning file={f.file},title={title}::{text}")
        else:
            lines.append(f"{f.file}: warning: {f.message} [{f.issue.target}]")
    return "".join(line + "\n" for line in lines)


def _json(f: BlendIssue) -> dict:
    issue = f.issue
    return {
        "file": str(f.file),
        "severity": "warning",
        "target": issue.target,
        "what": issue.what,
        "name": issue.name,
        "node": issue.node,
        "material": issue.tree,
        "message": f.message,
    }
