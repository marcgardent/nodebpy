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

The shader nodes a variant block of a material gives (``with mat.cycles() as
n:``, :mod:`nodebpy.nodes.shader.variants`) are narrowed to that block's
variant, whatever the project's target: ``n.Bevel()`` is underlined in an
EEVEE block, not in a Cycles one.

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

from . import catalog, versions
from ._target import Target, load

type Version = tuple[int, int]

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


def install(target: str | None, blender: Version | None, site: Path) -> Path:
    """Write the stubs of nodebpy narrowed to Blender ``blender`` and to
    ``target`` as the stub-only package ``site/nodebpy-stubs`` (PEP 561),
    which type checkers read ahead of nodebpy; returns its folder."""
    source = _source()
    modules = {
        path.relative_to(source): ast.parse(path.read_text(), str(path))
        for path in sorted(source.rglob("*.py"))
    }
    if blender is not None:
        _narrow_version(modules, blender, source)
    lacking = _lacking("shader", blender, source) if blender is not None else set()
    _narrow_variants(modules, lacking)
    if target is not None:
        t = load(target)
        for kind in t.kinds:
            package = Path("nodes") / kind / "__init__.py"
            if package in modules:
                _narrow(t, modules, package, kind, source)
    out = remove(site)
    what = ", ".join(
        ([f"Blender {blender[0]}.{blender[1]}"] if blender else [])
        + ([f"target {target!r}"] if target else [])
    )
    header = f"# nodebpy narrowed to {what}: written by `nodebpy stubs`\n"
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


# ---- Narrowed to the oldest Blender a project supports

_TREES = {
    "geometry": "GeometryNodeTree",
    "shader": "ShaderNodeTree",
    "compositor": "CompositorNodeTree",
}


def _narrow_version(modules, blender: Version, source: Path) -> None:
    """Take out of the API generated from the newest Blender what
    ``blender``'s catalog lacks: the nodes, the inputs and settings, the
    values of a setting or menu. What nodebpy maps onto the older Blender
    (a menu value onto a setting, ``"Stroke"`` onto ``"STROKE"``) stays."""
    newest = versions()[-1]
    if blender >= newest:
        return
    old, new = catalog(blender)["trees"], catalog(newest)["trees"]
    for kind, tree_type in _TREES.items():
        package = Path("nodes") / kind / "__init__.py"
        if package not in modules:
            continue
        old_nodes, new_nodes = old.get(tree_type, {}), new.get(tree_type, {})
        exported = _exported(kind, source)
        dropped = _lacking(kind, blender, source)
        _drop_exports(modules[package], dropped)
        for name, (rel, class_name, idname) in exported.items():
            if name in dropped or idname not in old_nodes or rel.parts[1] != kind:
                continue
            cls = _class(modules[rel], class_name)
            if cls is not None and _narrow_class_version(
                cls, old_nodes[idname], new_nodes.get(idname, {})
            ):
                _import_unset(modules[rel])
    init = modules[Path("__init__.py")]
    for stmt in init.body:
        if (
            isinstance(stmt, ast.AnnAssign)
            and getattr(stmt.target, "id", "") == "BLENDER"
        ):
            major, minor = blender
            stmt.annotation = ast.parse(
                f"tuple[Literal[{major}], Literal[{minor}]]", mode="eval"
            ).body
            init.body.insert(
                0, ast.ImportFrom("typing", [ast.alias("Literal")], level=0)
            )
            break


def _lacking(kind: str, blender: Version, source: Path) -> set[str]:
    """The node classes of a kind of tree (and their zones) that Blender
    ``blender`` has not, though the newest has."""
    newest = versions()[-1]
    if blender >= newest:
        return set()
    tree_type = _TREES[kind]
    old_nodes = catalog(blender)["trees"].get(tree_type, {})
    new_nodes = catalog(newest)["trees"].get(tree_type, {})
    dropped = {
        name
        for name, (_, _, idname) in _exported(kind, source).items()
        if idname in new_nodes and idname not in old_nodes
    }
    return dropped | {
        f"{name[: -len('Input')]}Zone" for name in dropped if name.endswith("Input")
    }


def _parameters(node: dict) -> dict[str, set[str] | None]:
    """A catalog node's settings and inputs by the name of the parameter that
    sets them: the values they take (lower case), or ``None``."""
    found: dict[str, set[str] | None] = {}
    for setting, values in node.get("settings", {}).items():
        found[setting] = (
            {str(v).lower() for v in values} if isinstance(values, list) else None
        )
    for socket, data in node.get("inputs", {}).items():
        key = re.sub(r"\W+", "_", socket).strip("_").lower()
        menu = data.get("menu")
        found.setdefault(key, {m.lower() for m in menu} if menu else None)
    return found


