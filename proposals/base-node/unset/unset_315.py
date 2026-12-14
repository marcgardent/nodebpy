"""Python 3.15 (PEP 661): the built-in `sentinel` is the "not given" marker.

Only the two definitions differ from unset_313.py; every signature is the same.

The sentinel goes straight into a type, as None does, and `is` narrows it.
Not run here: no Blender ships Python 3.15 yet.

    python3.15 unset_315.py
"""

from typing import assert_type

from _fake_blender import RandomValueNode

type InputFloat = float | int  # in nodebpy: also a node or a socket

UNSET = sentinel("UNSET")  # the name must match the variable, for type checkers and pickle
type Unset = UNSET  # the same name as in unset_313.py: signatures do not change


def random_value(
    min: InputFloat | Unset = UNSET,
    max: InputFloat | Unset = UNSET,
    seed: int | Unset = UNSET,
    *,
    data_type: str = "FLOAT",
) -> RandomValueNode:
    """Random Value. Blender's defaults: Min 0, Max 1 (FLOAT) or 100 (INT), Seed 0."""
    node = RandomValueNode(data_type)
    for name, value in (("Min", min), ("Max", max), ("Seed", seed)):
        if value is UNSET:
            continue  # leave the socket at Blender's own default for this data_type
        assert_type(value, InputFloat | int)
        node.inputs[name] = value
    return node


if __name__ == "__main__":
    print("INT, nothing given:", random_value(data_type="INT").inputs)  # Max 100
    print("INT, max=1 given:  ", random_value(max=1, data_type="INT").inputs)  # Max 1
    print("FLOAT, seed=7:     ", random_value(seed=7).inputs)
    print("repr:", repr(UNSET), "| truthy:", bool(UNSET))
