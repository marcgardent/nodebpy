"""Engine variants: ``with mat.cycles():`` and ``with mat.eevee():`` write the
branch each render engine renders, beside what both share."""

from __future__ import annotations

import inspect
import warnings

import bpy
import pytest

from nodebpy import shader as s
from nodebpy import targets

HERE = __file__


def _outputs(tree: bpy.types.NodeTree) -> dict[str, bool]:
    """target -> is_active_output of each Material or World Output."""
    return {
        n.target: n.is_active_output
        for n in tree.nodes
        if n.bl_idname in ("ShaderNodeOutputMaterial", "ShaderNodeOutputWorld")
    }


def _caught(build) -> list[warnings.WarningMessage]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        build()
    return [
        w
        for w in caught
        if issubclass(w.category, (targets.EngineWarning, targets.TargetWarning))
    ]


def _glass():
    with s.material("Glass", clear=True) as mat:
        tint = s.NoiseTexture(scale=4.0).o.color
        with mat.cycles():
            s.PrincipledBSDF(base_color=tint, transmission_weight=1.0) >> (
                s.MaterialOutput()
            )
        with mat.eevee():
            s.PrincipledBSDF(base_color=tint, alpha=0.3) >> s.MaterialOutput()
    return mat


def test_each_variant_renders_for_its_engine():
    mat = _glass()
    tree = mat.material.node_tree
    # The EEVEE variant is the output for all: EEVEE renders it, glTF reads it
    assert _outputs(tree) == {"CYCLES": False, "ALL": True}
    for engine in ("CYCLES", "EEVEE"):
        surface = tree.get_output_node(engine).inputs["Surface"].links[0].from_node
        assert surface.parent.label == {"CYCLES": "Cycles", "EEVEE": "EEVEE"}[engine]


def test_shared_nodes_stay_outside_the_variants():
    tree = _glass().material.node_tree
    assert tree.nodes["Noise Texture"].parent is None


def test_the_output_for_all_is_active_whichever_is_written_first():
    # The editor shows the active output, and glTF reads it beside a glTF group
    with s.material("EeveeLast", clear=True) as mat:
        with mat.cycles():
            s.DiffuseBSDF() >> s.MaterialOutput()
        with mat.eevee():
            s.Emission() >> s.MaterialOutput()
    assert _outputs(mat.material.node_tree) == {"CYCLES": False, "ALL": True}


def test_an_eevee_only_output_in_the_eevee_variant_stays_so():
    with s.material("EeveeOnly", clear=True) as mat:
        s.DiffuseBSDF() >> s.MaterialOutput()
        with mat.eevee():
            s.Emission() >> s.MaterialOutput.eevee()
    tree = mat.material.node_tree
    assert tree.get_output_node("EEVEE").target == "EEVEE"
    # the output for all stays active: Cycles and glTF read it
    assert _outputs(tree) == {"ALL": True, "EEVEE": False}


def test_two_outputs_for_all_beside_the_eevee_variant_raise():
    with pytest.raises(ValueError, match="EEVEE would render only one"):
        with s.material("TwoForAll", clear=True) as mat:
            s.DiffuseBSDF() >> s.MaterialOutput()
            with mat.eevee():
                s.Emission() >> s.MaterialOutput()


def test_plain_engine_outputs_make_eevee_active():
    with s.material("Plain", clear=True) as mat:
        s.DiffuseBSDF() >> s.MaterialOutput.cycles()
        s.Emission() >> s.MaterialOutput.eevee()
    assert _outputs(mat.material.node_tree) == {"CYCLES": False, "EEVEE": True}


def test_an_output_for_all_beside_one_variant_renders_for_the_other():
    with s.material("CyclesOnly", clear=True) as mat:
        s.DiffuseBSDF() >> s.MaterialOutput()
        with mat.cycles():
            s.GlossyBSDF() >> s.MaterialOutput()
    tree = mat.material.node_tree
    assert _outputs(tree) == {"ALL": True, "CYCLES": False}
    assert tree.get_output_node("EEVEE").target == "ALL"


