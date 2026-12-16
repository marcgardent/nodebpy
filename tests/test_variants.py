"""Variants: ``with mat.gltf():``, ``with mat.cycles():`` and ``with
mat.eevee():`` write the branch each reader of a material reads, beside what
they share; the project's target is the variant of what is outside them."""

from __future__ import annotations

import inspect
import warnings

import bpy
import pytest

from nodebpy import shader as s
from nodebpy import targets
from nodebpy.targets._check import collecting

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
        if issubclass(w.category, (targets.VariantWarning, targets.TargetWarning))
    ]


def _line(build, mark: str) -> int:
    lines, start = inspect.getsourcelines(build)
    return start + next(i for i, t in enumerate(lines) if mark in t)


def _glass():
    with s.material("Glass", clear=True) as mat:
        tint = s.Mix.color(0.5, (1.0, 0.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0))
        with mat.gltf() as n:
            n.PrincipledBSDF(base_color=tint, alpha=0.3) >> n.MaterialOutput()
        with mat.cycles() as n:
            n.PrincipledBSDF(base_color=tint, transmission_weight=1.0) >> (
                n.MaterialOutput()
            )
        with mat.eevee() as n:
            n.PrincipledBSDF(base_color=tint, roughness=0.1) >> n.MaterialOutput()
    return mat


def test_a_block_gives_the_shader_nodes_of_its_variant():
    from nodebpy.nodes.shader import variants

    with s.material("Given", clear=True) as mat:
        with mat.gltf() as gltf:
            pass
        with mat.cycles() as cycles:
            pass
    assert gltf is variants.GltfNodes
    assert cycles is variants.CyclesNodes
    # at run time every node: the stubs narrow them, the checks warn
    assert cycles.Bevel is s.Bevel and gltf.Bevel is s.Bevel


# ---- Each block writes the output its reader reads


def test_each_variant_writes_the_output_its_reader_reads():
    tree = _glass().material.node_tree
    # glTF reads the output for all, which is active; Cycles and EEVEE their own
    assert _outputs(tree) == {"ALL": True, "CYCLES": False, "EEVEE": False}
    for target, label in (("ALL", "glTF"), ("CYCLES", "Cycles"), ("EEVEE", "EEVEE")):
        output = tree.get_output_node(target)
        assert output.target == target
        assert output.inputs["Surface"].links[0].from_node.parent.label == label


def test_shared_nodes_stay_outside_the_variants():
    tree = _glass().material.node_tree
    assert tree.nodes["Mix"].parent is None


def test_a_reader_without_a_block_reads_the_output_for_all():
    with s.material("TwoVariants", clear=True) as mat:
        with mat.cycles():
            s.DiffuseBSDF() >> s.MaterialOutput()
        with mat.gltf():
            s.Emission() >> s.MaterialOutput()
    tree = mat.material.node_tree
    assert _outputs(tree) == {"CYCLES": False, "ALL": True}
    # EEVEE renders the glTF branch
    assert tree.get_output_node("EEVEE").target == "ALL"


def test_plain_engine_outputs_leave_the_output_for_all_active():
    with s.material("Plain", clear=True) as mat:
        s.DiffuseBSDF() >> s.MaterialOutput.cycles()
        s.Emission() >> s.MaterialOutput()
    assert _outputs(mat.material.node_tree) == {"CYCLES": False, "ALL": True}


def test_a_world_has_engine_variants():
    with s.world("Sky", clear=True) as sky:
        with sky.cycles():
            s.Background(strength=2.0) >> s.WorldOutput()
        with sky.eevee():
            s.Background(strength=1.0) >> s.WorldOutput()
    assert set(_outputs(sky.world.node_tree)) == {"CYCLES", "EEVEE"}
    assert not hasattr(sky, "gltf")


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
    assert _outputs(mat.material.node_tree) == {"EEVEE": True}


def test_an_output_of_another_variant_in_a_block_raises():
    with pytest.raises(ValueError, match="renders for CYCLES inside the EEVEE"):
        with s.material("Wrong", clear=True) as mat:
            with mat.eevee():
                s.DiffuseBSDF() >> s.MaterialOutput.cycles()


def test_a_second_output_for_all_beside_the_gltf_variant_raises():
    with pytest.raises(ValueError, match="glTF would read only one"):
        with s.material("TwoForAll", clear=True) as mat:
            s.DiffuseBSDF() >> s.MaterialOutput()
            with mat.gltf():
                s.Emission() >> s.MaterialOutput()
            with mat.cycles():
                s.DiffuseBSDF() >> s.MaterialOutput()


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


