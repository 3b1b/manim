from __future__ import annotations

import hashlib
from collections import OrderedDict

import numpy as np

from phanimlib.constants import BLUE
from phanimlib.mobject.types.surface import Surface

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Callable, Self, Tuple

    from phanimlib.typing import ManimColor


__all__ = ["ImplicitSurface"]


# Corner order of a marching cubes cell, matching the bit order of a case index:
# bit i is set when the value at corner i is below the level.
CORNER_OFFSETS = np.array([
    [0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
    [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1],
], dtype=np.int16)

# Which two corners each of the twelve cell edges joins.
EDGE_VERTICES = np.array([
    [0, 1], [1, 2], [2, 3], [3, 0],
    [4, 5], [5, 6], [6, 7], [7, 4],
    [0, 4], [1, 5], [2, 6], [3, 7],
], dtype=np.int16)

# The edges a case crosses, worked out from which corners are below the level rather
# than kept as a table of its own.
EDGE_MASKS = np.zeros(256, dtype=np.int32)
for _case in range(256):
    for _edge, (_a, _b) in enumerate(EDGE_VERTICES.tolist()):
        if ((_case >> _a) & 1) != ((_case >> _b) & 1):
            EDGE_MASKS[_case] |= 1 << _edge

# The classic marching cubes triangle table, one row per corner bit case. Each row
# lists the edges each triangle takes its three corners from, in groups of three,
# until the surface of that case is complete. This is the freely published table
# from the original algorithm.
TRI_ROWS = [
    [],
    [0, 8, 3],
    [0, 1, 9],
    [1, 8, 3, 9, 8, 1],
    [1, 2, 10],
    [0, 8, 3, 1, 2, 10],
    [9, 2, 10, 0, 2, 9],
    [2, 8, 3, 2, 10, 8, 10, 9, 8],
    [3, 11, 2],
    [0, 11, 2, 8, 11, 0],
    [1, 9, 0, 2, 3, 11],
    [1, 11, 2, 1, 9, 11, 9, 8, 11],
    [3, 10, 1, 11, 10, 3],
    [0, 10, 1, 0, 8, 10, 8, 11, 10],
    [3, 9, 0, 3, 11, 9, 11, 10, 9],
    [9, 8, 10, 10, 8, 11],
    [4, 7, 8],
    [4, 3, 0, 7, 3, 4],
    [0, 1, 9, 8, 4, 7],
    [4, 1, 9, 4, 7, 1, 7, 3, 1],
    [1, 2, 10, 8, 4, 7],
    [3, 4, 7, 3, 0, 4, 1, 2, 10],
    [9, 2, 10, 9, 0, 2, 8, 4, 7],
    [2, 10, 9, 2, 9, 7, 2, 7, 3, 7, 9, 4],
    [8, 4, 7, 3, 11, 2],
    [11, 4, 7, 11, 2, 4, 2, 0, 4],
    [9, 0, 1, 8, 4, 7, 2, 3, 11],
    [4, 7, 11, 9, 4, 11, 9, 11, 2, 9, 2, 1],
    [3, 10, 1, 3, 11, 10, 7, 8, 4],
    [1, 11, 10, 1, 4, 11, 1, 0, 4, 7, 11, 4],
    [4, 7, 8, 9, 0, 11, 9, 11, 10, 11, 0, 3],
    [4, 7, 11, 4, 11, 9, 9, 11, 10],
    [9, 5, 4],
    [9, 5, 4, 0, 8, 3],
    [0, 5, 4, 1, 5, 0],
    [8, 5, 4, 8, 3, 5, 3, 1, 5],
    [1, 2, 10, 9, 5, 4],
    [3, 0, 8, 1, 2, 10, 4, 9, 5],
    [5, 2, 10, 5, 4, 2, 4, 0, 2],
    [2, 10, 5, 3, 2, 5, 3, 5, 4, 3, 4, 8],
    [9, 5, 4, 2, 3, 11],
    [0, 11, 2, 0, 8, 11, 4, 9, 5],
    [0, 5, 4, 0, 1, 5, 2, 3, 11],
    [2, 1, 5, 2, 5, 8, 2, 8, 11, 4, 8, 5],
    [10, 3, 11, 10, 1, 3, 9, 5, 4],
    [4, 9, 5, 0, 8, 1, 8, 10, 1, 8, 11, 10],
    [5, 4, 0, 5, 0, 11, 5, 11, 10, 11, 0, 3],
    [5, 4, 8, 5, 8, 10, 10, 8, 11],
    [9, 7, 8, 5, 7, 9],
    [9, 3, 0, 9, 5, 3, 5, 7, 3],
    [0, 7, 8, 0, 1, 7, 1, 5, 7],
    [1, 5, 3, 3, 5, 7],
    [9, 7, 8, 9, 5, 7, 10, 1, 2],
    [10, 1, 2, 9, 5, 0, 5, 3, 0, 5, 7, 3],
    [8, 0, 2, 8, 2, 5, 8, 5, 7, 10, 5, 2],
    [2, 10, 5, 2, 5, 3, 3, 5, 7],
    [7, 9, 5, 7, 8, 9, 3, 11, 2],
    [9, 5, 7, 9, 7, 2, 9, 2, 0, 2, 7, 11],
    [2, 3, 11, 0, 1, 8, 1, 7, 8, 1, 5, 7],
    [11, 2, 1, 11, 1, 7, 7, 1, 5],
    [9, 5, 8, 8, 5, 7, 10, 1, 3, 10, 3, 11],
    [5, 7, 0, 5, 0, 9, 7, 11, 0, 1, 0, 10, 11, 10, 0],
    [11, 10, 0, 11, 0, 3, 10, 5, 0, 8, 0, 7, 5, 7, 0],
    [11, 10, 5, 7, 11, 5],
    [10, 6, 5],
    [0, 8, 3, 5, 10, 6],
    [9, 0, 1, 5, 10, 6],
    [1, 8, 3, 1, 9, 8, 5, 10, 6],
    [1, 6, 5, 2, 6, 1],
    [1, 6, 5, 1, 2, 6, 3, 0, 8],
    [9, 6, 5, 9, 0, 6, 0, 2, 6],
    [5, 9, 8, 5, 8, 2, 5, 2, 6, 3, 2, 8],
    [2, 3, 11, 10, 6, 5],
    [11, 0, 8, 11, 2, 0, 10, 6, 5],
    [0, 1, 9, 2, 3, 11, 5, 10, 6],
    [5, 10, 6, 1, 9, 2, 9, 11, 2, 9, 8, 11],
    [6, 3, 11, 6, 5, 3, 5, 1, 3],
    [0, 8, 11, 0, 11, 5, 0, 5, 1, 5, 11, 6],
    [3, 11, 6, 0, 3, 6, 0, 6, 5, 0, 5, 9],
    [6, 5, 9, 6, 9, 11, 11, 9, 8],
    [5, 10, 6, 4, 7, 8],
    [4, 3, 0, 4, 7, 3, 6, 5, 10],
    [1, 9, 0, 5, 10, 6, 8, 4, 7],
    [10, 6, 5, 1, 9, 7, 1, 7, 3, 7, 9, 4],
    [6, 1, 2, 6, 5, 1, 4, 7, 8],
    [1, 2, 5, 5, 2, 6, 3, 0, 4, 3, 4, 7],
    [8, 4, 7, 9, 0, 5, 0, 6, 5, 0, 2, 6],
    [7, 3, 9, 7, 9, 4, 3, 2, 9, 5, 9, 6, 2, 6, 9],
    [3, 11, 2, 7, 8, 4, 10, 6, 5],
    [5, 10, 6, 4, 7, 2, 4, 2, 0, 2, 7, 11],
    [0, 1, 9, 4, 7, 8, 2, 3, 11, 5, 10, 6],
    [9, 2, 1, 9, 11, 2, 9, 4, 11, 7, 11, 4, 5, 10, 6],
    [8, 4, 7, 3, 11, 5, 3, 5, 1, 5, 11, 6],
    [5, 1, 11, 5, 11, 6, 1, 0, 11, 7, 11, 4, 0, 4, 11],
    [0, 5, 9, 0, 6, 5, 0, 3, 6, 11, 6, 3, 8, 4, 7],
    [6, 5, 9, 6, 9, 11, 4, 7, 9, 7, 11, 9],
    [10, 4, 9, 6, 4, 10],
    [4, 10, 6, 4, 9, 10, 0, 8, 3],
    [10, 0, 1, 10, 6, 0, 6, 4, 0],
    [8, 3, 1, 8, 1, 6, 8, 6, 4, 6, 1, 10],
    [1, 4, 9, 1, 2, 4, 2, 6, 4],
    [3, 0, 8, 1, 2, 9, 2, 4, 9, 2, 6, 4],
    [0, 2, 4, 4, 2, 6],
    [8, 3, 2, 8, 2, 4, 4, 2, 6],
    [10, 4, 9, 10, 6, 4, 11, 2, 3],
    [0, 8, 2, 2, 8, 11, 4, 9, 10, 4, 10, 6],
    [3, 11, 2, 0, 1, 6, 0, 6, 4, 6, 1, 10],
    [6, 4, 1, 6, 1, 10, 4, 8, 1, 2, 1, 11, 8, 11, 1],
    [9, 6, 4, 9, 3, 6, 9, 1, 3, 11, 6, 3],
    [8, 11, 1, 8, 1, 0, 11, 6, 1, 9, 1, 4, 6, 4, 1],
    [3, 11, 6, 3, 6, 0, 0, 6, 4],
    [6, 4, 8, 11, 6, 8],
    [7, 10, 6, 7, 8, 10, 8, 9, 10],
    [0, 7, 3, 0, 10, 7, 0, 9, 10, 6, 7, 10],
    [10, 6, 7, 1, 10, 7, 1, 7, 8, 1, 8, 0],
    [10, 6, 7, 10, 7, 1, 1, 7, 3],
    [1, 2, 6, 1, 6, 8, 1, 8, 9, 8, 6, 7],
    [2, 6, 9, 2, 9, 1, 6, 7, 9, 0, 9, 3, 7, 3, 9],
    [7, 8, 0, 7, 0, 6, 6, 0, 2],
    [7, 3, 2, 6, 7, 2],
    [2, 3, 11, 10, 6, 8, 10, 8, 9, 8, 6, 7],
    [2, 0, 7, 2, 7, 11, 0, 9, 7, 6, 7, 10, 9, 10, 7],
    [1, 8, 0, 1, 7, 8, 1, 10, 7, 6, 7, 10, 2, 3, 11],
    [11, 2, 1, 11, 1, 7, 10, 6, 1, 6, 7, 1],
    [8, 9, 6, 8, 6, 7, 9, 1, 6, 11, 6, 3, 1, 3, 6],
    [0, 9, 1, 11, 6, 7],
    [7, 8, 0, 7, 0, 6, 3, 11, 0, 11, 6, 0],
    [7, 11, 6],
    [7, 6, 11],
    [3, 0, 8, 11, 7, 6],
    [0, 1, 9, 11, 7, 6],
    [8, 1, 9, 8, 3, 1, 11, 7, 6],
    [10, 1, 2, 6, 11, 7],
    [1, 2, 10, 3, 0, 8, 6, 11, 7],
    [2, 9, 0, 2, 10, 9, 6, 11, 7],
    [6, 11, 7, 2, 10, 3, 10, 8, 3, 10, 9, 8],
    [7, 2, 3, 6, 2, 7],
    [7, 0, 8, 7, 6, 0, 6, 2, 0],
    [2, 7, 6, 2, 3, 7, 0, 1, 9],
    [1, 6, 2, 1, 8, 6, 1, 9, 8, 8, 7, 6],
    [10, 7, 6, 10, 1, 7, 1, 3, 7],
    [10, 7, 6, 1, 7, 10, 1, 8, 7, 1, 0, 8],
    [0, 3, 7, 0, 7, 10, 0, 10, 9, 6, 10, 7],
    [7, 6, 10, 7, 10, 8, 8, 10, 9],
    [6, 8, 4, 11, 8, 6],
    [3, 6, 11, 3, 0, 6, 0, 4, 6],
    [8, 6, 11, 8, 4, 6, 9, 0, 1],
    [9, 4, 6, 9, 6, 3, 9, 3, 1, 11, 3, 6],
    [6, 8, 4, 6, 11, 8, 2, 10, 1],
    [1, 2, 10, 3, 0, 11, 0, 6, 11, 0, 4, 6],
    [4, 11, 8, 4, 6, 11, 0, 2, 9, 2, 10, 9],
    [10, 9, 3, 10, 3, 2, 9, 4, 3, 11, 3, 6, 4, 6, 3],
    [8, 2, 3, 8, 4, 2, 4, 6, 2],
    [0, 4, 2, 4, 6, 2],
    [1, 9, 0, 2, 3, 4, 2, 4, 6, 4, 3, 8],
    [1, 9, 4, 1, 4, 2, 2, 4, 6],
    [8, 1, 3, 8, 6, 1, 8, 4, 6, 6, 10, 1],
    [10, 1, 0, 10, 0, 6, 6, 0, 4],
    [4, 6, 3, 4, 3, 8, 6, 10, 3, 0, 3, 9, 10, 9, 3],
    [10, 9, 4, 6, 10, 4],
    [4, 9, 5, 7, 6, 11],
    [0, 8, 3, 4, 9, 5, 11, 7, 6],
    [5, 0, 1, 5, 4, 0, 7, 6, 11],
    [11, 7, 6, 8, 3, 4, 3, 5, 4, 3, 1, 5],
    [9, 5, 4, 10, 1, 2, 7, 6, 11],
    [6, 11, 7, 1, 2, 10, 0, 8, 3, 4, 9, 5],
    [7, 6, 11, 5, 4, 10, 4, 2, 10, 4, 0, 2],
    [3, 4, 8, 3, 5, 4, 3, 2, 5, 10, 5, 2, 11, 7, 6],
    [7, 2, 3, 7, 6, 2, 5, 4, 9],
    [9, 5, 4, 0, 8, 6, 0, 6, 2, 6, 8, 7],
    [3, 6, 2, 3, 7, 6, 1, 5, 0, 5, 4, 0],
    [6, 2, 8, 6, 8, 7, 2, 1, 8, 4, 8, 5, 1, 5, 8],
    [9, 5, 4, 10, 1, 6, 1, 7, 6, 1, 3, 7],
    [1, 6, 10, 1, 7, 6, 1, 0, 7, 8, 7, 0, 9, 5, 4],
    [4, 0, 10, 4, 10, 5, 0, 3, 10, 6, 10, 7, 3, 7, 10],
    [7, 6, 10, 7, 10, 8, 5, 4, 10, 4, 8, 10],
    [6, 9, 5, 6, 11, 9, 11, 8, 9],
    [3, 6, 11, 0, 6, 3, 0, 5, 6, 0, 9, 5],
    [0, 11, 8, 0, 5, 11, 0, 1, 5, 5, 6, 11],
    [6, 11, 3, 6, 3, 5, 5, 3, 1],
    [1, 2, 10, 9, 5, 11, 9, 11, 8, 11, 5, 6],
    [0, 11, 3, 0, 6, 11, 0, 9, 6, 5, 6, 9, 1, 2, 10],
    [11, 8, 5, 11, 5, 6, 8, 0, 5, 10, 5, 2, 0, 2, 5],
    [6, 11, 3, 6, 3, 5, 2, 10, 3, 10, 5, 3],
    [5, 8, 9, 5, 2, 8, 5, 6, 2, 3, 8, 2],
    [9, 5, 6, 9, 6, 0, 0, 6, 2],
    [1, 5, 8, 1, 8, 0, 5, 6, 8, 3, 8, 2, 6, 2, 8],
    [1, 5, 6, 2, 1, 6],
    [1, 3, 6, 1, 6, 10, 3, 8, 6, 5, 6, 9, 8, 9, 6],
    [10, 1, 0, 10, 0, 6, 9, 5, 0, 5, 6, 0],
    [0, 3, 8, 5, 6, 10],
    [10, 5, 6],
    [11, 5, 10, 7, 5, 11],
    [11, 5, 10, 11, 7, 5, 8, 3, 0],
    [5, 11, 7, 5, 10, 11, 1, 9, 0],
    [10, 7, 5, 10, 11, 7, 9, 8, 1, 8, 3, 1],
    [11, 1, 2, 11, 7, 1, 7, 5, 1],
    [0, 8, 3, 1, 2, 7, 1, 7, 5, 7, 2, 11],
    [9, 7, 5, 9, 2, 7, 9, 0, 2, 2, 11, 7],
    [7, 5, 2, 7, 2, 11, 5, 9, 2, 3, 2, 8, 9, 8, 2],
    [2, 5, 10, 2, 3, 5, 3, 7, 5],
    [8, 2, 0, 8, 5, 2, 8, 7, 5, 10, 2, 5],
    [9, 0, 1, 5, 10, 3, 5, 3, 7, 3, 10, 2],
    [9, 8, 2, 9, 2, 1, 8, 7, 2, 10, 2, 5, 7, 5, 2],
    [1, 3, 5, 3, 7, 5],
    [0, 8, 7, 0, 7, 1, 1, 7, 5],
    [9, 0, 3, 9, 3, 5, 5, 3, 7],
    [9, 8, 7, 5, 9, 7],
    [5, 8, 4, 5, 10, 8, 10, 11, 8],
    [5, 0, 4, 5, 11, 0, 5, 10, 11, 11, 3, 0],
    [0, 1, 9, 8, 4, 10, 8, 10, 11, 10, 4, 5],
    [10, 11, 4, 10, 4, 5, 11, 3, 4, 9, 4, 1, 3, 1, 4],
    [2, 5, 1, 2, 8, 5, 2, 11, 8, 4, 5, 8],
    [0, 4, 11, 0, 11, 3, 4, 5, 11, 2, 11, 1, 5, 1, 11],
    [0, 2, 5, 0, 5, 9, 2, 11, 5, 4, 5, 8, 11, 8, 5],
    [9, 4, 5, 2, 11, 3],
    [2, 5, 10, 3, 5, 2, 3, 4, 5, 3, 8, 4],
    [5, 10, 2, 5, 2, 4, 4, 2, 0],
    [3, 10, 2, 3, 5, 10, 3, 8, 5, 4, 5, 8, 0, 1, 9],
    [5, 10, 2, 5, 2, 4, 1, 9, 2, 9, 4, 2],
    [8, 4, 5, 8, 5, 3, 3, 5, 1],
    [0, 4, 5, 1, 0, 5],
    [8, 4, 5, 8, 5, 3, 9, 0, 5, 0, 3, 5],
    [9, 4, 5],
    [4, 11, 7, 4, 9, 11, 9, 10, 11],
    [0, 8, 3, 4, 9, 7, 9, 11, 7, 9, 10, 11],
    [1, 10, 11, 1, 11, 4, 1, 4, 0, 7, 4, 11],
    [3, 1, 4, 3, 4, 8, 1, 10, 4, 7, 4, 11, 10, 11, 4],
    [4, 11, 7, 9, 11, 4, 9, 2, 11, 9, 1, 2],
    [9, 7, 4, 9, 11, 7, 9, 1, 11, 2, 11, 1, 0, 8, 3],
    [11, 7, 4, 11, 4, 2, 2, 4, 0],
    [11, 7, 4, 11, 4, 2, 8, 3, 4, 3, 2, 4],
    [2, 9, 10, 2, 7, 9, 2, 3, 7, 7, 4, 9],
    [9, 10, 7, 9, 7, 4, 10, 2, 7, 8, 7, 0, 2, 0, 7],
    [3, 7, 10, 3, 10, 2, 7, 4, 10, 1, 10, 0, 4, 0, 10],
    [1, 10, 2, 8, 7, 4],
    [4, 9, 1, 4, 1, 7, 7, 1, 3],
    [4, 9, 1, 4, 1, 7, 0, 8, 1, 8, 7, 1],
    [4, 0, 3, 7, 4, 3],
    [4, 8, 7],
    [9, 10, 8, 10, 11, 8],
    [3, 0, 9, 3, 9, 11, 11, 9, 10],
    [0, 1, 10, 0, 10, 8, 8, 10, 11],
    [3, 1, 10, 11, 3, 10],
    [1, 2, 11, 1, 11, 9, 9, 11, 8],
    [3, 0, 9, 3, 9, 11, 1, 2, 9, 2, 11, 9],
    [0, 2, 11, 8, 0, 11],
    [3, 2, 11],
    [2, 3, 8, 2, 8, 10, 10, 8, 9],
    [9, 10, 2, 0, 9, 2],
    [2, 3, 8, 2, 8, 10, 0, 1, 8, 1, 10, 8],
    [1, 10, 2],
    [1, 3, 8, 9, 1, 8],
    [0, 9, 1],
    [0, 3, 8],
    [],
]

if len(TRI_ROWS) != 256:
    raise RuntimeError(f"Expected 256 marching cubes cases, got {len(TRI_ROWS)}")

TRI_TABLE = np.full((256, 16), -1, dtype=np.int8)
for _case, _row in enumerate(TRI_ROWS):
    TRI_TABLE[_case, :len(_row)] = _row


def _marching_cubes(field: np.ndarray, xs: np.ndarray, ys: np.ndarray, zs: np.ndarray) -> np.ndarray:
    """
    Triangles of the surface where field is zero, as a flat array of points, three
    to each triangle. Vertices sit on the grid edges the surface crosses, placed by
    linear interpolation along the edge. Everything is worked out for all cells at
    once with NumPy, which is why this stays in pure Python and NumPy.
    """
    empty = np.zeros((0, 3), dtype=np.float32)
    nx, ny, nz = field.shape
    if nx < 2 or ny < 2 or nz < 2:
        return empty

    # Values at the eight corners of every cell, in the bit order of the table above.
    corner_slices = [
        field[:-1, :-1, :-1], field[1:, :-1, :-1],
        field[1:, 1:, :-1], field[:-1, 1:, :-1],
        field[:-1, :-1, 1:], field[1:, :-1, 1:],
        field[1:, 1:, 1:], field[:-1, 1:, 1:],
    ]
    case = np.zeros((nx - 1, ny - 1, nz - 1), dtype=np.uint8)
    for i, values in enumerate(corner_slices):
        case |= (values < 0).astype(np.uint8) << i

    active = EDGE_MASKS[case] != 0
    if not active.any():
        return empty

    ix, iy, iz = np.nonzero(active)
    cases = case[ix, iy, iz]
    corner_values = np.stack([values[ix, iy, iz] for values in corner_slices], axis=1)

    steps = np.array(
        [xs[1] - xs[0], ys[1] - ys[0], zs[1] - zs[0]],
        dtype=np.float64,
    )
    origins = np.stack([xs[ix], ys[iy], zs[iz]], axis=1)

    edge_start = EDGE_VERTICES[:, 0]
    edge_end = EDGE_VERTICES[:, 1]
    start_values = corner_values[:, edge_start]
    end_values = corner_values[:, edge_end]
    spread = end_values - start_values
    t = np.zeros_like(start_values)
    np.divide(-start_values, spread, out=t, where=(spread != 0))
    t = np.clip(t, 0.0, 1.0)

    start_offsets = CORNER_OFFSETS[edge_start]
    delta_offsets = CORNER_OFFSETS[edge_end] - start_offsets
    edge_points = origins[:, None, :] + (
        start_offsets[None, :, :] + t[:, :, None] * delta_offsets[None, :, :]
    ) * steps[None, None, :]

    triangles = TRI_TABLE[cases][:, :15].reshape(-1, 5, 3)
    valid = triangles[:, :, 0] >= 0
    cell_ids, triangle_ids = np.nonzero(valid)
    if len(cell_ids) == 0:
        return empty

    chosen_edges = triangles[cell_ids, triangle_ids].astype(np.intp)
    points = edge_points[cell_ids[:, None], chosen_edges]
    # The table winds triangles one way; reversing them makes the face normals
    # point from the negative side of the field to the positive side.
    points = points[:, ::-1, :]
    return points.reshape(-1, 3).astype(np.float32)


class ImplicitSurface(Surface):
    """
    The surface where a function of three variables equals a level:
    f(x, y, z) = level.

    The function is sampled over a box made of grid cells. Every cell the surface
    passes through gets its piece of the surface from the marching cubes table, as
    a list of triangles. Pass any callable which takes x, y and z as arrays and
    returns the field values at those points:

        def torus(x, y, z):
            return (np.sqrt(x**2 + y**2) - 2)**2 + z**2 - 0.5**2

        surface = ImplicitSurface(torus, x_range=(-3, 3), y_range=(-3, 3), z_range=(-1, 1))

    The mesh is stored on the mobject like any other surface, so it can be moved,
    scaled, rotated and faded. Changing the function's parameters with `set_level`,
    `set_func`, `set_bounds` or `set_grid_resolution` rebuilds it in place, which
    makes it usable from an updater for animation. Meshes are kept in a small
    in-memory cache keyed by the sampled values and the sampling box, so building
    the same surface again does not extract it again.

    A Surface normally holds a grid of points which the shader turns into a mesh.
    This one instead holds triangles directly, which is what a shader resolution of
    zero tells it to read, so its `get_resolution()` is always `(0, 0)` and its
    sampling resolution is kept separately, see `get_grid_resolution`.
    """

    # One record per corner of a triangle, as the triangle list of a resolution zero
    # surface is read, see inserts/surface_mesh.wgsl and TexturedGeometry
    verts_per_record: int = 1

    _cache: "OrderedDict[bytes, np.ndarray]" = OrderedDict()
    _cache_limit: int = 24
    _cache_hits: int = 0
    _cache_misses: int = 0

    def __init__(
        self,
        func: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray],
        x_range: Tuple[float, float] = (-1.0, 1.0),
        y_range: Tuple[float, float] = (-1.0, 1.0),
        z_range: Tuple[float, float] = (-1.0, 1.0),
        resolution: int | Tuple[int, int, int] = 40,
        level: float = 0.0,
        color: ManimColor = BLUE,
        **kwargs,
    ):
        if not callable(func):
            raise TypeError("ImplicitSurface needs a callable func(x, y, z)")
        self.func = func
        self.x_range = tuple(float(value) for value in x_range)
        self.y_range = tuple(float(value) for value in y_range)
        self.z_range = tuple(float(value) for value in z_range)
        self.grid_resolution = self._normalize_resolution(resolution)
        self.level = float(level)
        from phanimlib import _engine

        self._rust_enabled = _engine.subsystem_engine("implicit_surface") == "rust"
        self._lowered_for = None
        self._lowered_program = None
        super().__init__(
            color=color,
            u_range=(0.0, 1.0),
            v_range=(0.0, 1.0),
            closed_axes=(False, False),
            # Zero says the records are a list of triangles rather than a grid,
            # see Surface.has_grid and inserts/surface_mesh.wgsl
            resolution=(0, 0),
            **kwargs,
        )

    @staticmethod
    def _normalize_resolution(resolution: int | Tuple[int, int, int]) -> Tuple[int, int, int]:
        if isinstance(resolution, (int, np.integer)):
            result = (int(resolution),) * 3
        else:
            result = tuple(int(value) for value in resolution)
        if len(result) != 3:
            raise ValueError("resolution must be an int or a tuple of three ints")
        if min(result) < 2:
            raise ValueError("resolution must be at least 2 along each axis")
        return result

    def init_points(self) -> None:
        self.rebuild()

    def get_level(self) -> float:
        return self.level

    def set_level(self, level: float) -> Self:
        level = float(level)
        if level != self.level:
            self.level = level
            self.rebuild()
        return self

    def get_func(self) -> Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray]:
        return self.func

    def set_func(self, func: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray]) -> Self:
        if not callable(func):
            raise TypeError("ImplicitSurface needs a callable func(x, y, z)")
        self.func = func
        self._lowered_for = None
        self._lowered_program = None
        return self.rebuild()

    def set_bounds(
        self,
        x_range: Tuple[float, float] | None = None,
        y_range: Tuple[float, float] | None = None,
        z_range: Tuple[float, float] | None = None,
    ) -> Self:
        if x_range is not None:
            self.x_range = tuple(float(value) for value in x_range)
        if y_range is not None:
            self.y_range = tuple(float(value) for value in y_range)
        if z_range is not None:
            self.z_range = tuple(float(value) for value in z_range)
        return self.rebuild()

    def get_grid_resolution(self) -> Tuple[int, int, int]:
        return self.grid_resolution

    def set_grid_resolution(self, resolution: int | Tuple[int, int, int]) -> Self:
        resolution = self._normalize_resolution(resolution)
        if resolution != self.grid_resolution:
            self.grid_resolution = resolution
            self.rebuild()
        return self

    def get_num_triangles(self) -> int:
        return len(self.data) // 3

    def rebuild(self) -> Self:
        """Sample the function on the grid and replace the mesh with the new surface."""
        nx, ny, nz = self.grid_resolution
        use_rust = getattr(self, "_rust_enabled", False)
        if use_rust and self._lowered_for is not self.func:
            from phanimlib._engine.expr import try_lower_function

            self._lowered_for = self.func
            self._lowered_program = try_lower_function(self.func, expected_arity=3)

        xs = ys = zs = None
        if use_rust and self._lowered_program is not None:
            from phanimlib import _phanim

            lowered = self._lowered_program
            bindings = lowered.evaluate_bindings()
            field_flat, key = _phanim.implicit_sample_compiled(
                lowered.program,
                bindings,
                self.x_range,
                self.y_range,
                self.z_range,
                self.grid_resolution,
                self.level,
            )
            key = bytes(key)

            def build_points():
                points_flat = _phanim.implicit_mesh_only(
                    field_flat,
                    self.x_range,
                    self.y_range,
                    self.z_range,
                    self.grid_resolution,
                )
                return np.asarray(points_flat, dtype=np.float32).reshape(-1, 3)
        else:
            xs = np.linspace(self.x_range[0], self.x_range[1], nx)
            ys = np.linspace(self.y_range[0], self.y_range[1], ny)
            zs = np.linspace(self.z_range[0], self.z_range[1], nz)
            X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
            values = np.asarray(self.func(X, Y, Z), dtype=np.float64)
            try:
                values = np.broadcast_to(values, X.shape)
            except ValueError as error:
                raise ValueError(
                    "ImplicitSurface func must return values broadcastable to the "
                    f"sampling grid {X.shape}, got shape {values.shape}"
                ) from error
            field = np.ascontiguousarray(values - self.level, dtype=np.float64)
            if use_rust:
                from phanimlib import _phanim

                field_flat = field.reshape(-1)
                key = bytes(
                    _phanim.implicit_mesh_key(
                        field_flat,
                        self.x_range,
                        self.y_range,
                        self.z_range,
                        self.grid_resolution,
                    )
                )

                def build_points():
                    points_flat = _phanim.implicit_mesh_only(
                        field_flat,
                        self.x_range,
                        self.y_range,
                        self.z_range,
                        self.grid_resolution,
                    )
                    return np.asarray(points_flat, dtype=np.float32).reshape(-1, 3)
            else:
                key = self._mesh_key(field)

                def build_points():
                    return _marching_cubes(field, xs, ys, zs)

        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            ImplicitSurface._cache_hits += 1
            points = cached
        else:
            points = build_points()
            ImplicitSurface._cache_misses += 1
            self._cache[key] = points
            while len(self._cache) > self._cache_limit:
                self._cache.popitem(last=False)

        self.set_points(points)
        return self

    def _mesh_key(self, field: np.ndarray) -> bytes:
        digest = hashlib.blake2b(digest_size=16)
        digest.update(np.ascontiguousarray(field, dtype=np.float32).tobytes())
        box = np.array([
            *self.x_range, *self.y_range, *self.z_range, *self.grid_resolution,
        ], dtype=np.float64)
        digest.update(box.tobytes())
        return digest.digest()

    @classmethod
    def clear_cache(cls) -> None:
        """Forget every mesh kept from earlier builds."""
        cls._cache.clear()
        cls._cache_hits = 0
        cls._cache_misses = 0

    @classmethod
    def cache_info(cls) -> dict[str, int]:
        """How many meshes are kept, how many may be, and how many requests hit or missed."""
        return {
            "size": len(cls._cache),
            "limit": cls._cache_limit,
            "hits": cls._cache_hits,
            "misses": cls._cache_misses,
        }
