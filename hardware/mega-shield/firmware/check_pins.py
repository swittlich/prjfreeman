"""Check the pin table in preflight/pins.h against the shield PCB.

Each socket pin (U1) is wired to a Mega pin through a 4x1k array that pairs
pins 1-8, 2-7, 3-6 and 4-5. P43 and P46 also pass the jumpers JP4/JP5.

usage: python check_pins.py [board.kicad_pcb] [pins.h]
"""
import os
import re
import sys

here = os.path.dirname(os.path.abspath(__file__))
pcb_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, '..', 'pcb', 'xc2064-mega-shield.kicad_pcb')
hdr_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, 'preflight', 'pins.h')


def blocks(text, token):
    """Yield every balanced '(token ...)' expression in text."""
    start = text.find('(' + token + ' ')
    while start != -1:
        depth, i, quoted = 0, start, False
        while True:
            c = text[i]
            if quoted:
                if c == '\\':
                    i += 1
                elif c == '"':
                    quoted = False
            elif c == '"':
                quoted = True
            elif c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    break
            i += 1
        yield text[start:i + 1]
        start = text.find('(' + token + ' ', i)


net_of, members = {}, {}
for fp in blocks(open(pcb_path, encoding='utf-8').read(), 'footprint'):
    ref = re.search(r'\(property "Reference" "([^"]+)"', fp).group(1)
    for pad in blocks(fp, 'pad'):
        net = re.search(r'\(net (?:\d+ )?"([^"]*)"\)', pad)
        if net:
            key = ref + '.' + re.match(r'\(pad "([^"]*)"', pad).group(1)
            net_of[key] = net.group(1)
            members.setdefault(net.group(1), set()).add(key)


def socket_pin(net):
    return next((int(k[3:]) for k in members[net] if k.startswith('U1.')), None)


expected = {}   # mega pin -> (socket pin, pull-up, label)
for net, keys in members.items():
    m = re.match(r'^/([DA])(\d+)', net)
    rn = sorted(k for k in keys if k.startswith('RN'))
    if not m or not rn:
        continue
    ref, p = rn[0].split('.')
    fnet = net_of[f'{ref}.{9 - int(p)}']
    u1 = socket_pin(fnet)
    if u1 is None:
        jp = next(k for k in members[fnet] if k.startswith('JP')).split('.')[0]
        u1 = socket_pin(net_of[f'{jp}.1'] if net_of[f'{jp}.1'] != fnet else net_of[f'{jp}.2'])
    pullup = any(net_of.get(f'{k.split(".")[0]}.{3 - int(k.split(".")[1])}') == 'VCC_FPGA'
                 for k in members[fnet] if re.match(r'R\d+\.', k))
    kind, num = m.group(1), int(m.group(2))
    expected[54 + num if kind == 'A' else num] = (u1, pullup, f'{kind}{num}')

rows = re.findall(r'\{\s*(\d+),\s*(\d+),\s*(true|false)\s*,\s*"([^"]+)",\s*"([^"]+)"\s*\}',
                  open(hdr_path, encoding='utf-8').read())
errors, seen = [], set()
for mega, u1, pullup, mname, fname in rows:
    mega, u1, pullup = int(mega), int(u1), pullup == 'true'
    if mega in seen:
        errors.append(f'{mname}: listed twice')
    seen.add(mega)
    if mega not in expected:
        errors.append(f'{mname} (pin {mega}): not wired to the socket on the PCB')
        continue
    e_u1, e_pullup, e_name = expected[mega]
    if mname != e_name:
        errors.append(f'pin {mega}: label "{mname}", PCB says {e_name}')
    if u1 != e_u1:
        errors.append(f'{mname}: socket pin U1.{u1} in pins.h, PCB says U1.{e_u1}')
    if pullup != e_pullup:
        errors.append(f'{mname}: pull-up {pullup} in pins.h, PCB says {e_pullup}')
for mega in sorted(set(expected) - seen):
    errors.append(f'{expected[mega][2]} -> U1.{expected[mega][0]}: missing in pins.h')

if errors:
    print(f'FAIL: {len(errors)} problem(s)')
    print('\n'.join('  ' + e for e in errors))
    sys.exit(1)
print(f'OK: all {len(rows)} entries in pins.h match the PCB')
