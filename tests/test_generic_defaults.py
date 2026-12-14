"""A constructor's type options leave each input at Blender's default for the
type built (#340).

Some inputs change type with the node's type option: Random Value's Max is a
Float (1.0) for ``data_type="FLOAT"`` and an Integer (100) for ``"INT"``. A
constructor given another type than the default must not write the default
type's literal into them. Every generated class is built here once for each
value of each of its ``Literal`` options, and its enabled inputs compared with
a fresh Blender node set to that value.
"""

import inspect
import sys
import typing

import bpy
import pytest

from nodebpy import TreeBuilder
from nodebpy import compositor as c
from nodebpy import geometry as g
from nodebpy import shader as s
from nodebpy.builder._utils import NodeUnavailableError
from nodebpy.builder.node import BaseNode

_TREES = {
    "GeometryNodeTree": g,
    "ShaderNodeTree": s,
    "CompositorNodeTree": c,
}


def _literal_options(cls: type) -> list[tuple[str, tuple]]:
    """``(parameter, values)`` for each keyword-only ``Literal`` option of the
    constructor of ``cls``."""
    try:
        params = inspect.signature(cls.__init__).parameters
    except (TypeError, ValueError):
        return []
    namespace = vars(sys.modules[cls.__module__])
    options = []
    for name, param in params.items():
        if param.kind is not inspect.Parameter.KEYWORD_ONLY:
            continue
        annotation = param.annotation
        if isinstance(annotation, str):
            try:
                annotation = eval(annotation, dict(namespace))
            except NameError:
                annotation = None  # names only a type checker imports
        # ``Literal[...] | Unset``: the option's values
        members = (
            typing.get_args(annotation)
            if typing.get_origin(annotation) is not typing.Literal
            else (annotation,)
        )
        literals = [m for m in members if typing.get_origin(m) is typing.Literal]
        others = {getattr(m, "__name__", None) for m in members if m not in literals}
        if len(literals) == 1 and others <= {"Unset"}:
            annotation = literals[0]
        if typing.get_origin(annotation) is typing.Literal:
            options.append((name, typing.get_args(annotation)))
    return options


def _cases():
    for tree_type, module in _TREES.items():
        seen = set()
        for name in sorted(dir(module)):
            cls = getattr(module, name)
            if not (inspect.isclass(cls) and issubclass(cls, BaseNode)):
                continue
            if cls in seen or not getattr(cls, "_bl_idname", None):
                continue
            seen.add(cls)
            for option, values in _literal_options(cls):
                yield pytest.param(
                    tree_type,
                    cls,
                    option,
                    values,
                    id=f"{module.__name__}.{name}.{option}",
                )


def _value(socket):
    value = socket.default_value
    if isinstance(value, str) or not hasattr(value, "__len__"):
        return value
    return tuple(value)


def _same(a, b) -> bool:
    if isinstance(a, tuple) and isinstance(b, tuple):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, float) or isinstance(b, float):
        return a == pytest.approx(b)
    return a == b


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize(("tree_type", "cls", "option", "values"), list(_cases()))
def test_type_options_keep_blender_defaults(tree_type, cls, option, values):
    wrong = []
    for value in values:
        tree = bpy.data.node_groups.new("Generic defaults", tree_type)
        try:
            with TreeBuilder(tree, arrange=None):
                built = cls(**{option: value}).node
        except NodeUnavailableError:
            continue  # an option this Blender lacks
        fresh = tree.nodes.new(built.bl_idname)
        if option not in fresh.bl_rna.properties:
            break  # a parameter that proxies a property under another name
        setattr(fresh, option, value)
        for socket, expected in zip(built.inputs, fresh.inputs):
            if not expected.enabled or socket.is_linked:
                continue
            if not hasattr(expected, "default_value"):
                continue
            if not _same(_value(socket), _value(expected)):
                wrong.append(
                    f"{option}={value!r}: {socket.name} is {_value(socket)!r}, "
                    f"Blender's default is {_value(expected)!r}"
                )
    assert not wrong, "\n".join(wrong)


def test_to_python_leaves_out_the_typed_default():
    """A socket at Blender's default for the node's type is left out, so a
    Random Value set to INT comes back as ``integer()``, not
    ``integer(max=100)``."""
    with TreeBuilder("Random Value export") as tree:
        values = g.RandomValue.integer() + g.RandomValue.integer(max=7)
        g.Points(radius=values) >> tree.outputs.geometry()
    code = tree.to_python()
    assert "g.RandomValue.integer()" in code
    assert "g.RandomValue.integer(max=7)" in code
    assert "max=100" not in code
