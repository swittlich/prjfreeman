# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
"""The XC2064 die as data: the routing lines, the CLBs, the routing tiles, the IOBs and where each of the
11,360 configuration bits lies. The chipdb generator and the bitstream tools build on it (bitmap.py, lines.py).

Origin: derived from Ken Shirriff's reverse engineering (github.com/shirriff/xc2064 at 4d35c218:
XC2064-def.txt, draw.js, iob.js), whose names of bits and lines it keeps; the text format of
xc2064unpack/xc2064pack uses them. Before it replaced his files (2026-12-02) it was checked against them: every
bit name, every line coordinate and every pad the same, and the chipdb generated from it byte-identical.

Bitstream: 160 frames of 71 bits; bit i lies in frame i // 71 at position i % 71. Frame 0 is at the right
edge of the die, position 0 at the bottom. The die is a grid of 9 x 9 routing tiles XY (row X from the top,
column Y from the left, A-I) with the 8 x 8 CLBs AA..HH in between: CLB XY lies to the lower right of tile XY.
Every CLB and every routing tile has an origin (frame, position); a layout gives its bits relative to it.

How to read the data:
  pictures   a layout as on the die: columns are frame offsets (higher frames to the left), rows position
             offsets (higher positions on top); each cell is the code of one bit, "." none
  crossbars  PIPs of a routing tile: columns are its vertical lines (col.Y.<a>), rows its horizontal lines
             (row.X.<b>), each cell the (frame, position) offset of the PIP bit at that crossing
  matrices   switch matrices: row = pin p, column = pin q, cell = offset of the bit "Magic @ <G> p q"
  maps       which layout each tile uses (rows A-I from the top, columns A-I from the left)
  variants   a layout derived from another: shifted, single bits moved, added or dropped (_variant)
Everything not described is unused ("----- NOT USED -----").
"""
from . import switches

FRAMES, FRAME_BITS = 160, 71
NBITS = FRAMES * FRAME_BITS
UNUSED = "----- NOT USED -----"


def _table(text):
    """Text table -> {(row label, column label): cell}. First line: the column labels; every further line: a
    row label and one cell per column; "." is an empty cell."""
    lines = [line.split() for line in text.strip("\n").splitlines() if line.strip()]
    cols, cells = lines[0], {}
    for row in lines[1:]:
        if len(row) != len(cols) + 1:
            raise ValueError("table row %r does not match the columns %r" % (row, cols))
        cells.update({(row[0], c): v for c, v in zip(cols, row[1:]) if v != "."})
    return cells


def _picture(text):
    """Picture of a layout (columns frame offsets, rows position offsets) -> {(frame, position): code}"""
    return {(int(f), int(p)): code for (p, f), code in _table(text).items()}


def _offset(cell):
    f, p = cell.split(",")
    return int(f), int(p)


def _crossbar(text):
    """PIP crossbar (columns vertical lines, rows horizontal lines) -> {(frame, position): (vertical, horizontal)}"""
    return {_offset(cell): (col, row) for (row, col), cell in _table(text).items()}


def _matrix(m, text):
    """Switch matrix XY.8.m (row pin p, column pin q) -> {(frame, position): (m, p, q)}"""
    return {_offset(cell): (m, int(p), int(q)) for (p, q), cell in _table(text).items()}


def _map(text):
    """Map of the die (columns A-I, rows A-I) -> {tile: layout}; "-" = none"""
    return {r + c: v for (r, c), v in _table(text).items() if v != "-"}


def _variant(base, shift=(0, 0), from_pos=None, move=None, add=None, drop=()):
    """Layout derived from base: every bit shifted by shift (with from_pos only the bits from that position up),
    then the bits in move put at their new position, the bits in add added and those in drop left out"""
    layout = {}
    for (f, p), item in base.items():
        if item in drop or item in (move or {}):
            continue
        if from_pos is None or p >= from_pos:
            f, p = f + shift[0], p + shift[1]
        layout[(f, p)] = item
    for item, pos in list((move or {}).items()) + list((add or {}).items()):
        if pos in layout:
            raise ValueError("variant: %r and %r at the same position %r" % (layout[pos], item, pos))
        layout[pos] = item
    return layout


# --- Floorplan --------------------------------------------------------------------------------------------
# Routing tiles with their pads (PC68 pins, left/upper first). GCLK enters at tile AA, ACLK at II; the
# repowering buffers sit on the lines through rows and columns D and G.
#    A         B         C         D         E         F         G         H         I
# A  P9        P7/P8     P5/P6     P3/P4     P68/P2    P66/P67   P64/P65   P62/P63   P61
# B  P12/P11                                                                         P58/P59
# C  P14/P13                                                                         P56/P57
# D  P16/P15                                                                         P54/P55
# E  P17                                                                             P53
# F  P20/P19                                                                         P50/P51
# G  P22/P21                                                                         P48/P49
# H  P24/P23                                                                         P46/P47
# I  P27       P29/P28   P31/P30   P33/P32   P36/P34   P38/P37   P40/P39   P42/P41   P43

# Origins (frame, position) of CLB XY and routing tile XY: frame of column Y, position of row X
CLB_FRAME = dict(zip("ABCDEFGH", (139, 121, 103, 83, 65, 47, 27, 9)))
CLB_POS = dict(zip("ABCDEFGH", (57, 49, 40, 32, 24, 15, 7, 0)))
TILE_FRAME = dict(zip("ABCDEFGHI", (142, 124, 106, 86, 68, 50, 30, 12, 0)))
TILE_POS = dict(zip("ABCDEFGHI", (65, 57, 49, 40, 32, 24, 15, 7, 0)))


