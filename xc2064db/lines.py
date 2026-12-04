# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
"""Line names and their G coordinates (die.py).

Every vertical line is named col.<column>.<kind>, every horizontal one row.<row>.<kind> (columns and rows
A-I like the tiles AA..II). Its G coordinate is the position in Shirriff's grid, which the bit names of PIPs,
switch matrices and buffers also use, e.g. "170G23" = column line at x 170, row line at y 23. A PIP is the
crossing of a col line with a row line.

The columns and rows B-H all have the same lines at fixed offsets (die.COL_OFFSETS/ROW_OFFSETS, as in
initNames() of Shirriff's draw.js); the edges (columns A and I, rows A and I) come from tables
(die.COL_LINES/ROW_LINES). Names that Shirriff assigned himself ("My invention", e.g. io1-io6, clbl/clbr) are
lines in the chip, just without names from the original. Aliases such as "AB.B" (the row through input B of
the CLB AB) exist as in draw.js.
"""
from . import die


class Lines:
    """col_info/row_info: name (also aliases) -> G; col_name/row_name: G -> name without alias"""

    def __init__(self):
        self.col_info = dict(die.COL_LINES)
        self.row_info = dict(die.ROW_LINES)
        for c in "BCDEFGH":
            for kind, off in die.COL_OFFSETS.items():
                self.col_info["col.%s.%s" % (c, kind)] = die.COL_START[c] + off
            for kind, off in die.ROW_OFFSETS.items():
                self.row_info["row.%s.%s" % (c, kind)] = die.ROW_START[c] + off
        self.col_name = self._by_g(self.col_info)
        self.row_name = self._by_g(self.row_info)
        # aliases per CLB, as at the end of initNames()
        for r in "ABCDEFGH":
            for c in "ABCDEFGH":
                t = r + c
                for pin, line in (("B", "b"), ("C", "c"), ("K", "k"), ("X", "c"), ("Y", "y")):
                    self.row_info[t + "." + pin] = self.row_info["row.%s.%s" % (r, line)]
                self.col_info[t + ".D"] = self.col_info["col.%s.clb" % c]
                self.col_info[t + ".A"] = self.col_info["col.%s.clbr1" % c]

    @staticmethod
    def _by_g(info):
        """G -> name. According to draw.js, clbw1-3 of a column are the same lines as clbr1-3 of the column
        to the left (for the assignment of the IOBs); then the clbr name applies, clbw remains an alias in
        col_info."""
        by_g = {}
        for name, g in info.items():
            if g in by_g:
                old = by_g[g]
                if ".clbw" in name and ".clbr" in old:
                    continue
                if ".clbw" in old and ".clbr" in name:
                    by_g[g] = name
                    continue
                raise ValueError("two lines with G %d: %s and %s" % (g, old, name))
            by_g[g] = name
        return by_g

    def pip_name(self, g):
        """'170G23' -> 'col.I.long.2:row.?' (crossing as col:row), None if one side is unknown"""
        x, y = (int(v) for v in g.split("G"))
        col, row = self.col_name.get(x), self.row_name.get(y)
        return "%s:%s" % (col, row) if col and row else None

    def canonical_col(self, name):
        """Alias (e.g. 'AB.A') -> line name"""
        return self.col_name[self.col_info[name]]

    def canonical_row(self, name):
        return self.row_name[self.row_info[name]]
