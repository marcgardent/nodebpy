from __future__ import annotations

import enum
import sys
import typing
from types import EllipsisType
from typing import Final, Literal

from bpy.types import (
    Collection,
    Image,
    Material,
    NodeSocket,
    NodeSocketBool,
    NodeSocketBundle,
    NodeSocketClosure,
    NodeSocketCollection,
    NodeSocketColor,
    NodeSocketFloat,
    NodeSocketFont,
    NodeSocketGeometry,
    NodeSocketImage,
    NodeSocketInt,
    NodeSocketIntVector3D,
    NodeSocketMaterial,
    NodeSocketMatrix,
    NodeSocketMenu,
    NodeSocketObject,
    NodeSocketRotation,
    NodeSocketShader,
    NodeSocketSound,
    NodeSocketString,
    NodeSocketVector,
    Object,
    Sound,
    VectorFont,
)
from mathutils import Euler

if typing.TYPE_CHECKING:
    from .builder import (
        BaseNode,
        BooleanSocket,
        BooleanSocketGrid,
        BooleanSocketList,
        BundleSocket,
        BundleSocketList,
        ClosureSocket,
        ClosureSocketList,
        CollectionSocket,
        CollectionSocketList,
        ColorSocket,
        ColorSocketList,
        FloatSocket,
        FloatSocketGrid,
        FloatSocketList,
        FontSocket,
        FontSocketList,
        GeometrySocket,
        GeometrySocketList,
        ImageSocket,
        ImageSocketList,
        IntegerSocket,
        IntegerSocketGrid,
        IntegerSocketList,
        IntegerVectorSocket,
        MaterialSocket,
        MaterialSocketList,
        MatrixSocket,
        MatrixSocketList,
        MenuSocket,
        MenuSocketList,
        ObjectSocket,
        ObjectSocketList,
        RotationSocket,
        RotationSocketList,
        ShaderSocket,
        ShaderSocketList,
        SoundSocket,
        SoundSocketList,
        StringSocket,
        StringSocketList,
        VectorSocket,
        VectorSocketGrid,
        VectorSocketList,
    )
    from .builder import Socket as SocketLinker
    from .nodes.geometry.converter import CombineMatrix, CombineTransform


# ``UNSET`` is the default of a socket parameter that leaves the socket at
# Blender's own default: nothing was passed, so nothing is set or linked. It is
# one token for every such parameter, whatever the socket's type, and it means
# that alone, where ``None`` is also an ordinary value. Python 3.15 has the
# builtin for it (PEP 661); before 3.15, a one-member enum is the typed sentinel
# of PEP 484. Both read the same in signatures (``= UNSET``), in annotations
# (``| Unset``) and in checks (``value is UNSET``, which narrows the type), so
# moving to 3.15 changes these two definitions and nothing else.
if sys.version_info >= (3, 15):
    # ``sentinel`` is a builtin from Python 3.15.
    UNSET = sentinel("UNSET")  # noqa: F821
    type Unset = UNSET
else:

    class _Unset(enum.Enum):
        UNSET = "UNSET"

        def __repr__(self) -> str:
            return "UNSET"

        __str__ = __repr__

    UNSET: Final = _Unset.UNSET
    type Unset = _Unset


def _is_default_value(value: InputAny):
    return isinstance(value, (int, float, str, bool, tuple, list, Euler))


class Default(enum.Enum):
    """What an unconnected input reads instead of a stored value.

    Blender lets a group input (and a few built-in inputs, such as Set
    Position's *Position*) fall back to an implicit field or context value when
    nothing is linked to it: the socket shows no value in the UI and its stored
    ``default_value`` is ignored. The members mirror the ``default_input``
    identifiers of ``bpy.types.NodeTreeInterfaceSocket``.

    A generated asset class spells such a parameter as, for example,
    ``position: InputVector = Default.POSITION``, so the fallback shows in the
    signature and the docs. Passing a member to a node constructor leaves the
    socket untouched — it does not add a link — exactly like ``None``. The
    same members are accepted by the ``default_input=`` argument of the
    ``tree.inputs.*`` socket factories.
    """

    INDEX = "INDEX"
    ID_OR_INDEX = "ID_OR_INDEX"
    NORMAL = "NORMAL"
    POSITION = "POSITION"
    INSTANCE_TRANSFORM = "INSTANCE_TRANSFORM"
    HANDLE_LEFT = "HANDLE_LEFT"
    HANDLE_RIGHT = "HANDLE_RIGHT"
    SCENE_FRAME = "SCENE_FRAME"
    UNIFORM_IMAGE_COORDINATES = "UNIFORM_IMAGE_COORDINATES"
    SELF_OBJECT = "SELF_OBJECT"

    @property
    def description(self) -> str:
        """A phrase for docstrings: what the input reads when unconnected."""
        return _DEFAULT_DESCRIPTIONS[self]

    def __repr__(self) -> str:
        return f"Default.{self.name}"

    __str__ = __repr__