def test_a_world_has_variants():
    with s.world("Sky", clear=True) as sky:
        with sky.cycles():
            s.Background(strength=2.0) >> s.WorldOutput()
        with sky.eevee():
            s.Background(strength=1.0) >> s.WorldOutput()
    assert _outputs(sky.world.node_tree) == {"CYCLES": False, "ALL": True}


def test_an_empty_variant_leaves_no_frame():
    with s.material("Empty", clear=True) as mat:
        s.DiffuseBSDF() >> s.MaterialOutput()
        with mat.cycles():
            pass
    assert [n.bl_idname for n in mat.material.node_tree.nodes].count("NodeFrame") == 0


def test_a_frame_inside_a_variant_belongs_to_it():
    with s.material("Framed", clear=True) as mat:
        with mat.eevee():
            with s.Frame("Toon"):
                rgb = s.ShaderToRGB(shader=s.DiffuseBSDF()).o.color
            s.Emission(color=rgb) >> s.MaterialOutput()
        with mat.cycles():
            s.DiffuseBSDF() >> s.MaterialOutput()
    assert _outputs(mat.material.node_tree) == {"ALL": True, "CYCLES": False}


def test_an_output_of_the_other_engine_in_a_variant_raises():
    with pytest.raises(ValueError, match="renders for CYCLES inside the EEVEE"):
        with s.material("Wrong", clear=True) as mat:
            with mat.eevee():
                s.DiffuseBSDF() >> s.MaterialOutput.cycles()


def test_variants_do_not_nest():
    with pytest.raises(RuntimeError, match="inside the Cycles one"):
        with s.material("Nested", clear=True) as mat:
            with mat.cycles():
                with mat.eevee():
                    pass


def test_a_variant_outside_its_material_raises():
    with s.material("Closed", clear=True) as mat:
        s.DiffuseBSDF() >> s.MaterialOutput()
    with pytest.raises(RuntimeError, match="inside its `with` block"):
        with mat.cycles():
            pass


# ---- Warnings, at the line that writes what is wrong


def test_a_node_of_one_variant_feeding_the_other_warns_at_its_link():
    def build():
        with s.material("Crossed", clear=True) as mat:
            with mat.cycles():
                rough = s.NoiseTexture().o.factor
                s.PrincipledBSDF(roughness=rough) >> s.MaterialOutput()
            with mat.eevee():
                s.PrincipledBSDF(roughness=rough) >> s.MaterialOutput()  # crossed

    caught = [w for w in _caught(build) if w.category is targets.EngineWarning]
    assert len(caught) == 1
    assert "Noise Texture of the Cycles variant feeds" in str(caught[0].message)
    assert "of the EEVEE variant" in str(caught[0].message)
    lines, start = inspect.getsourcelines(build)
    crossed = start + next(i for i, t in enumerate(lines) if "# crossed" in t)
    assert (caught[0].filename, caught[0].lineno) == (HERE, crossed)


def test_shared_nodes_feeding_both_variants_do_not_warn():
    assert _caught(_glass) == []


def test_each_engine_checks_the_branch_it_renders():
    def build():
        with s.material("Engines", clear=True) as mat:
            with mat.cycles():
                bevel = s.Bevel()  # cycles only
                s.PrincipledBSDF(normal=bevel) >> s.MaterialOutput()
            with mat.eevee():
                rgb = s.ShaderToRGB(shader=s.DiffuseBSDF()).o.color  # eevee only
                s.Emission(color=rgb) >> s.MaterialOutput()

    assert _caught(build) == []


