"""``nodebpy targets check``: run scripts and report what their materials
lose, at the lines that write it, in a format an editor or a CI reads.

Each script runs as ``python script.py`` would run it, in this process: every
material it builds is checked against ``--target``, else against its
project's (``[tool.nodebpy] target``), and each issue is printed at the line
of the script that writes it:

- ``gcc``: ``file:line:column: warning: message [target]``, a ``note:`` line
  for the node that feeds a refused link. VS Code's ``$gcc`` problem matcher
  and most editors read it and underline the line;
- ``json``: one object for the run, ``{"issues": [...]}``;
- ``github``: GitHub Actions workflow commands, an annotation on each line of
  a pull request.

The command exits with 1 when there are issues, 2 when a script fails.
"""

from __future__ import annotations

import argparse
import json
import os
import runpy
import sys
import traceback
from pathlib import Path

from ._check import Found, collecting
from ._source import Source

FORMATS = ("gcc", "json", "github")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "scripts", nargs="+", type=Path, help="The scripts that build materials."
    )
    parser.add_argument(
        "--target",
        help=(
            "Check against this target (gltf) rather than the one the "
            "project of each script declares."
        ),
    )
    parser.add_argument(
        "--format",
        choices=FORMATS,
        default="gcc",
        help="gcc (default): file:line:column: warning: ...; json; github.",
    )


def run(args: argparse.Namespace) -> None:
    found: list[Found] = []
    failed = False
    for script in args.scripts:
        try:
            found += _run(script, args.target)
        except ValueError as error:  # an unknown target
            raise SystemExit(str(error)) from None
        except FileNotFoundError as error:
            failed = True
            print(error, file=sys.stderr)
        except Exception:  # noqa: BLE001 - the script's own error, reported
            failed = True
            traceback.print_exc()
    print(render(found, args.format), end="")
    if failed:
        raise SystemExit(2)
    if found:
        raise SystemExit(1)


def _run(script: Path, target: str | None) -> list[Found]:
    """The issues of the materials ``script`` builds."""
    path = script.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"No script {script}")
    argv, sys.argv = sys.argv, [str(path)]
    sys.path.insert(0, str(path.parent))
    try:
        with collecting(target) as found:
            runpy.run_path(str(path), run_name="__main__")
    finally:
        sys.argv = argv
        sys.path.remove(str(path.parent))
    return found


def render(found: list[Found], format: str = "gcc") -> str:
    """The issues, written in ``format``: ``gcc``, ``json`` or ``github``."""
    found = sorted(found, key=lambda f: (f.at.file, f.at.line, f.at.column))
    if format == "json":
        return json.dumps({"issues": [_json(f) for f in found]}, indent=2) + "\n"
    lines = []
    for f in found:
        message = _message(f)
        if format == "github":
            lines.append(_github(f.at, message, f.issue.target))
            continue
        lines.append(f"{_where(f.at)}: warning: {message} [{f.issue.target}]")
        for what, source in f.issue.notes:
            lines.append(f"{_where(source)}: note: {what}")
    return "".join(line + "\n" for line in lines)


def _message(f: Found) -> str:
    issue = f.issue
    node = f", node {issue.node!r}" if issue.node else ""
    return (
        f"{issue.what} {issue.name!r} outside target {issue.target!r} "
        f"(material {issue.tree!r}{node})"
    )


def _path(file: str) -> str:
    """A path from the current folder when the file is under it: what an
    editor's problem matcher resolves from the workspace."""
    try:
        return os.path.relpath(file) if Path(file).is_relative_to(Path.cwd()) else file
    except ValueError:  # another drive
        return file


def _where(at: Source) -> str:
    where = f"{_path(at.file)}:{at.line}"
    return f"{where}:{at.column}" if at.column else where


def _github(at: Source, message: str, target: str) -> str:
    fields = [f"file={_path(at.file)}", f"line={at.line}"]
    if at.column:
        fields.append(f"col={at.column}")
    if at.end_line:
        fields.append(f"endLine={at.end_line}")
    if at.end_column and at.end_line == at.line:
        fields.append(f"endColumn={at.end_column}")
    fields.append(f"title=nodebpy target {target}")
    text = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::warning {','.join(fields)}::{text}"


def _source_json(at: Source) -> dict:
    return {
        "file": at.file,
        "line": at.line,
        "column": at.column,
        "end_line": at.end_line,
        "end_column": at.end_column,
    }


def _json(f: Found) -> dict:
    issue = f.issue
    return {
        **_source_json(f.at),
        "severity": "warning",
        "target": issue.target,
        "what": issue.what,
        "name": issue.name,
        "node": issue.node,
        "material": issue.tree,
        "message": _message(f),
        "notes": [
            {"message": what, **_source_json(source)} for what, source in issue.notes
        ],
    }