# --- Routing lines ----------------------------------------------------------------------------------------
# Name col.Y.<a> (vertical, in the channel to the left of CLB column Y) or row.X.<b> (horizontal, in the
# channel above CLB row X), position as the G coordinate of Shirriff's grid (lines.py). Columns and rows B-H
# all have the same lines: G = start of the column or row + offset of the line.
COL_START = dict(zip("BCDEFGH", (27, 47, 67, 87, 107, 127, 147)))
ROW_START = dict(zip("BCDEFGH", (139, 120, 101, 82, 63, 44, 25)))
COL_OFFSETS = {
    "clbw1": -5,        # stubs of the CLB to the left: the same lines as clbr1-3 of the column to the left
    "clbw2": -4,
    "clbw3": -3,
    "local.1": 0,       # single-length segments from switch matrix to switch matrix
    "local.2": 1,
    "local.3": 3,
    "local.4": 4,
    "local.5": 6,       # the fifth vertical line: passes no matrix, one connection point per row
    "local.6": 7,       # track of the direct connection Y -> B of the CLB to the right
    "long.1": 8,        # Long Lines
    "long.2": 9,
    "clk": 10,          # GCLK
    "x": 11,            # X of the CLBs above and below, hard-wired to B and C (direct interconnect)
    "clbl2": 12,        # pin stubs of the CLB (clb = input D, alias XY.D; clbr1 = input A, alias XY.A)
    "clbl1": 13,
    "clb": 14,
    "clbr1": 15,
    "clbr2": 16,
    "clbr3": 17,
}
ROW_OFFSETS = {
    "io1": 11,          # stubs of CLB and IOB pins (named by Shirriff)
    "io2": 10,
    "io3": 9,
    "local.0": 7,       # connection point of the fifth vertical line
    "local.1": 6,       # single-length segments
    "local.3": 5,
    "local.4": 3,
    "local.5": 2,
    "long.1": 0,        # Long Line
    "io4": -1,          # stubs; io6 carries X of the CLB
    "io5": -2,
    "io6": -3,
    "b": -4,            # inputs B, C, K and output Y of the CLB (aliases XY.B, XY.C, XY.K, XY.Y; XY.X = c)
    "c": -5,
    "k": -6,
    "y": -7,
}
# Columns and rows A and I (and CLK.AA.O at the top left): one G per line
COL_LINES = {
    "col.A.local.0": 0, "col.A.long.2": 3, "col.A.local.1": 5, "col.A.local.2": 6, "col.A.local.3": 8,
    "col.A.local.4": 9, "col.A.long.3": 11, "col.A.long.4": 12, "col.A.clk": 13, "col.A.local.5": 14,
    "col.A.io1": 15, "col.A.io2": 16, "col.A.io3": 17, "col.A.x": 18, "col.A.clbl1": 19, "col.A.clb": 21,
    "col.A.clbr1": 22, "col.A.clbr2": 23, "col.A.clbr3": 24, "col.I.clbw1": 162, "col.I.clbw2": 163,
    "col.I.clbw3": 164, "col.I.io1": 165, "col.I.io2": 166, "col.I.local.0": 167, "col.I.io3": 168,
    "col.I.long.1": 169, "col.I.long.2": 170, "col.I.local.1": 172, "col.I.local.2": 173, "col.I.local.3": 175,
    "col.I.local.4": 176, "col.I.long.3": 178, "col.I.local.5": 181,
}
ROW_LINES = {
    "row.A.local.0": 173, "CLK.AA.O": 170, "row.A.long.2": 169, "row.A.local.1": 167, "row.A.local.2": 166,
    "row.A.local.3": 164, "row.A.local.4": 163, "row.A.long.3": 161, "row.A.local.5": 160, "row.A.io2": 159,
    "row.A.io3": 158, "row.A.io4": 157, "row.A.io5": 156, "row.A.io6": 155, "row.A.b": 154, "row.A.c": 153,
    "row.A.k": 152, "row.A.y": 151, "row.I.local.0": 17, "row.I.io1": 16, "row.I.io2": 15, "row.I.io3": 14,
    "row.I.io4": 13, "row.I.long.1": 12, "row.I.local.1": 10, "row.I.local.2": 9, "row.I.local.3": 7,
    "row.I.local.4": 6, "row.I.long.2": 4, "row.I.clk": 3, "row.I.local.5": 0,
}


# --- CLBs -------------------------------------------------------------------------------------------------
# Codes in the CLB pictures, with the name of the bit after "CLB XY" (decoding: blocks.py):
#   F0-F7, G0-G7   truth table of the function generators F and G       "Logic Table: 1 Bit: n" / "2 ..."
#   f1, f2         F: input 1 from A or B, input 2 from B or C           "Logic Table: 1 Mux A/B", "... Mux B/C"
#   f3a, f3b       F: input 3 from C, D or Q (2 bits)                    "Logic Table: 1 Mux C/D/Q Bit: 0/1"
#   g1 ... g3b     the same for G                                        "Logic Table: 2 ..."
#   BS             F and G separate (not one function of 4 inputs)       "BASE FG"
#   xF xG yF yG    source of the outputs X and Y                         ".X F/M or Q", ".X G", ".Y ..."
#   LT             latch instead of flip-flop                            "Select Latch/FF"
#   SA SE, RD RE   asynchronous set and reset (2 bits each)              "Set A/F", "Set-Enable", "Reset D/G", ...
#   CE CI CS       clock: enable, invert, from input C                   "CLK enable", "CLK Invert", "" (no name)
#   a0-a4 ... k1   input multiplexers A, B, C, D and K                   ".A MuxBit: n" ...
# The mux bits of input A lie at the top of the CLB (A comes from the channel above), those of D at the
# bottom (from below); B and C come from the vertical channel to the left, X and Y leave to the right.


def _clb_name(code):
    """Code of a CLB picture -> the rest of the bit name after "CLB XY" (Shirriff's names)"""
    lut = {"F": 1, "G": 2, "f": 1, "g": 2}.get(code[0])
    if code[0] in "FG" and code[1:].isdigit():
        return " Logic Table: %d Bit: %s" % (lut, code[1:])
    if code[0] in "fg":
        return " Logic Table: %d %s" % (lut, {"1": "Mux A/B", "2": "Mux B/C", "3a": "Mux C/D/Q Bit: 0",
                                               "3b": "Mux C/D/Q Bit: 1"}[code[1:]])
    if code[0] in "abcdk":
        return ".%s MuxBit: %s" % (code[0].upper(), code[1:])
    return {"BS": " BASE FG", "LT": " Select Latch/FF", "SA": " Set A/F", "SE": " Set-Enable", "RD": " Reset D/G",
            "RE": " Reset-Enable", "CE": " CLK enable", "CI": " CLK Invert", "CS": "", "xF": ".X F/M or Q",
            "xG": ".X G", "yF": ".Y F/M or Q", "yG": ".Y G"}[code]