_DEFAULT_DESCRIPTIONS: dict[Default, str] = {
    Default.INDEX: "The index from the context.",
    Default.ID_OR_INDEX: 'The "id" attribute if available, otherwise the index.',
    Default.NORMAL: "The geometry's normal direction.",
    Default.POSITION: "The position from the context.",
    Default.INSTANCE_TRANSFORM: "Transformation of each instance from the geometry context.",
    Default.HANDLE_LEFT: "The left Bezier control point handle from the context.",
    Default.HANDLE_RIGHT: "The right Bezier control point handle from the context.",
    Default.SCENE_FRAME: "The current frame in the scene.",
    Default.UNIFORM_IMAGE_COORDINATES: "The uniform image coordinates of the compositing scene.",
    Default.SELF_OBJECT: "The object the modifier is on.",
}


# Type aliases for node inputs using typing.Union for runtime compatibility
InputLinkable = typing.Union[
    "BaseNode",
    "SocketLinker",
    NodeSocket,
    None,
    Unset,
    EllipsisType,
    Default,
]

InputFloat = typing.Union[
    float,
    int,
    NodeSocketFloat,
    NodeSocketInt,
    NodeSocketVector,
    InputLinkable,
    "FloatSocket",
]
InputInteger = typing.Union[int, NodeSocketInt, InputLinkable, "IntegerSocket"]
InputIntegerVector = typing.Union[
    tuple[int, int],
    tuple[int, int, int],
    list[int],
    NodeSocketIntVector3D,
    InputLinkable,
    "IntegerVectorSocket",
]

InputBoolean = typing.Union[bool, NodeSocketBool, InputLinkable, "BooleanSocket"]
InputVector = typing.Union[
    tuple[float, float],
    tuple[float, float, float],
    tuple[float, float, float, float],
    float,
    int,
    bool,
    Euler,
    NodeSocketFloat,
    NodeSocketVector,
    NodeSocketInt,
    InputLinkable,
    "VectorSocket",
]
InputRotation = typing.Union[
    tuple[float, float, float], float, int, Euler, InputLinkable, "RotationSocket"
]
InputColor = typing.Union[
    tuple[float, float, float, float],
    NodeSocketColor,
    NodeSocketVector,
    float,
    int,
    InputLinkable,
    "ColorSocket",
]
InputString = typing.Union[
    None, Unset, str, NodeSocketString, EllipsisType, "StringSocket"
]
InputGeometry = typing.Union[NodeSocketGeometry, InputLinkable, "GeometrySocket"]
InputObject = typing.Union[NodeSocketObject, Object, InputLinkable, "ObjectSocket"]
InputMaterial = typing.Union[
    NodeSocketMaterial, Material, InputLinkable, "MaterialSocket"
]
InputImage = typing.Union[NodeSocketImage, Image, InputLinkable, "ImageSocket"]
InputCollection = typing.Union[
    Collection, NodeSocketCollection, InputLinkable, "CollectionSocket"
]
InputMatrix = typing.Union[
    NodeSocketMatrix,
    NodeSocketRotation,
    InputLinkable,
    "MatrixSocket",
    "CombineTransform",
    "CombineMatrix",
]
InputMenu = typing.Union[str, NodeSocketMenu, InputLinkable, "MenuSocket"]
InputBundle = typing.Union[NodeSocketBundle, InputLinkable, "BundleSocket"]
InputClosure = typing.Union[NodeSocketClosure, InputLinkable, "ClosureSocket"]
InputShader = typing.Union[
    NodeSocketShader,
    NodeSocketColor,
    NodeSocketVector,
    NodeSocketFloat,
    InputLinkable,
    "ShaderSocket",
]
InputFont = typing.Union[NodeSocketFont, InputLinkable, VectorFont, "FontSocket"]
InputSound = typing.Union[NodeSocketSound, InputLinkable, "SoundSocket", Sound]

