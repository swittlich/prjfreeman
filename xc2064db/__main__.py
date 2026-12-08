# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
"""Coverage report and consistency checks of the chip data:  python3 -m xc2064db [bitstream ...]  (in arch/xc2064)

Exits with an error if a check fails. Coverage: which bits the package decodes (since the codes of the clock
buffer inputs became known, all used ones). Bitstreams from XACT as arguments (test/bitstreams.sh passes the
MAKEBITS references in test/reference) are checked for the direction of their repowering buffers.
"""
import collections
import sys

from . import bitmap, bitstream, clbmux, graph, iobmux, packages, switches
from .lines import Lines

failed = []


def check(ok, text):
    print("  [%s] %s" % ("ok" if ok else "FAIL", text))
    if not ok:
        failed.append(text)


def main(xact_bitstreams):
    entries = bitmap.load()
    lines = Lines()
    kinds = collections.Counter(e.kind for e in entries)

    print("Bit map (die.py)")
    print("  %s" % ", ".join("%s %d" % kv for kv in sorted(kinds.items(), key=lambda kv: -kv[1])))
    check(not bitmap.duplicates(entries), "every name in the bit map is unique (text format 'bit ...')")

    print("Lines: %d column names, %d row names" % (len(lines.col_name), len(lines.row_name)))
    pips = [e for e in entries if e.kind == "pip"]
    unresolved = [e.key[0] for e in pips if lines.pip_name(e.key[0]) is None]
    check(not unresolved, "all %d PIPs lie on the crossing of two named lines %s"
          % (len(pips), unresolved[:5]))

    conn = switches.connections(entries, lines)
    pats = switches.patterns(conn)
    print("Switch matrices: %d with Magic bits, %d patterns" % (len(conn), len(pats)))
    for pat, names in sorted(pats.items(), key=lambda kv: -len(kv[1])):
        print("  %3d x %2d connections: %s" % (len(names), len(pat), " ".join("%d-%d" % p for p in pat)))
    interior = max(pats, key=lambda p: len(pats[p]))
    check(len(conn) == 154 and len(pats[interior]) == 98, "154 matrices, 98 of them with the interior pattern")
    check(all(set(p) <= set(interior) for p in pats), "every edge pattern is a subset of the interior pattern")

    muxes = clbmux.muxes(lines, entries)
    nbits = sum(len(m.bits) for m in muxes.values())
    per_pin = collections.defaultdict(set)
    for m in muxes.values():
        per_pin[m.pin].add(len(m.sources))
    print("CLB input muxes (clb.js): %d muxes, %d bits; sources per input %s" % (
        len(muxes), nbits, ", ".join("%s %s" % (p, "-".join(map(str, sorted(v)))) for p, v in sorted(per_pin.items()))))
    check(nbits == kinds["clbmux"], "all %d CLB mux bits of the bit map belong to a mux" % kinds["clbmux"])
    check(all(len(set(v for v in m.codes.values() if v is not None)) == len(m.sources) for m in muxes.values()),
          "every source has exactly one code (source -> bits unique, for xc2064pack)")

    print("Routing graph (xc2064db.graph)")
    g = graph.Graph(entries, lines)
    kc = collections.Counter(c.kind for c in g.conns)
    print("  %s" % ", ".join("%s %d" % kv for kv in sorted(kc.items())))
    check(not g.skipped, "every PIP bit belongs to a connection of the graph %s" % list(g.skipped)[:4])
    print("  not modelled (iob.js): %s" % ", ".join("%s %s" % (p, s) for p, s, _ in g.unmodelled))

    print("Clock buffer inputs (iobmux.clkmuxes, codes from MAKEBITS)")
    cms = iobmux.clkmuxes(lines, entries)
    for name, cm in sorted(cms.items()):
        print("  %s (%s): %s" % (name, cm.net, ", ".join("%d %s" % (c, iobmux.source_name(cm.sources[k]))
                                                          for c, k in sorted(cm.codes.items(), reverse=True))))
    check(sum(len(cm.bits) for cm in cms.values()) == kinds["clkmux"],
          "all %d bits CLK.AA.I/CLK.II.I belong to one of the two muxes" % kinds["clkmux"])
    # bit 5 switches in a source at bits 0-4 (active 0); no bit: the default setting; ACLK: oscillator bits 6+7
    shape = all(c == (1 << len(cm.bits)) - 1 or (1 << len(cm.bits)) - 1 - c in [0x20 | 1 << i for i in range(5)]
                for cm in cms.values() for c in cm.codes if cm.sources[cm.codes[c]].kind != "osc")
    check(shape, "every source except the default setting: bit 5 and exactly one of bits 0-4 programmed")
    check(len(cms["CLK.AA.I"].codes) == 6 and len(cms["CLK.II.I"].codes) == 7 and
          {s for p, s, _ in g.unmodelled if p in cms} == {"@osc"},
          "in the graph: GCLK from 6 sources, ACLK from 6 (the oscillator has no Bel)")

    print("Repowering buffers (bidi bits)")
    gs = graph.Graph(entries, lines, split_bidi=True)
    nv = sum(1 for b in gs.buffers if b.line.startswith("col."))
    check(len(gs.buffers) == 158 and nv == 86 and
          {b.g for b in gs.buffers if b.line.startswith("col.")} == {52, 109} and
          {b.g for b in gs.buffers if b.line.startswith("row.")} == {65, 125},
          "158 buffers on the single-length segments at the section boundaries: %d vertical above rows D and G, "
          "%d horizontal before columns D and G" % (nv, len(gs.buffers) - nv))
    if xact_bitstreams:
        total, bad = 0, []
        for f in xact_bitstreams:
            ok, b = gs.bidi_check(bitstream.read(f).raw)
            total += ok
            bad += [(f.split("/")[-1],) + x for x in b]
        check(not bad, "direction of every used buffer: bit 0 drives down or right, bit 1 up or left (%d buffers "
              "in %d XACT bitstreams) %s" % (total, len(xact_bitstreams), bad or ""))

    print("Packages (xc2064db.packages, Data Books 1993/1994)")
    all_pads = [p[0] for p in iobmux.pads()]
    counts = {}
    for pkg in packages.PACKAGES:
        m = packages.pads(pkg, all_pads)
        counts[pkg] = len(m)
        check(set(m.values()) <= set(all_pads) and len(set(m.values())) == len(m),
              "%s: %d pins, each on its own pad of the pad table" % (pkg, len(m)))
    check(counts == {"PC68": 58, "PD48": 40, "PC44": 34, "PG68": 57},
          "number of user I/Os: PC68 58, PD48 40, PC44 34, PG68 57 (without P43, PGA pin unknown)")

    decoded = sum(n for k, n in kinds.items() if k != "unused")
    print("Coverage of the %d used bits:" % (bitmap.NBITS - kinds["unused"]))
    print("  decoded (pips, switch matrices, muxes of CLBs, IOBs and clock buffers, buffer direction, CLB and "
          "IOB configuration, options): %d" % decoded)
    if failed:
        print("%d checks failed" % len(failed))
        return 1
    return 0


sys.exit(main(sys.argv[1:]))