# The layout depends only on the row of the CLB
CLB_ROW = {"A": "A", "B": "BDEG", "C": "CF", "D": "BDEG", "E": "BDEG", "F": "CF", "G": "BDEG", "H": "H"}
CLB_LAYOUTS = {}
# rows B, D, E and G
CLB_LAYOUTS["BDEG"] = _picture("""
      17  16  15  14  13  12  11  10   9   8   7   6   5   4   3   2   1   0
  10   .   .   .   .   .   .   .   .   .   .   .   .   .  a1   .   .   .   .
   9  b4  c1  b1  b3  c3  c2  b2  c4   .  c0  b5  b0   .   .   .   .   .   .
   8   .   .  k1  k0  CS  CI  CE   .   .   .   .   .   .   .  a2  a0  a3   .
   7  RD  RE  SE  SA   .   .   .   .   .  LT  xF  xG  yG  yF   .   .   .   .
   6 f3b f3a   .   .   .   .  f2  f1   .   .   .  g1  g2   .   .   . g3a g3b
   5  F1  F0  F2  F3  F5  F4  F6  F7   .  BS  G7  G6  G4  G5  G3  G2  G0  G1
   4   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .
   3   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .
   2   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .  d0   .   .
   1   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .
   0   .   .   .   .   .   .   .   .   .   .   .   .  d1  d2   .   .   .  d3
""")
# top row: input A has a fifth mux bit (a4: the pad above), its mux bits lie further up
CLB_LAYOUTS["A"] = _picture("""
      17  16  15  14  13  12  11  10   9   8   7   6   5   4   3   2   1   0
  13   .   .   .   .   .   .   .   .   .   .   .  a2  a1  a0   .   .   .   .
  12   .   .   .   .   .   .   .   .   .   .   .  a3  a4   .   .   .   .   .
  11   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .
  10   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .
   9  c3  c2  b4  b3  c0   .   .   .   .   .   .   .   .   .   .   .   .   .
   8   .   .  k1  k0  CS  CI  CE   .   .   .   .   .  b0  b2  c1  b1  c4  b5
   7  RD  RE  SE  SA   .   .   .   .   .  LT  xF  xG  yG  yF   .   .   .   .
   6 f3b f3a   .   .   .   .  f2  f1   .   .   .  g1  g2   .   .   . g3a g3b
   5  F1  F0  F2  F3  F5  F4  F6  F7   .  BS  G7  G6  G4  G5  G3  G2  G0  G1
   4   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .
   3   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .
   2   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .  d0   .   .
   1   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .
   0   .   .   .   .   .   .   .   .   .   .   .   .  d1  d2   .   .   .  d3
""")
# bottom row: one bit lower; input D has a fifth mux bit (d4: the pad below)
CLB_LAYOUTS["H"] = _picture("""
      17  16  15  14  13  12  11  10   9   8   7   6   5   4   3   2   1   0
   9   .   .   .   .   .   .   .   .   .   .   .   .   .  a1   .   .   .   .
   8  b4  c1  b1  b3  c3  c2  b2  c4   .  c0  b5  b0   .   .   .   .   .   .
   7   .   .  k1  k0  CS  CI  CE   .   .   .   .   .   .   .  a2  a0  a3   .
   6  RD  RE  SE  SA   .   .   .   .   .  LT  xF  xG  yG  yF   .   .   .   .
   5 f3b f3a   .   .   .   .  f2  f1   .   .   .  g1  g2   .   .   . g3a g3b
   4  F1  F0  F2  F3  F5  F4  F6  F7   .  BS  G7  G6  G4  G5  G3  G2  G0  G1
   3   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .
   2   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .
   1   .   .   .   .   .   .   .   .   .   .   .  d3  d4   .   .   .   .   .
   0   .   .   .   .   .   .   .   .   .   .   .  d2  d1  d0   .   .   .   .
""")
# rows C and F are one bit taller: from position 5 up every bit lies 1 higher
CLB_LAYOUTS["CF"] = _variant(CLB_LAYOUTS["BDEG"], shift=(0, 1), from_pos=5)