InputFloatGrid = typing.Union[NodeSocketFloat, "FloatSocketGrid", None, Unset]
InputVectorGrid = typing.Union[NodeSocketVector, "VectorSocketGrid", None, Unset]
InputIntegerGrid = typing.Union[NodeSocketInt, "IntegerSocketGrid", None, Unset]
InputBooleanGrid = typing.Union[NodeSocketBool, "BooleanSocketGrid", None, Unset]

InputGrid = InputFloatGrid | InputVectorGrid | InputIntegerGrid | InputBooleanGrid

InputFloatList = typing.Union[NodeSocketFloat, "FloatSocketList", None, Unset]
InputVectorList = typing.Union[NodeSocketVector, "VectorSocketList", None, Unset]
InputColorList = typing.Union[NodeSocketColor, "ColorSocketList", None, Unset]
InputIntegerList = typing.Union[NodeSocketInt, "IntegerSocketList", None, Unset]
InputBooleanList = typing.Union[NodeSocketBool, "BooleanSocketList", None, Unset]
InputRotationList = typing.Union[NodeSocketRotation, "RotationSocketList", None, Unset]
InputMatrixList = typing.Union[NodeSocketMatrix, "MatrixSocketList", None, Unset]
InputStringList = typing.Union[NodeSocketString, "StringSocketList", None, Unset]
InputMenuList = typing.Union[NodeSocketMenu, "MenuSocketList", None, Unset]
InputObjectList = typing.Union[NodeSocketObject, "ObjectSocketList", None, Unset]
InputGeometryList = typing.Union[NodeSocketGeometry, "GeometrySocketList", None, Unset]
InputCollectionList = typing.Union[
    NodeSocketCollection, "CollectionSocketList", None, Unset
]
InputImageList = typing.Union[NodeSocketImage, "ImageSocketList", None, Unset]
InputMaterialList = typing.Union[NodeSocketMaterial, "MaterialSocketList", None, Unset]
InputBundleList = typing.Union[NodeSocketBundle, "BundleSocketList", None, Unset]
InputClosureList = typing.Union[NodeSocketClosure, "ClosureSocketList", None, Unset]
InputShaderList = typing.Union[NodeSocketShader, "ShaderSocketList", None, Unset]
InputFontList = typing.Union[NodeSocketFont, "FontSocketList", None, Unset]
InputSoundList = typing.Union[NodeSocketSound, "SoundSocketList", None, Unset]

InputList = (
    InputFloatList
    | InputVectorList
    | InputColorList
    | InputIntegerList
    | InputBooleanList
    | InputRotationList
    | InputMatrixList
    | InputStringList
    | InputMenuList
    | InputObjectList
    | InputGeometryList
    | InputCollectionList
    | InputImageList
    | InputMaterialList
    | InputBundleList
    | InputClosureList
    | InputShaderList
    | InputFontList
    | InputSoundList
)

InputAny = (
    InputFloat
    | InputInteger
    | InputString
    | InputColor
    | InputIntegerVector
    | InputGeometry
    | InputObject
    | InputMaterial
    | InputImage
    | InputCollection
    | InputMatrix
    | InputVector
    | InputBoolean
    | InputMenu
    | InputRotation
    | InputFont
    | InputBundle
    | InputClosure
    | InputShader
    | InputSound
)

_AccumulateFieldDataTypes = Literal["FLOAT", "INT", "FLOAT_VECTOR", "TRANSFORM"]

_AttributeDomains = typing.Literal[
    "POINT", "EDGE", "FACE", "CORNER", "CURVE", "INSTANCE", "LAYER"
]

# Runtime tuple used for isinstance-style membership checks; _BakeDataTypes is the
# matching Literal for static type annotations.
_BakedDataTypeValues = (
    "FLOAT",
    "INT",
    "BOOLEAN",
    "VECTOR",
    "RGBA",
    "ROTATION",
    "MATRIX",
    "STRING",
    "GEOMETRY",
    "BUNDLE",
)
_BakeDataTypes = Literal[
    "FLOAT",
    "INT",
    "BOOLEAN",
    "VECTOR",
    "RGBA",
    "ROTATION",
    "MATRIX",
    "STRING",
    "GEOMETRY",
    "BUNDLE",
]

_GridDataTypes = Literal["FLOAT", "INT", "BOOLEAN", "VECTOR"]