def _narrow_class_version(cls: ast.ClassDef, old: dict, new: dict) -> bool:
    """Narrow a node class's constructor and setters to what the older
    Blender's node has; whether anything changed."""
    was, now = _parameters(old), _parameters(new)
    old_inputs = {
        re.sub(r"\W+", "_", s).strip("_").lower() for s in old.get("inputs", {})
    }
    changed = False
    for stmt in cls.body:
        if not isinstance(stmt, ast.FunctionDef):
            continue
        for args, defaults in (
            (stmt.args.args, stmt.args.defaults),
            (stmt.args.kwonlyargs, stmt.args.kw_defaults),
        ):
            for arg in list(args):
                name = stmt.name if arg.arg == "value" else arg.arg
                if name not in now:
                    continue
                if name not in was:
                    # an input or setting the older Blender has not
                    if arg.arg == "value":
                        continue
                    index = args.index(arg)
                    first = (
                        0 if args is stmt.args.kwonlyargs else len(args) - len(defaults)
                    )
                    if index < first:
                        continue
                    args.pop(index)
                    defaults.pop(index - first)
                    changed = True
                    continue
                if name not in old_inputs and _without(arg, "InputMenu"):
                    changed = True
                gone = (now[name] or set()) - (was[name] or set())
                if gone:
                    narrowed = _NarrowLiteral(drop=gone)
                    narrowed.visit(arg)
                    changed |= narrowed.changed
    return changed


def _without(arg: ast.arg, name: str) -> bool:
    """Take ``name`` out of a parameter's union: a menu input of the newest
    Blender that is a setting on the older one takes no socket."""
    parts = []

    def flatten(node: ast.expr) -> None:
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            flatten(node.left)
            flatten(node.right)
        else:
            parts.append(node)

    if arg.annotation is None:
        return False
    flatten(arg.annotation)
    kept = [p for p in parts if getattr(p, "id", None) != name]
    if len(kept) == len(parts) or not kept:
        return False
    union = kept[0]
    for part in kept[1:]:
        union = ast.BinOp(union, ast.BitOr(), part)
    if not any(getattr(p, "id", None) == "Unset" for p in kept):
        union = ast.BinOp(union, ast.BitOr(), ast.Name("Unset"))
    arg.annotation = union
    return True


# ---- The variants of a material, each narrowed to its target

_VARIANTS = Path("nodes") / "shader" / "variants.py"


def _narrow_variants(modules, lacking: set[str]) -> None:
    """Write each variant's class of shader nodes (``CyclesNodes``) with the
    nodes its target reads alone, imported from where they are defined: the
    project's target may take them out of ``nodebpy.shader``."""
    import inspect

    import nodebpy
    from nodebpy.builder._variants import TARGETS

    tree = modules.get(_VARIANTS)
    if tree is None:
        return
    base = _class(tree, "ShaderNodes")
    assert base is not None
    names = [
        t.id
        for stmt in base.body
        if isinstance(stmt, ast.Assign)
        for t in stmt.targets
        if isinstance(t, ast.Name) and t.id not in lacking
    ]
    body: list[ast.stmt] = [s for s in tree.body[:1] if isinstance(s, ast.Expr)]
    for name in names:
        obj = getattr(nodebpy.shader, name)
        module = inspect.getmodule(obj)
        assert module is not None
        body.append(
            ast.ImportFrom(module.__name__, [ast.alias(obj.__name__, name)], level=0)
        )

    def namespace(cls: str, doc: str, keep) -> ast.ClassDef:
        kept = [n for n in names if keep(n)]
        stmts: list[ast.stmt] = [ast.Expr(ast.Constant(doc))]
        stmts += [
            ast.Assign([ast.Name(n, ast.Store())], ast.Name(n, ast.Load()), lineno=0)
            for n in kept
        ]
        return ast.ClassDef(cls, [], [], stmts, [], type_params=[])

    body.append(namespace("ShaderNodes", "Every shader node.", lambda n: True))
    for variant in TARGETS:
        t = load(variant)
        dropped = {
            n
            for n in names
            if (idname := getattr(getattr(nodebpy.shader, n), "_bl_idname", None))
            and not _STRUCTURE.search(idname)
            and not t.takes(n)
        }
        dropped |= {f"{n[: -len('Input')]}Zone" for n in dropped if n.endswith("Input")}
        body.append(
            namespace(
                f"{variant.capitalize()}Nodes",
                f"The shader nodes the {variant} target reads.",
                lambda n, dropped=dropped: n not in dropped,
            )
        )
    tree.body = body


# ---- Narrowed to a target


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
    taken = [name for name in exported if t.takes(name)]
    allowed = {exported[n][2] for n in taken}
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
    for name in taken:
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

    def __init__(self, keep: set[str] | None = None, drop: set[str] | None = None):
        self.keep, self.drop, self.changed = keep, drop or set(), False

    def visit_Subscript(self, node: ast.Subscript):
        if getattr(node.value, "id", None) != "Literal":
            return self.generic_visit(node)
        values = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        kept: list[ast.expr] = [
            v
            for v in values
            if isinstance(v, ast.Constant)
            and (self.keep is None or str(v.value).lower() in self.keep)
            and str(v.value).lower() not in self.drop
        ]
        # dropping every value means the older Blender spells them otherwise
        # (``MERGE_BY_NAME`` for ``"By Name"``): nodebpy maps one onto the other
        if len(kept) == len(values) or (not kept and self.keep is None):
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