# --- Routing tiles: PIPs ----------------------------------------------------------------------------------
# A PIP connects the vertical line col.Y.<a> with the horizontal line row.X.<b> of its tile; bit name
# "PIP  <G>" with the G coordinate of the crossing.
PIP_MAP = _map("""
   A         B         C         D         E         F         G         H         I
A  AA        top       top       top       top       top       top       top       AI
B  left.b    inner     inner     inner     inner     inner     inner     inner     right
C  left      inner     inner     inner     inner     inner     inner     inner     right
D  left.dg   inner     inner     inner     inner     inner     inner     inner     right.dg
E  left.e    inner     inner     inner     inner     inner     inner     inner     right.e
F  left      inner     inner     inner     inner     inner     inner     inner     right
G  left.dg   inner     inner     inner     inner     inner     inner     inner     right.dg
H  left      inner     inner     inner     inner     inner     inner     inner     right
I  IA        bottom    bottom    bottom    bottom    bottom    bottom    bottom    II
""")
PIP_LAYOUTS = {}
# interior tiles, 18 PIPs
PIP_LAYOUTS["inner"] = _crossbar("""
          local.1  local.2  local.3  local.4  local.5  local.6   long.1   long.2
local.0         .        .        .        .     12,2        .        .        .
local.1         .        .        .        .        .        .        .      3,2
local.3         .        .        .        .     11,2      8,2      7,2        .
local.4         .        .        .        .     10,2      9,2        .      2,2
local.5         .        .        .        .        .        .      4,2        .
long.1       13,2        .        .      0,2        .        .        .        .
io6             .      7,0        .      6,1        .        .      5,0        .
y            14,0        .      3,0        .     13,0        .        .      4,0
""")
# top edge (row A), 31 PIPs
PIP_LAYOUTS["top"] = _crossbar("""
          local.1  local.2  local.3  local.4  local.5   long.1   long.2    clbl2    clbr2
long.2          .        .        .        .        .      5,4        .        .     -1,4
local.1         .        .        .        .        .        .      2,2      8,3        .
local.2         .        .        .        .      7,2      4,3        .        .      4,4
local.3         .        .        .        .      6,3        .      0,5      5,2        .
local.4         .        .        .        .        .      2,3        .        .      0,4
long.3       12,3        .        .     -3,4        .      3,3      3,2      6,2        .
local.5      11,2        .      4,2        .        .      5,3        .        .        .
io4             .      8,2        .      7,4      7,3        .      8,4        .        .
io6             .      7,0        .      9,1        .      5,0        .        .        .
y            14,0        .      3,0        .     13,0        .      4,0        .        .
""")
# bottom edge (row I), 25 PIPs
PIP_LAYOUTS["bottom"] = _crossbar("""
          local.1  local.2  local.3  local.4  local.5   long.1   long.2    clbl2    clbr2
io1             .      8,3        .      7,1      7,2        .      8,1        .        .
io4          11,3        .      4,3        .        .      5,2        .        .        .
long.1       12,2        .        .     -3,1        .      3,2      3,3      6,3        .
local.1         .        .        .        .        .      2,2        .        .      0,1
local.2         .        .        .        .      6,2        .      0,0      5,3        .
local.3         .        .        .        .      7,3      4,2        .        .      4,1
local.4         .        .        .        .        .        .      2,3      8,2        .
long.2          .        .        .        .        .      5,1        .        .     -1,1
clk             .        .        .        .        .        .      6,1        .        .
""")
# left edge (column A), 17 PIPs
PIP_LAYOUTS["left"] = _crossbar("""
           long.2  local.1  local.2  local.3  local.4   long.3   long.4  local.5      io3
io2             .        .      7,8        .      6,9        .      4,8        .        .
local.1         .        .        .        .        .      8,2        .        .        .
local.3         .        .        .        .        .        .      6,2        .        .
local.4         .        .        .        .        .        .        .        .      9,2
local.5         .        .        .        .        .        .        .      4,2        .
long.1       12,2     13,2        .        .      0,2      7,2      2,2        .     10,2
io5          13,0     14,0        .      3,2        .      5,0        .        .        .
""")
# right edge (column I), 28 PIPs
PIP_LAYOUTS["right"] = _crossbar("""
              io1      io3   long.1   long.2  local.1  local.2  local.3  local.4   long.3
io2             .        .      4,6        .      3,6        .      5,6        .      7,7
local.1         .      1,1        .      0,2        .        .        .        .        .
local.3       3,1        .      6,2        .        .        .        .        .        .
local.4         .      7,1        .      6,1        .        .        .        .        .
local.5       4,1        .      5,1        .        .        .        .        .        .
long.1          .     6,-1      5,2      1,2      4,2        .        .      8,2      7,2
io5             .        .        .      0,1        .      2,1        .      8,1        .
b               .        .        .      2,0        .      3,0        .      8,0        .
y               .        .      5,0        .      4,0        .      6,0        .      7,0
""")
# corner top left, 22 PIPs
PIP_LAYOUTS["AA"] = _crossbar("""
           long.2  local.1  local.2  local.3  local.4   long.3   long.4        x    clbr2
long.2       11,2     10,2        .        .        .      5,4        .        .     -1,4
local.1       8,2      9,2        .        .        .        .        .     -1,2        .
local.2         .        .      5,2        .        .        .        .        .      4,4
local.3         .        .        .      3,2        .        .      0,5     -2,2        .
local.4         .        .        .        .     -3,2        .        .        .      0,4
long.3          .        .        .        .     -3,4      4,2      1,2      0,2        .
io5           7,2        .      6,2        .      7,4        .      8,4        .        .
""")
# corner top right, 20 PIPs
PIP_LAYOUTS["AI"] = _crossbar("""
           long.1   long.2  local.1  local.2  local.3  local.4   long.3
long.2          .        .        .        .        .      7,1      6,1
local.1         .        .        .        .        .      8,3      7,3
local.2         .        .        .        .      4,1        .        .
local.3         .        .        .      2,1        .        .        .
local.4         .        .      3,1        .        .        .        .
long.3        5,3      6,3        .        .        .        .        .
io2             .      0,1        .      1,1        .      8,1      5,1
b               .      2,0        .      3,0        .      8,0        .
y             5,0        .      4,0        .      6,0        .      7,0
""")
# corner bottom left, 23 PIPs
PIP_LAYOUTS["IA"] = _crossbar("""
           long.2  local.1  local.2  local.3  local.4   long.3   long.4        x    clbr2
io1           7,3        .      6,3        .      7,1        .      8,1        .        .
long.1          .        .        .        .     -3,1      4,3      1,3      0,3        .
local.1         .        .        .        .     -3,3        .        .        .      0,1
local.2         .        .        .      3,3        .        .      0,0     -2,3        .
local.3         .        .      5,3        .        .        .        .        .      4,1
local.4       8,3      9,3        .        .        .        .        .     -1,3        .
long.2       11,3     10,3        .        .        .      5,1        .        .     -1,1
clk             .        .        .        .        .        .      6,1        .        .
""")
# corner bottom right, 13 PIPs
PIP_LAYOUTS["II"] = _crossbar("""
           long.1   long.2  local.1  local.2  local.3  local.4   long.3
io3           4,5        .      3,5        .      5,5        .      7,6
long.1        4,3      1,3        .        .        .        .        .
local.1         .        .      3,3        .        .        .        .
local.2         .        .        .      2,3        .        .        .
local.3         .        .        .        .      5,3        .        .
local.4         .        .        .        .        .      8,2      7,3
long.2          .        .        .        .        .      8,3      6,3
""")
# rows D and G (repowering buffers): like left, 3 PIP bits elsewhere
PIP_LAYOUTS["left.dg"] = _variant(
    PIP_LAYOUTS["left"],
    move={("long.4", "io2"): (4, 9), ("local.4", "io2"): (6, 10), ("local.2", "io2"): (7, 9)},
)
# row B: like left, 2 PIP bits elsewhere
PIP_LAYOUTS["left.b"] = _variant(
    PIP_LAYOUTS["left"],
    move={("local.4", "io2"): (2, 10), ("local.2", "io2"): (12, 10)},
)
# row E (only one pad, P17): like left, without 5 PIPs
PIP_LAYOUTS["left.e"] = _variant(
    PIP_LAYOUTS["left"],
    drop=[("local.1", "io5"), ("local.3", "io5"), ("local.5", "local.5"), ("long.2", "io5"), ("long.3", "io5")],
)
# rows D and G (repowering buffers): like right, 4 PIP bits elsewhere
PIP_LAYOUTS["right.dg"] = _variant(
    PIP_LAYOUTS["right"],
    move={("local.1", "io2"): (3, 7), ("long.1", "io2"): (4, 7), ("local.3", "io2"): (5, 7),
          ("long.3", "io2"): (7, 8)},
)
# row E (only one pad, P53): like right, without 6 PIPs
PIP_LAYOUTS["right.e"] = _variant(
    PIP_LAYOUTS["right"],
    drop=[("io3", "local.1"), ("io3", "local.4"), ("io3", "long.1"), ("local.2", "io5"), ("local.4", "io5"),
          ("long.2", "io5")],
)