_EvaluateAtIndexDataTypes = Literal[
    "FLOAT", "INT", "BOOLEAN", "FLOAT_VECTOR", "FLOAT_COLOR", "QUATERNION", "FLOAT4X4"
]

_AttributeDataTypes = Literal[
    "FLOAT", "INT", "BOOLEAN", "VECTOR", "RGBA", "ROTATION", "MATRIX"
]

_SocketShapeStructureType = Literal[
    "AUTO", "DYNAMIC", "FIELD", "GRID", "SINGLE", "LIST"
]


SOCKET_TYPES = Literal[
    # "VALUE",
    "FLOAT",
    "INT",
    "BOOLEAN",
    "VECTOR",
    "RGBA",
    "ROTATION",
    "MATRIX",
    "STRING",
    "MENU",
    "OBJECT",
    "GEOMETRY",
    "COLLECTION",
    "IMAGE",
    "MATERIAL",
    "BUNDLE",
    "CLOSURE",
    "SHADER",
    "FONT",
    "SOUND",
    # "INT_VECTOR",
    # "CUSTOM",
]

SOCKET_COMPATIBILITY: dict[str, tuple[str, ...]] = {
    "VALUE": (
        "VALUE",
        "VECTOR",
        "INT",
        "BOOLEAN",
        "RGBA",
        "ROTATION",
    ),
    "INT": (
        "INT",
        "VALUE",
        "BOOLEAN",
        "VECTOR",
        "RGBA",
    ),
    "INT_VECTOR": (
        "INT_VECTOR",
        "VECTOR",
        "VALUE",
        "INT",
        "BOOLEAN",
        "RGBA",
    ),
    "BOOLEAN": (
        "BOOLEAN",
        "INT",
        "VALUE",
        "VECTOR",
        "RGBA",
    ),
    "VECTOR": (
        "VECTOR",
        "INT_VECTOR",
        "RGBA",
        "ROTATION",
        "VALUE",
        "INT",
        "BOOLEAN",
    ),
    "RGBA": ("RGBA", "VECTOR", "VALUE", "INT", "BOOLEAN"),
    "ROTATION": (
        "ROTATION",
        "MATRIX",
        "VECTOR",
    ),
    "MATRIX": (
        "MATRIX",
        "ROTATION",
    ),
    "STRING": ("STRING",),
    "MENU": ("MENU",),
    "OBJECT": ("OBJECT",),
    "GEOMETRY": ("GEOMETRY",),
    "COLLECTION": ("COLLECTION",),
    "IMAGE": ("IMAGE",),
    "MATERIAL": ("MATERIAL",),
    "BUNDLE": ("BUNDLE",),
    "CLOSURE": ("CLOSURE",),
    "SHADER": ("SHADER", "RGBA"),
    "FONT": ("FONT",),
    "SOUND": ("SOUND",),
}

# Type pairs (output, input) where the first available input socket should be
# preferred over a later socket with a closer type match. Covers the common
# float ↔ color ↔ vector implicit conversions in compositor / shader nodes.
# Intentionally excludes low-semantic-overlap pairs like VALUE→BOOLEAN or
# VECTOR→ROTATION, which should still fall through to best-match logic.
PREFER_FIRST_SOCKET: frozenset[tuple[str, str]] = frozenset(
    {
        ("VALUE", "RGBA"),
        ("RGBA", "VALUE"),
        ("VECTOR", "RGBA"),
        ("RGBA", "VECTOR"),
        ("VALUE", "SHADER"),
        ("VECTOR", "SHADER"),
        ("RGBA", "SHADER"),
    }
)


FloatInterfaceSubtypes = typing.Literal[
    "NONE",
    "PIXEL",
    "PERCENTAGE",
    "FACTOR",
    "MASS",
    "ANGLE",
    "TIME",
    "TIME_ABSOLUTE",
    "DISTANCE",
    "WAVELENGTH",
    "COLOR_TEMPERATURE",
    "FREQUENCY",
]
VectorInterfaceSubtypes = typing.Literal[
    "NONE",
    "PIXEL",
    "PERCENTAGE",
    "FACTOR",
    "TRANSLATION",
    "DIRECTION",
    "VELOCITY",
    "ACCELERATION",
    "EULER",
    "XYZ",
]

IntegerInterfaceSubtypes = typing.Literal["NONE", "PIXEL", "PERCENTAGE", "FACTOR"]

StringInterfaceSubtypes = typing.Literal["NONE", "FILE_PATH"]
