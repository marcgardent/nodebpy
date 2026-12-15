"""Stubs of nodebpy narrowed to a target, for the editor and the type checker.

``nodebpy stubs``, in a project whose ``pyproject.toml`` declares
``[tool.nodebpy] target = "gltf"``, writes nodebpy's API as ``.pyi`` files,
less what the target does not read, as the stub-only package
``nodebpy-stubs`` in the project's environment. Type checkers (ty, Pyright,
Pylance) read it ahead of nodebpy with no configuration (PEP 561), and the
editor underlines, as the line is typed:

- a node the target has not: ``s.NoiseTexture()`` (the shader module has no
  such member);
- a setting value it refuses: ``s.ImageTexture(extension="CLIP")``, and a
  class method that sets one (``s.Mapping.normal()``);
- a link to an input it reads only as a value: ``PrincipledBSDF(ior=socket)``;
- a value given to an input it reads only at its default:
  ``PrincipledBSDF(subsurface_weight=0.5)``.

What the rules say of a link's shape (a texture times a constant, an alpha
clip) is not a type: :func:`nodebpy.targets.check` reads it on the built tree.
The stubs are written from nodebpy's source; which classes are nodes, and
which node each is, comes from nodebpy itself, so this runs where bpy imports.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import shutil
from pathlib import Path

from ._target import Target, load

# What an input takes when the target reads it only as a value
_VALUES = {
    "InputFloat": "float | int | Unset",
    "InputInteger": "int | Unset",
    "InputBoolean": "bool | Unset",
    "InputVector": (
        "tuple[float, float] | tuple[float, float, float] "
        "| tuple[float, float, float, float] | Unset"
    ),
    "InputColor": "tuple[float, float, float, float] | Unset",
}
# The nodes a tree has whatever its destination: groups are read through
_STRUCTURE = re.compile(
    r"(NodeGroup|NodeReroute|NodeFrame|NodeGroupInput|NodeGroupOutput)$"
)
# A feed that is one value, the input's default; one that is a value of a kind
_LITERAL = re.compile(r"-?\d+(\.\d*)?|true|false|\([-\d., ]*\)")
_VALUE = re.compile(r"constant|≠ .*|\(.*\)")


def _source() -> Path:
    spec = importlib.util.find_spec("nodebpy")
    assert spec is not None and spec.submodule_search_locations
    return Path(next(iter(spec.submodule_search_locations)))


def install(target: str, site: Path) -> Path:
    """Write the stubs of nodebpy narrowed to ``target`` as the stub-only
    package ``site/nodebpy-stubs`` (PEP 561), which type checkers read
    ahead of nodebpy; returns its folder."""
    t = load(target)
    source = _source()
    modules = {
        path.relative_to(source): ast.parse(path.read_text(), str(path))
        for path in sorted(source.rglob("*.py"))
    }
    for kind in t.kinds:
        package = Path("nodes") / kind / "__init__.py"
        if package in modules:
            _narrow(t, modules, package, kind, source)
    out = remove(site)
    header = f"# nodebpy narrowed to target {target!r}: written by `nodebpy stubs`\n"
    for rel, tree in modules.items():
        stub = out / rel.with_suffix(".pyi")
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text(header + ast.unparse(_Bodies().visit(tree)) + "\n")
    return out


def remove(site: Path) -> Path:
    """Remove the stubs from ``site``; returns the folder they were in."""
    out = site / "nodebpy-stubs"
    if out.is_dir():
        shutil.rmtree(out)
    return out


def installed(site: Path) -> str | None:
    """The target of the stubs in ``site``, if there are."""
    init = site / "nodebpy-stubs" / "__init__.pyi"
    if not init.is_file():
        return None
    found = re.match(r"# nodebpy narrowed to target '([^']+)'", init.read_text())
    return found.group(1) if found else None


def _exported(kind: str, source: Path) -> dict[str, tuple[Path, str, str]]:
    """name -> (module, class name, bl_idname) of the node classes nodebpy's
    module of a kind of tree exports (``nodebpy.shader``)."""
    import inspect

    import nodebpy

    module = getattr(nodebpy, kind)
    found = {}
    for name in getattr(module, "__all__", dir(module)):
        obj = getattr(module, name, None)
        idname = getattr(obj, "_bl_idname", None)
        if inspect.isclass(obj) and isinstance(idname, str):
            defined = Path(inspect.getfile(obj)).relative_to(source)
            found[name] = (defined, obj.__name__, idname)
    return found


def _class(tree: ast.Module, name: str) -> ast.ClassDef | None:
    return next(
        (n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name),
        None,
    )


def _narrow(t: Target, modules, package: Path, kind: str, source: Path) -> None:
    exported = _exported(kind, source)
    allowed = {exported[n][2] for n in t.nodes if n in exported}
    dropped = {
        name
        for name, (_, _, idname) in exported.items()
        if idname not in allowed and not _STRUCTURE.search(idname)
    }
    # A zone is its input and output nodes: it goes with them
    dropped |= {
        f"{name[: -len('Input')]}Zone" for name in dropped if name.endswith("Input")
    }
    _drop_exports(modules[package], dropped)
    for name in t.nodes:
        if name not in exported:
            continue
        rel, class_name, _ = exported[name]
        cls = _class(modules[rel], class_name)
        if cls is not None and _narrow_class(t, name, cls):
            _import_unset(modules[rel])


def _drop_exports(tree: ast.Module, dropped: set[str]) -> None:
    body = []
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom):
            stmt.names = [a for a in stmt.names if (a.asname or a.name) not in dropped]
            if not stmt.names:
                continue
        elif (
            isinstance(stmt, ast.Assign)
            and any(getattr(t, "id", None) == "__all__" for t in stmt.targets)
            and isinstance(stmt.value, (ast.Tuple, ast.List))
        ):
            stmt.value.elts = [
                e
                for e in stmt.value.elts
                if not (isinstance(e, ast.Constant) and e.value in dropped)
            ]
        body.append(stmt)
    tree.body = body


def _rules_of(t: Target, node: str):
    """{key: feeds} of the rules on one input or setting of ``node``, and the
    keys some rule reads together with others."""
    one, together = {}, set()
    for key, feeds in t.rules.items():
        name, dot, inp = key.partition(".")
        if name != node or not dot:
            continue
        if "+" in inp:
            together |= {i.strip() for i in inp.split("+") if "." not in i}
        else:
            one[inp] = feeds
    return one, together


def _narrow_class(t: Target, node: str, cls: ast.ClassDef) -> bool:
    """Narrow the constructor, class methods and property setters of a node
    class to what the target takes; whether anything changed."""
    one, together = _rules_of(t, node)
    if not one:
        return False
    changed = False
    body = []
    for stmt in cls.body:
        if isinstance(stmt, ast.FunctionDef):
            refused = _refused_variant(stmt, one)
            if refused:
                changed = True
                continue
            for arg in (*stmt.args.args, *stmt.args.kwonlyargs):
                feeds = one.get(arg.arg) if arg.arg != "self" else None
                if feeds is None and arg.arg not in together:
                    feeds = one.get("*") if _input_annotation(arg) else None
                if stmt.name in one and arg.arg == "value":
                    feeds = one[stmt.name]  # a property setter
                elif arg.arg in together:
                    continue
                if feeds is not None and _narrow_arg(arg, feeds):
                    changed = True
        body.append(stmt)
    cls.body = body
    return changed


def _refused_variant(fn: ast.FunctionDef, one) -> bool:
    """Whether a class method sets a setting value the rules refuse:
    ``Mapping.normal()`` makes a Normal mapping."""
    if not any(getattr(d, "id", None) == "classmethod" for d in fn.decorator_list):
        return False
    for setting, feeds in one.items():
        words = [f for f in feeds if f.isupper() or f[:1].isupper()]
        if not words or "any" in feeds:
            continue
        literal = _literal_values(fn, setting)
        if literal and not any(
            v.lower() in (w.lower() for w in words) for v in literal
        ):
            return True
    return False


def _literal_values(fn: ast.FunctionDef, setting: str) -> list[str]:
    """The values a class method passes to ``setting`` in its body."""
    return [
        node.value.value
        for node in ast.walk(fn)
        if isinstance(node, ast.keyword)
        and node.arg == setting
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    ]


def _input_annotation(arg: ast.arg) -> str | None:
    a = arg.annotation
    return a.id if isinstance(a, ast.Name) and a.id in _VALUES else None


def _narrow_arg(arg: ast.arg, feeds) -> bool:
    """Narrow one parameter to the feeds a rule takes: a setting to the
    values it lists, an input read only as a value to its value types, one
    read only at its default to ``Unset``."""
    kind = _input_annotation(arg)
    if kind is not None:
        if all(_LITERAL.fullmatch(f) for f in feeds):
            arg.annotation = ast.Name("Unset")
            return True
        if all(_LITERAL.fullmatch(f) or _VALUE.fullmatch(f) for f in feeds):
            arg.annotation = ast.parse(_VALUES[kind], mode="eval").body
            return True
        return False
    if "any" in feeds:
        return False
    narrowed = _NarrowLiteral({f.lower() for f in feeds})
    narrowed.visit(arg)
    return narrowed.changed


class _NarrowLiteral(ast.NodeTransformer):
    """Keep, of each ``Literal[...]``, the values a rule takes."""

    def __init__(self, keep: set[str]):
        self.keep, self.changed = keep, False

    def visit_Subscript(self, node: ast.Subscript):
        if getattr(node.value, "id", None) != "Literal":
            return self.generic_visit(node)
        values = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        kept: list[ast.expr] = [
            v
            for v in values
            if isinstance(v, ast.Constant) and str(v.value).lower() in self.keep
        ]
        if len(kept) == len(values):
            return node
        self.changed = True
        if not kept:
            return ast.Name("Unset")
        node.slice = kept[0] if len(kept) == 1 else ast.Tuple(kept)
        return node


def _import_unset(tree: ast.Module) -> None:
    stmt = ast.ImportFrom(module="nodebpy.types", names=[ast.alias("Unset")], level=0)
    at = next(
        (
            i
            for i, s in enumerate(tree.body)
            if not (isinstance(s, ast.ImportFrom) and s.module == "__future__")
            and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
        ),
        0,
    )
    tree.body.insert(at, stmt)


class _Bodies(ast.NodeTransformer):
    """A function's body is its docstring and ``...``: a stub."""

    def visit_FunctionDef(self, node):
        doc = ast.get_docstring(node, clean=False)
        node.body = [ast.Expr(ast.Constant(doc))] if doc is not None else []
        node.body.append(ast.Expr(ast.Constant(...)))
        return node

    visit_AsyncFunctionDef = visit_FunctionDef