# --- Routing tiles: switch matrices -----------------------------------------------------------------------
# Two per tile, XY.8.1 and XY.8.2, each with 8 pins: 1-2 top, 3-4 right, 5-6 bottom, 7-8 left (switches.py).
# The bit "Magic @ <G> p q" connects pin p with pin q; <G> is the position of the matrix. Inside, every pin
# reaches 5 of the 6 pins on the other sides; at the edge the pins on the outer side are missing.
SWITCH_MAP = _map("""
   A       B       C       D       E       F       G       H       I
A  -       top     top     top     top     top     top     top     -
B  left    inner   inner   inner   inner   inner   inner   inner   right
C  left    inner   inner   inner   inner   inner   inner   inner   right
D  left    inner   inner   inner   inner   inner   inner   inner   right
E  left    inner   inner   inner   inner   inner   inner   inner   right
F  left    inner   inner   inner   inner   inner   inner   inner   right
G  left    inner   inner   inner   inner   inner   inner   inner   right
H  left    inner   inner   inner   inner   inner   inner   inner   right
I  -       bottom  bottom  bottom  bottom  bottom  bottom  bottom  -
""")
SWITCH_LAYOUTS = {}
# interior tiles
SWITCH_LAYOUTS["inner"] = {**_matrix(1, """
        1     2     3     4     5     6     7     8
1       .     .   6,2     .  10,4   6,3  14,4  13,4
2       .     .   8,4   8,3   9,3   9,4     .  11,3
3       .     .     .     .   7,3     .  12,4  11,4
4       .     .     .     .   7,4   6,4  12,3  13,3
5       .     .     .     .     .     .  10,3     .
6       .     .     .     .     .     .  14,3  14,2
7       .     .     .     .     .     .     .     .
8       .     .     .     .     .     .     .     .
"""), **_matrix(2, """
        1     2     3     4     5     6     7     8
1       .     .   0,3     .   2,4   2,3   3,3   3,4
2       .     .  -2,4  -3,4   5,3   1,4     .   5,2
3       .     .     .     .  -2,2     .  -2,3   0,4
4       .     .     .     .  -3,3   1,3  -1,3  -1,4
5       .     .     .     .     .     .   5,4     .
6       .     .     .     .     .     .   4,4   4,3
7       .     .     .     .     .     .     .     .
8       .     .     .     .     .     .     .     .
""")}
# bottom edge
SWITCH_LAYOUTS["bottom"] = {**_matrix(1, """
        1     2     3     4     5     6     7     8
1       .     .     .     .     .     .  14,3  13,2
2       .     .   9,3   9,2     .     .     .  10,3
3    12,3     .     .     .     .     .  14,2     .
4       .     .     .     .     .     .     .  10,2
5       .     .     .     .     .     .     .     .
6       .     .     .     .     .     .     .     .
7       .     .     .  11,2     .     .     .     .
8       .     .  13,3     .     .     .     .     .
"""), **_matrix(2, """
        1     2     3     4     5     6     7     8
1       .     .  -1,3     .     .     .   1,2   0,2
2       .     .  -3,2  -3,3     .     .     .  -2,3
3       .     .     .     .     .     .     .     .
4       .     .     .     .     .     .     .     .
5       .     .     .     .     .     .     .     .
6       .     .     .     .     .     .     .     .
7       .     .   1,3  -1,2     .     .     .     .
8       .     .   0,3  -2,2     .     .     .     .
""")}
# left edge
SWITCH_LAYOUTS["left"] = {**_matrix(1, """
        1     2     3     4     5     6     7     8
1       .     .     .     .  10,4  13,4     .     .
2       .     .     .     .   9,4  11,4     .     .
3    11,2   8,4     .     .   7,4     .     .     .
4       .   5,4     .     .   6,4  12,4     .     .
5       .     .     .     .     .     .     .     .
6       .     .     .     .     .     .     .     .
7       .     .     .     .     .     .     .     .
8       .     .     .     .     .     .     .     .
"""), **_matrix(2, """
        1     2     3     4     5     6     7     8
1       .     .  -2,3     .  -2,2  -2,4     .     .
2       .     .     .   5,2  -1,3   0,4     .     .
3       .   0,3     .     .  -1,4     .     .     .
4       .     .     .     .  -3,3  -3,4     .     .
5       .     .     .     .     .     .     .     .
6       .     .     .     .     .     .     .     .
7       .     .     .     .     .     .     .     .
8       .     .     .     .     .     .     .     .
""")}
# right edge
SWITCH_LAYOUTS["right"] = {**_matrix(1, """
       1    2    3    4    5    6    7    8
1      .    .    .    .  2,4  3,3    .  1,3
2      .    .    .    .  2,3    .    .  1,4
3      .    .    .    .    .    .    .    .
4      .    .    .    .    .    .    .    .
5      .    .    .    .    .    .  0,4    .
6      .  3,4    .    .    .    .  3,2  2,2
7    0,3    .    .    .    .    .    .    .
8      .    .    .    .    .    .    .    .
"""), **_matrix(2, """
       1    2    3    4    5    6    7    8
1      .    .    .    .    .  5,4  4,4    .
2      .    .    .    .  8,3    .    .    .
3      .    .    .    .    .    .    .    .
4      .    .    .    .    .    .    .    .
5    7,4    .    .    .    .    .  7,3    .
6      .  5,3    .    .    .    .  4,3  6,3
7      .    .    .    .    .    .    .    .
8    6,4  8,4    .    .    .    .    .    .
""")}
# top edge
SWITCH_LAYOUTS["top"] = {**_matrix(1, """
        1     2     3     4     5     6     7     8
1       .     .     .     .     .     .     .     .
2       .     .     .     .     .     .     .     .
3       .     .     .     .     .     .  10,3     .
4       .     .     .     .     .  12,2     .  14,3
5       .     .   9,3   9,2     .     .  10,2     .
6       .     .     .     .     .     .  13,3  14,2
7       .     .     .  13,2     .     .     .     .
8       .     .  11,3     .     .     .     .     .
"""), **_matrix(2, """
        1     2     3     4     5     6     7     8
1       .     .     .     .     .     .     .     .
2       .     .     .     .     .     .     .     .
3       .     .     .     .     .     .     .     .
4       .     .     .     .     .     .     .     .
5       .     .  -3,2  -3,3     .     .  -2,2     .
6       .     .     .  -1,2     .     .   0,3   1,3
7       .     .  -2,3   0,2     .     .     .     .
8       .     .  -1,3   1,2     .     .     .     .
""")}


