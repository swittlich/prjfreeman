"""Load an example onto the XC2064 and check it through the Mega.

  blinky          examples/blinky.v of the arch: the Mega clocks P9 and reads leds = ctr[15:8]
  button_counter  ../examples/button_counter.v: the Mega presses "the button" on P8 and reads
                  the counter on the LEDs D1..D8; afterwards SW1 is passed on to P8

usage: python test_examples.py blinky blinky.rbt [--port COM15]
       python test_examples.py button_counter button_counter.rbt [--port COM15]

The bitstreams come from the flow (in the dev container, from the fat root):
  arch/xc2064/flow.sh arch/xc2064/hardware/mega-shield/examples/button_counter.v \
      --vopt out=build/flows/xc2064/button_counter.cfg.txt
  python3 arch/xc2064/tools/xc2064pack build/flows/xc2064/button_counter.cfg.txt \
      -o build/flows/xc2064/button_counter.rbt
"""
import argparse
import sys
import time

from load_bitstream import load, wait_for


def cmd(ser, line):
    ser.write(line.encode() + b'\n')
    reply = wait_for(ser, ['OK', 'ERR', 'NETS'], 5, echo=False)
    if reply.startswith('ERR'):
        sys.exit(f'{line}: {reply}')
    return reply


def read_bus(ser, pins):
    """Read the nets and assemble them to a number, pins[0] = bit 0."""
    nets = dict(kv.split('=') for kv in cmd(ser, 'g').split()[1:])
    return sum(int(nets[f'P{p}']) << i for i, p in enumerate(pins))


def check(name, got, want):
    print(f'  {name}: {got} (expected {want}) {"ok" if got == want else "WRONG"}')
    return got == want


def test_blinky(ser):
    leds = [7, 6, 5, 4, 3, 2, 68, 67]              # leds[0..7], see examples/blinky.pcf
    cmd(ser, 'w P8 1')                             # rst
    cmd(ser, 'n P9 2')
    cmd(ser, 'w P8 0')
    ok = check('after reset', read_bus(ser, leds), 0)
    cmd(ser, 'n P9 255')
    ok &= check('after 255 clocks', read_bus(ser, leds), 0)
    cmd(ser, 'n P9 1')
    ok &= check('after 256 clocks', read_bus(ser, leds), 1)
    cmd(ser, 'n P9 4864')
    ok &= check('after 5120 clocks', read_bus(ser, leds), 20)
    cmd(ser, 'n P9 60416')
    ok &= check('after 65536 clocks (wraps)', read_bus(ser, leds), 0)
    return ok


class ButtonCounter:
    """button_counter.v clock by clock, for the expected values."""
    def __init__(self):
        self.pre = self.sync0 = self.sync1 = self.prev = self.ctr = 0

    def clocks(self, n, btn):
        for _ in range(n):
            inc = self.pre == 1023 or (self.sync1 and not self.prev)
            self.pre = (self.pre + 1) % 1024
            self.prev, self.sync1, self.sync0 = self.sync1, self.sync0, btn
            if inc:
                self.ctr = (self.ctr + 1) % 256


def test_button_counter(ser):
    leds = [51, 53, 54, 55, 56, 57, 58, 59]        # D1..D8
    model = ButtonCounter()

    def clocks(n, btn):                            # single clocks from the Mega: exact counts
        cmd(ser, f'w P8 {btn}')
        cmd(ser, f'n P9 {n}')
        model.clocks(n, btn)

    cmd(ser, 'w P8 0')                             # the open input still floats High from the
    ok = check('start value after configuration', read_bus(ser, leds), 0)   # configuration pull-ups
    clocks(1023, 0)
    ok &= check('after 1023 clocks', read_bus(ser, leds), model.ctr)
    clocks(1, 0)
    ok &= check('after 1024 clocks (first slow step)', read_bus(ser, leds), model.ctr)
    for i in range(1, 6):
        clocks(3, 1)                               # press: btn High for 3 clocks, then Low
        clocks(3, 0)
        ok &= check(f'after press {i}', read_bus(ser, leds), model.ctr)
    clocks(10 * 1024, 0)
    ok &= check('after 10 * 1024 more clocks', read_bus(ser, leds), model.ctr)
    for i in range(300):                           # past the wrap-around, slow steps in between
        clocks(3, 1)
        clocks(3, 0)
    ok &= check('after 300 more presses', read_bus(ser, leds), model.ctr)

    print('  ' + cmd(ser, 'k 1024'))               # free-running: one slow step per second
    time.sleep(0.2)
    start = read_bus(ser, leds)
    time.sleep(4)
    steps = (read_bus(ser, leds) - start) % 256
    print(f'  free-running: {steps} steps in 4 s {"ok" if 3 <= steps <= 5 else "WRONG"}')
    ok &= 3 <= steps <= 5
    print('  ' + cmd(ser, 't P8'))
    print('  The LEDs D1 (bit 0) .. D8 (bit 7) count up once per second, SW1 adds one more per press.')
    return ok


ap = argparse.ArgumentParser(description='Load an example onto the XC2064 and check it')
ap.add_argument('example', choices=['blinky', 'button_counter'])
ap.add_argument('bitstream', help='.rbt or .bit of that example')
ap.add_argument('--port')
args = ap.parse_args()

ser = load(args.bitstream, args.port)
print(f'test {args.example}:')
ok = (test_blinky if args.example == 'blinky' else test_button_counter)(ser)
ser.close()
print('PASSED' if ok else 'FAILED')
sys.exit(0 if ok else 1)
