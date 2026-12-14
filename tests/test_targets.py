"""The catalogs of ``nodebpy.targets``: one per Blender version, written by
``python -m gen.catalog`` in that Blender.

Each CI job runs in one Blender, so the job of each version checks that
version's catalog against what its Blender reports.
"""

import inspect
import sys
import typing
from pathlib import Path

import bpy
import pytest

from nodebpy import compositor as c
from nodebpy import geometry as g
from nodebpy import shader as s
from nodebpy import targets
from nodebpy.builder.node import BaseNode
from nodebpy.nodes._blender import GENERATED_FOR

RUNNING = tuple(bpy.app.version[:2])
_TREES = {"GeometryNodeTree": g, "ShaderNodeTree": s, "CompositorNodeTree": c}


def test_versions_and_lookup():
    assert {(5, 2), (5, 3)} <= set(targets.versions())
    assert targets.catalog("5.2") == targets.catalog((5, 2))
    with pytest.raises(LookupError, match="5.2, 5.3"):
        targets.catalog("4.5")


def test_catalog_of_the_running_blender_is_up_to_date():
    if RUNNING not in targets.versions():
        pytest.skip(f"no catalog for Blender {RUNNING[0]}.{RUNNING[1]}")
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from gen.catalog import build_catalog

    assert build_catalog()["trees"] == targets.catalog(RUNNING)["trees"], (
        f"run `python -m gen.catalog` in Blender {RUNNING[0]}.{RUNNING[1]}"
    )


def _literal_options(cls):
    try:
        params = inspect.signature(cls.__init__).parameters
    except (TypeError, ValueError):
        return
    namespace = vars(sys.modules[cls.__module__])
    for name, param in params.items():
        if param.kind is not inspect.Parameter.KEYWORD_ONLY:
            continue
        annotation = param.annotation
        if isinstance(annotation, str):
            try:
                annotation = eval(annotation, dict(namespace))
            except NameError:
                continue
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
            yield name, typing.get_args(annotation)


@pytest.mark.generated_blender
def test_generated_classes_are_in_their_blender_catalog():
    """Every node class, and every value of its enum options, is in the
    catalog of the Blender the classes are generated from."""
    stored = targets.catalog(GENERATED_FOR)["trees"]
    missing = []
    for tree_type, module in _TREES.items():
        nodes = stored[tree_type]
        for name in dir(module):
            cls = getattr(module, name)
            if not (inspect.isclass(cls) and issubclass(cls, BaseNode)):
                continue
            bl_idname = getattr(cls, "_bl_idname", None)
            if not bl_idname:
                continue
            if bl_idname not in nodes:
                missing.append(f"{tree_type}: {bl_idname} ({name})")
                continue
            settings = nodes[bl_idname]["settings"]
            for option, values in _literal_options(cls):
                if option not in settings or not isinstance(settings[option], list):
                    continue
                extra = set(values) - set(settings[option])
                if extra:
                    missing.append(f"{bl_idname}.{option}: {sorted(extra)}")
    assert not missing, "\n".join(missing)


def test_divergences_between_5_2_and_5_3():
    found = targets.divergences("5.2", "5.3")
    # the compositor's Switch starts as Float in 5.2 and as Color in 5.3
    assert any(
        d.tree == "CompositorNodeTree"
        and d.node == "GeometryNodeSwitch"
        and d.setting == "input_type"
        and d.values == ("FLOAT", "RGBA")
        for d in found
    )


def test_targets_command_warns_and_fails_on_divergences(capsys):
    from nodebpy.assets._library import main

    with pytest.raises(SystemExit) as exit:
        main(["targets", "divergences", "5.2", "5.3"])
    assert exit.value.code == 1
    assert (
        "warning: default value divergence: CompositorNodeTree GeometryNodeSwitch: input_type"
        in capsys.readouterr().out
    )