# --- Routing tiles: repowering buffers --------------------------------------------------------------------
# A buffer on a single-length line at the boundary of a section, bit name "Bidi <G>"; its direction follows
# from the routing (graph.py). ("col", a, d): on col.Y.<a> at y = G of row.X.local.1 + d; ("row", a, d): on
# row.X.<a> at x = G of col.Y.local.1 + d.
BIDI_MAP = _map("""
   A           B           C           D           E           F           G           H           I
A  -           -           -           top         -           -           top         -           -
B  -           -           -           horizontal  -           -           horizontal  -           -
C  -           -           -           horizontal  -           -           horizontal  -           -
D  left        vertical    vertical    both        vertical    vertical    both        vertical    right
E  -           -           -           horizontal  -           -           horizontal  -           -
F  -           -           -           horizontal  -           -           horizontal  -           -
G  left        vertical    vertical    both        vertical    vertical    both        vertical    right
H  -           -           -           horizontal  -           -           horizontal  -           -
I  -           -           -           bottom      -           -           bottom      -           -
""")
BIDI_LAYOUTS = {
    "vertical": {  # rows D and G: buffers on the vertical lines
        (-3, 5): ("col", "local.4", 2),
        (3, 5): ("col", "local.3", 2),
        (6, 5): ("col", "local.2", 2),
        (8, 5): ("col", "local.5", 2),
        (14, 5): ("col", "local.1", 2),
    },
    "horizontal": {  # columns D and G: buffers on the horizontal lines
        (15, -3): ("row", "local.4", -2),
        (15, 0): ("row", "local.5", -2),
        (16, 0): ("row", "local.1", -2),
        (16, 4): ("row", "local.3", -2),
    },
    "top": {  # top edge
        (15, 1): ("row", "local.4", -2),
        (15, 5): ("row", "local.1", -2),
        (16, 4): ("row", "local.3", -2),
        (16, 5): ("row", "local.2", -2),
    },
    "bottom": {  # bottom edge
        (15, 0): ("row", "local.4", -2),
        (16, 0): ("row", "local.3", -2),
        (16, 1): ("row", "local.2", -2),
        (16, 4): ("row", "local.1", -2),
    },
    "left": {  # left edge
        (-3, 5): ("col", "local.4", 2),
        (3, 5): ("col", "local.3", 2),
        (6, 5): ("col", "local.2", 2),
        (14, 5): ("col", "local.1", 2),
    },
    "right": {  # right edge
        (0, 6): ("col", "local.1", 2),
        (1, 5): ("col", "local.2", 2),
        (2, 5): ("col", "local.3", 2),
        (8, 5): ("col", "local.4", 2),
    },
}
BIDI_LAYOUTS["both"] = {**BIDI_LAYOUTS["vertical"], **BIDI_LAYOUTS["horizontal"]}  # crossings of D and G


# --- IOBs -------------------------------------------------------------------------------------------------
# Codes in the IOB pictures, with the name of the bit after "IOB Pnn" (decoding: iobmux.py, blocks.py):
#   O0-O5   output multiplexer                                      ".O MuxBit: n"
#   T0-T2   tristate multiplexer; t0 is its bit 0 on most pads      ".T MuxBit: n", t0 has no suffix ("IOB Pnn")
#   I       input direct or latched                                 ".I PAD/Latched"
#   K0-K3   clock mux of the latched inputs of one chip side, at P9, P59, P27 and P24      ".K MuxBit: n"
# Offsets relative to the routing tile of the pad (PADS). Each edge tile has up to two pads; top and bottom are
# mirror images of each other.


def _iob_name(code):
    """Code of an IOB picture -> the rest of the bit name after "IOB Pnn" (Shirriff's names)"""
    if code == "t0":
        return ""
    if code == "I":
        return ".I PAD/Latched"
    return ".%s MuxBit: %s" % (code[0], code[1:])


