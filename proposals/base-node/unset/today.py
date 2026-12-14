"""What nodebpy does today: the signature's default is always written.

    python today.py
"""

from _fake_blender import RandomValueNode


def random_value(min=0.0, max=1.0, seed=0, *, data_type="FLOAT"):
    node = RandomValueNode(data_type)
    # No way to tell "not given" from "given 1.0": write everything.
    node.inputs.update({"Min": min, "Max": max, "Seed": seed})
    return node


print("INT, nothing given:", random_value(data_type="INT").inputs)  # Max 1.0: wrong, Blender says 100
