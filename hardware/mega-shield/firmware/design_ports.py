"""The ports of a design on the Mega shield: pins from the PCF, directions from the yosys JSON or the Verilog.

The PCF only says which pad a port bit sits on (set_io <port> <pin>). Whether it is an input or an output
of the FPGA comes from the yosys JSON that flow.sh writes into the build directory (<name>.json), or else
from the port declarations of the Verilog source next to the PCF (flow.sh takes design.pcf next to design.v).

find_design() looks for both by the name of the bitstream: button_counter.rbt, blinky-p11.rbt and
AND_OR.rt.rbt are looked up as button_counter, blinky and AND_OR, next to the bitstream and in the example
directories of the repository.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]                                  # root of the repo
FLOWS = REPO / 'build' / 'flows'                        # results of flow.sh
PINS_H = HERE / 'preflight' / 'pins.h'


@dataclass
class Net:
    """An FPGA net the Mega reaches through the 1k arrays (pins.h)."""
    u1: int          # pin of the socket, P9 -> 9
    mega: str        # Mega pin, e.g. D12
    name: str        # FPGA net, e.g. P9, M0, DONE_PROG


def read_nets(path=PINS_H):
    """The nets of the firmware's sock[] table, in its order."""
    text = Path(path).read_text()
    return [Net(int(u1), mega, name) for u1, mega, name in
            re.findall(r'\{\s*\d+\s*,\s*(\d+)\s*,\s*(?:true|false)\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\}', text)]


@dataclass
class Port:
    name: str
    direction: str = '?'                       # input, output, inout or ? (not known)
    bits: dict = field(default_factory=dict)   # bit index (None for a scalar port) -> pin, e.g. 9 for P9

    @property
    def width(self):
        return len(self.bits)

    @property
    def is_bus(self):
        return None not in self.bits

    def label(self):
        if not self.is_bus:
            return self.name
        idx = sorted(self.bits)
        if idx == list(range(idx[0], idx[-1] + 1)):
            return f'{self.name}[{idx[-1]}:{idx[0]}]'
        return f'{self.name}[{",".join(map(str, reversed(idx)))}]'

    def bit_name(self, index):
        return self.name if index is None else f'{self.name}[{index}]'

    def msb_first(self):
        """(index, pin) from the highest bit down, the order a number is written in."""
        return sorted(self.bits.items(), key=lambda kv: -1 if kv[0] is None else kv[0], reverse=True)


def read_pcf(path):
    """Ports with their pins, in the order of the file. Raises ValueError on a line nextpnr would refuse."""
    ports = {}
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        w = line.split('#', 1)[0].split()
        if not w:
            continue
        if w[0] != 'set_io':
            raise ValueError(f'{path}:{n}: unknown command {w[0]!r} (only set_io)')
        args = [a for a in w[1:] if not a.startswith('-')]
        if len(args) != 2:
            raise ValueError(f'{path}:{n}: expected set_io [-nowarn] <port> <pin>')
        m = re.fullmatch(r'(.+?)(?:\[(\d+)\])?', args[0])
        p = re.fullmatch(r'P(\d+)', args[1], re.IGNORECASE)
        if not p:
            raise ValueError(f'{path}:{n}: pin {args[1]!r} is not of the form P<number>')
        port = ports.setdefault(m.group(1), Port(m.group(1)))
        port.bits[None if m.group(2) is None else int(m.group(2))] = int(p.group(1))
    return list(ports.values())


def directions_from_json(path):
    """{port: direction} of the top module of a yosys JSON."""
    modules = json.loads(Path(path).read_text())['modules']

    def is_top(m):
        top = str(m.get('attributes', {}).get('top', '0'))
        return set(top) <= {'0', '1'} and '1' in top

    tops = [m for m in modules.values() if is_top(m)] or [m for m in modules.values() if m.get('ports')]
    if len(tops) != 1:
        raise ValueError(f'{path}: no unique top module')
    return {name: p['direction'] for name, p in tops[0]['ports'].items()}