IOB_LAYOUTS = {}
# top edge, left pad of the tile
IOB_LAYOUTS["topleft"] = _picture("""
     14 13 12 11 10  9
   5 O3 O0 T1 t0  I T2
   4  . O2 O1  .  .  .
""")
# top edge, right pad
IOB_LAYOUTS["topright"] = _picture("""
     26 25 24 23 22 21 20 19 18 17 16 15 14
   5 T2 T1 t0  .  I  .  .  .  . O0 O1 O3  .
   4  .  .  .  .  .  .  .  .  .  . O2  . O4
""")
# right edge, upper pad
IOB_LAYOUTS["rightupper"] = _picture("""
      3  2  1  0
   0  .  . O0  .
  -1 O3 O4 O2 O1
  -2  . T2 t0  I
  -3 T1  .  .  .
""")
# right edge, lower pad
IOB_LAYOUTS["rightlower"] = _picture("""
      8  7  6  5  4  3  2
   7  .  .  . T2  .  .  .
   6  . O4 O3  .  .  .  .
   5 O2 O1 O0 T1 t0  .  I
""")
# bottom edge, right pad
IOB_LAYOUTS["bottomright"] = _picture("""
     26 25 24 23 22 21 20 19 18 17 16 15 14
   1  .  .  .  .  .  .  .  .  .  . O2  . O4
   0 T2 T1 t0  .  I  .  .  .  . O0 O1 O3  .
""")
# bottom edge, left pad
IOB_LAYOUTS["bottomleft"] = _picture("""
     14 13 12 11 10  9
   1  . O2 O1  .  .  .
   0 O3 O0 T1 t0  I T2
""")
# left edge, lower pad
IOB_LAYOUTS["leftlower"] = _picture("""
     17 16 15
   7 T0 T1 T2
   6 O1 O2 O3
   5  .  I O0
""")
# left edge, upper pad
IOB_LAYOUTS["leftupper"] = _picture("""
     17 16 15 14
   4  I O3 O2 O1
   3  .  .  .  .
   2  .  .  . O0
   1  .  .  .  .
   0 T0 T1 T2  .
""")
# topright.dg: in columns D and G
IOB_LAYOUTS["topright.dg"] = _variant(IOB_LAYOUTS["topright"], shift=(2, 0), move={"O4": (14, 4)})
# bottomright.dg: in columns D and G
IOB_LAYOUTS["bottomright.dg"] = _variant(IOB_LAYOUTS["bottomright"], shift=(2, 0), move={"O4": (14, 1)})
# rightlower.dg: in rows D and G
IOB_LAYOUTS["rightlower.dg"] = _variant(IOB_LAYOUTS["rightlower"], shift=(0, 1))
# leftlower.dg: in rows D and G
IOB_LAYOUTS["leftlower.dg"] = _variant(IOB_LAYOUTS["leftlower"], shift=(0, 1))
# P9: corner AA, also the K mux of the top side (its bits lie at the right end of the edge)
IOB_LAYOUTS["P9"] = _variant(
    IOB_LAYOUTS["topleft"],
    add={"K0": (-140, 4), "K1": (-139, 4), "K3": (-136, 4), "K2": (-135, 4), "O4": (15, 4)},
)
# P59: also the K mux of the right side
IOB_LAYOUTS["P59"] = _variant(
    IOB_LAYOUTS["rightlower"],
    add={"K0": (1, 11), "K1": (2, 11), "K2": (3, 11), "K3": (4, 11)},
)
# P27: corner IA, also the K mux of the bottom side
IOB_LAYOUTS["P27"] = _variant(
    IOB_LAYOUTS["bottomleft"],
    add={"K3": (12, 3), "K2": (13, 3), "O4": (14, 1), "K1": (15, 1), "K0": (16, 1)},
)
# P24: also the K mux of the left side
IOB_LAYOUTS["P24"] = _variant(
    IOB_LAYOUTS["leftupper"],
    add={"K3": (14, -4), "K2": (15, -4), "K1": (16, -4), "K0": (17, -4)},
)
# P61: corner AI
IOB_LAYOUTS["P61"] = _variant(IOB_LAYOUTS["topright"], shift=(-6, 0))
# P43: corner II, with a sixth output mux bit
IOB_LAYOUTS["P43"] = _variant(IOB_LAYOUTS["bottomright"], shift=(-6, 0), add={"O5": (8, 0)})
# pin (PC68), routing tile, place in the tile, pad name in XACT, IOB layout (order as in iob.js)
PADS = [
    ("P9", "AA", "topleft", "PAD1", "P9"),
    ("P8", "AB", "topright", "PAD2", "topright"),
    ("P7", "AB", "topleft", "PAD3", "topleft"),
    ("P6", "AC", "topright", "PAD4", "topright"),
    ("P5", "AC", "topleft", "PAD5", "topleft"),
    ("P4", "AD", "topright", "PAD6", "topright.dg"),
    ("P3", "AD", "topleft", "PAD7", "topleft"),
    ("P2", "AE", "topright", "PAD8", "topright"),
    ("P68", "AE", "topleft", "PAD9", "topleft"),
    ("P67", "AF", "topright", "PAD10", "topright"),
    ("P66", "AF", "topleft", "PAD11", "topleft"),
    ("P65", "AG", "topright", "PAD12", "topright.dg"),
    ("P64", "AG", "topleft", "PAD13", "topleft"),
    ("P63", "AH", "topright", "PAD14", "topright"),
    ("P62", "AH", "topleft", "PAD15", "topleft"),
    ("P61", "AI", "topright", "PAD16", "P61"),
    ("P59", "BI", "rightlower", "PAD17", "P59"),
    ("P58", "BI", "rightupper", "PAD18", "rightupper"),
    ("P57", "CI", "rightlower", "PAD19", "rightlower"),
    ("P56", "CI", "rightupper", "PAD20", "rightupper"),
    ("P55", "DI", "rightlower", "PAD21", "rightlower.dg"),
    ("P54", "DI", "rightupper", "PAD22", "rightupper"),
    ("P53", "EI", "rightlower", "PAD23", "rightlower"),
    ("P51", "FI", "rightlower", "PAD24", "rightlower"),
    ("P50", "FI", "rightupper", "PAD25", "rightupper"),
    ("P49", "GI", "rightlower", "PAD26", "rightlower.dg"),
    ("P48", "GI", "rightupper", "PAD27", "rightupper"),
    ("P47", "HI", "rightlower", "PAD28", "rightlower"),
    ("P46", "HI", "rightupper", "PAD29", "rightupper"),
    ("P43", "II", "bottomright", "PAD30", "P43"),
    ("P42", "IH", "bottomleft", "PAD31", "bottomleft"),
    ("P41", "IH", "bottomright", "PAD32", "bottomright"),
    ("P40", "IG", "bottomleft", "PAD33", "bottomleft"),
    ("P39", "IG", "bottomright", "PAD34", "bottomright.dg"),
    ("P38", "IF", "bottomleft", "PAD35", "bottomleft"),
    ("P37", "IF", "bottomright", "PAD36", "bottomright"),
    ("P36", "IE", "bottomleft", "PAD37", "bottomleft"),
    ("P34", "IE", "bottomright", "PAD38", "bottomright"),
    ("P33", "ID", "bottomleft", "PAD39", "bottomleft"),
    ("P32", "ID", "bottomright", "PAD40", "bottomright.dg"),
    ("P31", "IC", "bottomleft", "PAD41", "bottomleft"),
    ("P30", "IC", "bottomright", "PAD42", "bottomright"),
    ("P29", "IB", "bottomleft", "PAD43", "bottomleft"),
    ("P28", "IB", "bottomright", "PAD44", "bottomright"),
    ("P27", "IA", "bottomleft", "PAD45", "P27"),
    ("P24", "HA", "leftupper", "PAD46", "P24"),
    ("P23", "HA", "leftlower", "PAD47", "leftlower"),
    ("P22", "GA", "leftupper", "PAD48", "leftupper"),
    ("P21", "GA", "leftlower", "PAD49", "leftlower.dg"),
    ("P20", "FA", "leftupper", "PAD50", "leftupper"),
    ("P19", "FA", "leftlower", "PAD51", "leftlower"),
    ("P17", "EA", "leftlower", "PAD52", "leftlower"),
    ("P16", "DA", "leftupper", "PAD53", "leftupper"),
    ("P15", "DA", "leftlower", "PAD54", "leftlower.dg"),
    ("P14", "CA", "leftupper", "PAD55", "leftupper"),
    ("P13", "CA", "leftlower", "PAD56", "leftlower"),
    ("P12", "BA", "leftupper", "PAD57", "leftupper"),
    ("P11", "BA", "leftlower", "PAD58", "leftlower"),
]