def test_a_node_of_one_variant_feeding_another_warns_at_its_link():
    def build():
        with s.material("Crossed", clear=True) as mat:
            with mat.cycles():
                rough = s.NoiseTexture().o.factor
                s.PrincipledBSDF(roughness=rough) >> s.MaterialOutput()
            with mat.eevee():
                s.PrincipledBSDF(roughness=rough) >> s.MaterialOutput()  # crossed

    caught = [w for w in _caught(build) if w.category is targets.VariantWarning]
    assert len(caught) == 1
    assert "Noise Texture of the Cycles variant feeds" in str(caught[0].message)
    assert "of the EEVEE variant" in str(caught[0].message)
    assert (caught[0].filename, caught[0].lineno) == (HERE, _line(build, "# crossed"))


def test_shared_nodes_feeding_every_variant_do_not_warn():
    assert _caught(_glass) == []


def test_each_variant_is_checked_against_its_target():
    def build():
        with s.material("Fits", clear=True) as mat:
            with mat.gltf():
                s.PrincipledBSDF(roughness=0.3) >> s.MaterialOutput()
            with mat.cycles():
                s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput()
            with mat.eevee():
                rgb = s.ShaderToRGB(shader=s.DiffuseBSDF()).o.color
                s.Emission(color=rgb) >> s.MaterialOutput()

    assert _caught(build) == []


def test_what_a_variant_refuses_warns_at_its_line():
    def build():
        with s.material("Misplaced", clear=True) as mat:
            with mat.gltf():
                s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput()  # gltf
            with mat.cycles():
                rgb = s.ShaderToRGB(shader=s.DiffuseBSDF()).o.color  # cycles
                s.Emission(color=rgb) >> s.MaterialOutput()
            with mat.eevee():
                s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput()  # eevee

    caught = _caught(build)
    found = sorted(
        (w.message.issue.target, w.message.issue.name, w.lineno) for w in caught
    )
    assert found == [
        ("cycles", "ShaderToRGB", _line(build, "# cycles")),
        ("eevee", "Bevel", _line(build, "# eevee")),
        ("gltf", "Bevel", _line(build, "# gltf")),
        ("gltf", "PrincipledBSDF.normal ← Bevel", _line(build, "# gltf")),
    ]


def test_the_project_target_checks_what_is_outside_the_blocks():
    # With "gltf" at the root, the branch read from the output for all is checked
    # against gltf, and the Cycles block against cycles only
    with collecting("gltf") as found:
        with s.material("Root", clear=True) as mat:
            s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput()  # root
            with mat.cycles():
                s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput()
    assert sorted((f.issue.target, f.issue.name) for f in found) == [
        ("gltf", "Bevel"),
        ("gltf", "PrincipledBSDF.normal ← Bevel"),
    ]


def test_a_material_without_variants_is_checked_as_before():
    def build():
        with s.material("NoVariants", clear=True):
            s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput()

    assert _caught(build) == []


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
    with s.material("Fallback", clear=True) as mat:
        s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput()
        s.DiffuseBSDF() >> s.MaterialOutput.cycles()
    material = mat.material
    # EEVEE renders the output for all, which holds the Bevel; Cycles its own
    assert [i.name for i in targets.check(material, "eevee")] == ["Bevel"]
    assert targets.check(material, "cycles") == []


def test_the_eevee_stubs_leave_out_what_eevee_does_not_render(tmp_path):
    out = targets.install_stubs("eevee", "5.3", site=tmp_path)
    shader = (out / "nodes" / "shader" / "__init__.pyi").read_text()
    assert "Bevel" not in shader
    assert "PrincipledBSDF" in shader


# ---- glTF exports the glTF variant: the output for all


def _exported_color(material, folder) -> list[float]:
    from tests.test_targets_gltf import _export

    _, exported, _, _ = _export(material, folder, False)
    return exported.get("pbrMetallicRoughness", {}).get("baseColorFactor")


def test_gltf_exports_the_gltf_variant(tmp_path):
    with s.material("Exported", clear=True) as mat:
        with mat.cycles():
            s.PrincipledBSDF(base_color=(0.0, 0.0, 1.0, 1.0)) >> s.MaterialOutput()
        with mat.gltf():
            s.PrincipledBSDF(base_color=(1.0, 0.0, 0.0, 1.0)) >> s.MaterialOutput()
        with mat.eevee():
            s.PrincipledBSDF(base_color=(0.0, 1.0, 0.0, 1.0)) >> s.MaterialOutput()
    assert _exported_color(mat.material, tmp_path)[:3] == pytest.approx([1.0, 0.0, 0.0])


def test_gltf_exports_nothing_without_an_output_for_all(tmp_path):
    with s.material("EngineOnly", clear=True) as mat:
        with mat.cycles():
            s.PrincipledBSDF(base_color=(0.0, 0.0, 1.0, 1.0)) >> s.MaterialOutput()
        with mat.eevee():
            s.PrincipledBSDF(base_color=(1.0, 0.0, 0.0, 1.0)) >> s.MaterialOutput()
    assert _exported_color(mat.material, tmp_path) is None
    issues = targets.check(mat.material, "gltf")
    assert [(i.what, i.name) for i in issues] == [
        ("output", "no output for ALL (CYCLES, EEVEE only)")
    ]
