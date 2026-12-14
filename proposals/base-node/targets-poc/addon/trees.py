"""An add-on's trees, written against Blender 5.3."""

from nodebpy import geometry as g


def outline(width: float = 0.1):
    with g.tree("Outline") as tree:
        names = g.GetGridNames()  # node added in Blender 5.3
        curves = g.ConstructCurves()  # node added in Blender 5.3
        g.SetGreasePencilColor(mode="Both")  # option added in Blender 5.3
        for i in range(3):  # ordinary Python around the calls is fine
            g.SetGreasePencilColor(opacity=width * i)
    return tree, names, curves