# --- Clock buffer inputs and global options: absolute (frame, position) -----------------------------------
# GCLK (CLK.AA.I) at the top left and ACLK (CLK.II.I) at the bottom right; codes see iobmux.CLKMUX_SPEC
CLOCK_BITS = {
    (2, 2): "CLB CLK.II.I MuxBit: 5",
    (3, 2): "CLB CLK.II.I MuxBit: 2",
    (4, 2): "CLB CLK.II.I MuxBit: 1",
    (5, 2): "CLB CLK.II.I MuxBit: 3",
    (6, 0): "CLB CLK.II.I MuxBit: 6",
    (6, 2): "CLB CLK.II.I MuxBit: 4",
    (7, 0): "CLB CLK.II.I MuxBit: 7",
    (7, 2): "CLB CLK.II.I MuxBit: 0",
    (155, 67): "CLB CLK.AA.I MuxBit: 5",
    (156, 67): "CLB CLK.AA.I MuxBit: 4",
    (157, 65): "CLB CLK.AA.I MuxBit: 0",
    (157, 67): "CLB CLK.AA.I MuxBit: 1",
    (158, 65): "CLB CLK.AA.I MuxBit: 3",
    (159, 65): "CLB CLK.AA.I MuxBit: 2",
}
GLOBAL_BITS = {
    (0, 2): "Other UNknown 1",
    (0, 3): "Other DONE pin Pullup/No Pullup",
    (0, 30): "Other UNknown 4",
    (1, 2): "Other UNknown 2",
    (8, 70): "Other UNknown 3",
    (157, 0): "Other Single/Unlimited FPGA readback if readback enabled",
    (158, 0): "Other FPGA readback Enabled/Disable",
    (158, 69): "Other TTL/CMOS level Inputs",
}


def bit_names(lines):
    """Name of each of the NBITS bits, UNUSED if it has none. lines: lines.Lines (G coordinates)."""
    names = [None] * NBITS

    def put(frame, pos, name):
        i = frame * FRAME_BITS + pos
        if not (0 <= frame < FRAMES and 0 <= pos < FRAME_BITS) or names[i] is not None:
            raise ValueError("bit (%d, %d) outside the bitstream or used twice: %s" % (frame, pos, name))
        names[i] = name

    col, row = lines.col_info, lines.row_info
    for r in "ABCDEFGH":
        for c in "ABCDEFGH":
            for (f, p), code in CLB_LAYOUTS[CLB_ROW[r]].items():
                put(CLB_FRAME[c] + f, CLB_POS[r] + p, "CLB " + r + c + _clb_name(code))
    for t, lay in PIP_MAP.items():
        for (f, p), (a, b) in PIP_LAYOUTS[lay].items():
            g = "%dG%d" % (col["col.%s.%s" % (t[1], a)], row["row.%s.%s" % (t[0], b)])
            put(TILE_FRAME[t[1]] + f, TILE_POS[t[0]] + p, "PIP  " + g)
    pos = switches.positions(lines)
    for t, lay in SWITCH_MAP.items():
        for (f, p), (m, a, b) in SWITCH_LAYOUTS[lay].items():
            put(TILE_FRAME[t[1]] + f, TILE_POS[t[0]] + p, "Magic @ %s %d %d" % (pos["%s.8.%d" % (t, m)], a, b))
    for t, lay in BIDI_MAP.items():
        for (f, p), (side, a, d) in BIDI_LAYOUTS[lay].items():
            if side == "col":
                x, y = col["col.%s.%s" % (t[1], a)], row["row.%s.local.1" % t[0]] + d
            else:
                x, y = col["col.%s.local.1" % t[1]] + d, row["row.%s.%s" % (t[0], a)]
            put(TILE_FRAME[t[1]] + f, TILE_POS[t[0]] + p, "Bidi %dG%d" % (x, y))
    for pin, t, _, _, lay in PADS:
        for (f, p), code in IOB_LAYOUTS[lay].items():
            put(TILE_FRAME[t[1]] + f, TILE_POS[t[0]] + p, "IOB " + pin + _iob_name(code))
    for (f, p), name in list(CLOCK_BITS.items()) + list(GLOBAL_BITS.items()):
        put(f, p, name)
    return [n or UNUSED for n in names]