_DIR = re.compile(r'\b(input|output|inout)\b(.*?)(?=\b(?:input|output|inout)\b|;|\)\s*;|$)', re.DOTALL)
_TYPES = {'wire', 'reg', 'logic', 'signed', 'unsigned', 'integer', 'tri', 'var'}


def directions_from_verilog(path, wanted=()):
    """{port: direction} of the module in a Verilog file that declares the most of the wanted ports.

    Enough for the examples: ANSI headers (input clk, output [7:0] leds) and declarations in the body.
    """
    text = Path(path).read_text(errors='replace')
    text = re.sub(r'/\*.*?\*/|\(\*.*?\*\)', ' ', text, flags=re.DOTALL)
    text = re.sub(r'//[^\n]*', '', text)
    best = {}
    for body in re.findall(r'\bmodule\b(.*?)\bendmodule\b', text, re.DOTALL):
        dirs = {}
        for direction, decl in _DIR.findall(body):
            decl = re.sub(r'\[[^\]]*\]', ' ', decl)
            for item in decl.split(','):
                words = [w for w in re.findall(r'[A-Za-z_]\w*', item.split('=')[0]) if w not in _TYPES]
                if words:
                    dirs[words[-1]] = direction
        if not best or sum(p in dirs for p in wanted) > sum(p in best for p in wanted):
            best = dirs
    return best


def read_directions(path, wanted=()):
    path = Path(path)
    return directions_from_json(path) if path.suffix == '.json' else directions_from_verilog(path, wanted)


def stems(bitstream):
    """Design names a bitstream file may belong to, most specific first."""
    name = Path(bitstream).name
    out = [name.rsplit('.', 1)[0], name.split('.', 1)[0]]
    s = out[-1]
    while '-' in s:
        s = s.rsplit('-', 1)[0]
        out.append(s)
    return list(dict.fromkeys(s for s in out if s))


def search_dirs(bitstream):
    dirs = [Path(bitstream).resolve().parent, REPO / 'examples', *sorted(REPO.glob('hardware/*/examples'))]
    return [d for d in dict.fromkeys(dirs) if d.is_dir()]


def find_design(bitstream):
    """(pcf, direction source) for a bitstream; each may be None."""
    dirs = search_dirs(bitstream)
    pcf = next((d / f'{s}.pcf' for s in stems(bitstream) for d in dirs if (d / f'{s}.pcf').is_file()), None)
    return pcf, find_direction_source(bitstream, pcf)


def find_direction_source(bitstream, pcf):
    """The yosys JSON next to the bitstream, else the Verilog next to the PCF, else the JSON of the build."""
    names = stems(pcf) if pcf else []
    names += [s for s in stems(bitstream) if s not in names] if bitstream else []
    here = Path(bitstream).resolve().parent if bitstream else None
    candidates = [here / f'{s}.json' for s in names] if here else []
    if pcf:
        candidates.append(Path(pcf).with_suffix('.v'))
    candidates += [FLOWS / f'{s}.json' for s in names]
    candidates += [d / f'{s}.v' for s in names for d in (search_dirs(bitstream) if bitstream else [])]
    return next((c for c in candidates if c.is_file()), None)


def load_design(pcf, direction_source=None):
    """Ports of the PCF with their directions (? where the source does not name the port)."""
    ports = read_pcf(pcf)
    if direction_source:
        dirs = read_directions(direction_source, [p.name for p in ports])
        for p in ports:
            p.direction = dirs.get(p.name, '?')
    return ports


def guess_clock(ports):
    """The single-bit input that most likely is the clock: by name, else the one on P9 (GCLK)."""
    singles = [p for p in ports if p.direction == 'input' and not p.is_bus]
    for p in singles:
        if re.fullmatch(r'(?i)clk\w*|clock\w*|\w*_clk', p.name):
            return p
    return next((p for p in singles if p.bits[None] == 9), None)