def test_a_node_an_engine_does_not_render_warns_at_its_line():
    def build():
        with s.material("Misplaced", clear=True) as mat:
            with mat.cycles():
                rgb = s.ShaderToRGB(shader=s.DiffuseBSDF()).o.color  # eevee only
                s.Emission(color=rgb) >> s.MaterialOutput()
            with mat.eevee():
                s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput()  # bevel

    caught = _caught(build)
    issues = sorted((w.message.issue.target, w.message.issue.name) for w in caught)
    assert issues == [("cycles", "ShaderToRGB"), ("eevee", "Bevel")]
    lines, start = inspect.getsourcelines(build)
    eevee_only = start + next(i for i, t in enumerate(lines) if "# eevee only" in t)
    bevel = start + next(i for i, t in enumerate(lines) if "# bevel" in t)
    assert sorted(w.lineno for w in caught) == [eevee_only, bevel]


# ---- The cycles and eevee targets


def test_eevee_refuses_the_cycles_only_outputs():
    with s.material("RayLength", clear=True):
        light = s.LightPath()
        s.PrincipledBSDF(roughness=light.o.ray_length) >> s.MaterialOutput()
    material = bpy.data.materials["RayLength"]
    assert [i.name for i in targets.check(material, "eevee")] == [
        "PrincipledBSDF.roughness ← LightPath.ray_length"
    ]
    assert targets.check(material, "cycles") == []


def test_an_engine_reads_its_own_output_else_the_one_for_all():
    def build():
        with s.material("Fallback", clear=True) as mat:
            s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput()
            with mat.cycles():
                s.DiffuseBSDF() >> s.MaterialOutput()
        return mat

    with pytest.warns(targets.TargetWarning, match="'Bevel' outside target 'eevee'"):
        mat = build()
    material = mat.material
    # EEVEE renders the output for all, which holds the Bevel; Cycles its own
    assert [i.name for i in targets.check(material, "eevee")] == ["Bevel"]
    assert targets.check(material, "cycles") == []
    # glTF reads the active output: EEVEE's, the one for all
    assert material.node_tree.get_output_node("EEVEE").is_active_output


def test_a_material_without_variants_is_not_checked_for_engines():
    def build():
        with s.material("NoVariants", clear=True):
            s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput()

    assert _caught(build) == []


# ---- glTF exports what EEVEE renders: the output for all


def test_gltf_exports_the_eevee_variant(tmp_path):
    with s.material("Exported", clear=True) as mat:
        with mat.cycles():
            s.PrincipledBSDF(base_color=(0.0, 0.0, 1.0, 1.0)) >> s.MaterialOutput()
        with mat.eevee():
            s.PrincipledBSDF(base_color=(1.0, 0.0, 0.0, 1.0)) >> s.MaterialOutput()
    from tests.test_targets_gltf import _export

    _, exported, _, _ = _export(mat.material, tmp_path, False)
    color = exported["pbrMetallicRoughness"]["baseColorFactor"]
    assert color[:3] == pytest.approx([1.0, 0.0, 0.0])


def test_gltf_exports_nothing_of_engine_only_outputs(tmp_path):
    with s.material("EngineOnly", clear=True) as mat:
        s.PrincipledBSDF(base_color=(0.0, 0.0, 1.0, 1.0)) >> s.MaterialOutput.cycles()
        s.PrincipledBSDF(base_color=(1.0, 0.0, 0.0, 1.0)) >> s.MaterialOutput.eevee()
    from tests.test_targets_gltf import _export

    _, exported, _, _ = _export(mat.material, tmp_path, False)
    assert "pbrMetallicRoughness" not in exported
    issues = targets.check(mat.material, "gltf")
    assert [(i.what, i.name) for i in issues] == [
        ("output", "no output for ALL (CYCLES, EEVEE only)")
    ]


def test_the_eevee_stubs_leave_out_what_eevee_does_not_render(tmp_path):
    out = targets.install_stubs("eevee", "5.3", site=tmp_path)
    shader = (out / "nodes" / "shader" / "__init__.pyi").read_text()
    assert "Bevel" not in shader
    assert "PrincipledBSDF" in shader
