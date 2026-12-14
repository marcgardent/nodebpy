"""Python 3.13 (Blender 5.3): a one-member Enum is the "not given" marker.

Type checkers (mypy, pyright, ty) know a one-member Enum has a single value,
so `value is UNSET` narrows the type on both branches.

    python3.13 unset_313.py
"""

from enum import Enum
from typing import Final, assert_type

from _fake_blender import RandomValueNode

type InputFloat = float | int  # in nodebpy: also a node or a socket


class _Unset(Enum):
    UNSET = "UNSET"

    def __repr__(self) -> str:  # IDEs show `max=UNSET`, not `<_Unset.UNSET: 'UNSET'>`
        return "UNSET"


UNSET: Final = _Unset.UNSET
type Unset = _Unset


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
