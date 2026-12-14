"""A stand-in for Blender's Random Value node, so the examples run without bpy.

A new node's sockets hold Blender's defaults, and those depend on the data type:
Max is 1.0 for FLOAT but 100 for INT.
"""

BLENDER_DEFAULTS: dict[str, dict[str, float]] = {
    "FLOAT": {"Min": 0.0, "Max": 1.0, "Seed": 0},
    "INT": {"Min": 0, "Max": 100, "Seed": 0},
}


class RandomValueNode:
    def __init__(self, data_type: str) -> None:
        self.data_type = data_type
        self.inputs: dict[str, float] = dict(BLENDER_DEFAULTS[data_type])
