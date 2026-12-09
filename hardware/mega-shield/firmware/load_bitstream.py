"""Load an XC2064 bitstream (.rbt or .bit) through the Mega shield.

The preflight firmware receives the bitstream over the serial port, switches
VCC_FPGA off and on (this clears the XC2064) and shifts the bits in slave
serial mode. Success means DONE went High.

usage: python load_bitstream.py design.rbt [--port COM15]
"""
import argparse
import re
import sys
import time

import serial
from serial.tools import list_ports


def read_bits(path):
    data = open(path, 'rb').read()
    if path.lower().endswith('.rbt'):    # 7 text lines, then one line of 0/1 per header and frame
        lines = (l.strip() for l in data.decode('ascii', 'replace').splitlines())
        return ''.join(l for l in lines if re.fullmatch(r'[01]+', l))
    return ''.join(f'{b:08b}' for b in data)


class BitstreamError(ValueError):
    pass


def build_stream(bits):
    """Header and the 160 frames as in the file, then 8 ones; anything behind the frames is dropped."""
    m = re.match(r'1{4,}0010([01]{24})1111', bits)
    if not m:
        raise BitstreamError('no XC2000 header at the start (ones, 0010, 24-bit length count, 1111)')
    pos = m.end()
    for i in range(160):
        frame = bits[pos:pos + 75]
        if len(frame) < 75 or frame[0] != '0' or frame[-3:] != '111':
            raise BitstreamError(f'frame {i + 1} is malformed (expected 0, 71 data bits, 111)')
        pos += 75
    out = bits[:pos] + '11111111'
    out += '1' * (-len(out) % 8)
    return bytes(int(out[i:i + 8], 2) for i in range(0, len(out), 8)), int(m.group(1), 2), bits[m.end():pos].count('0')


def firmware_frame(data):
    """What the firmware takes after 'b': length (2 bytes, little endian), data, checksum (sum of the bytes)."""
    return len(data).to_bytes(2, 'little') + data + bytes([sum(data) & 0xFF])


def mega_ports():
    """Serial ports of Arduino Megas (2560 of Arduino and of Arduino.org)."""
    return [p.device for p in list_ports.comports() if p.vid in (0x2341, 0x2A03) and p.pid in (0x0010, 0x0042)]


def find_port():
    ports = mega_ports()
    if not ports:
        sys.exit('no Arduino Mega found, give the port with --port')
    return ports[0]


def wait_for(ser, tokens, timeout, echo=True):
    """Read lines until one contains one of the tokens; returns that line."""
    end = time.time() + timeout
    while time.time() < end:
        line = ser.readline().decode('ascii', 'replace').rstrip()
        if line:
            if echo:
                print('  ' + line)
            if any(t in line for t in tokens):
                return line
    sys.exit(f'timeout waiting for {" / ".join(tokens)}')


def load(path, port=None):
    """Reset the Mega, load the bitstream; returns the open port (configuration kept) or exits."""
    try:
        data, length, programmed = build_stream(read_bits(path))
    except BitstreamError as e:
        sys.exit(str(e))
    print(f'{path}: length count {length}, 160 frames, {programmed} programmed bits, {len(data)} bytes to send')
    port = port or find_port()
    ser = serial.Serial(port, 115200, timeout=0.2)    # opening the port resets the Mega
    print(f'{port}: waiting for the firmware')
    wait_for(ser, ['Test I/O:'], 20)
    ser.write(b'b')
    wait_for(ser, ['[load] send'], 5)
    ser.write(firmware_frame(data))
    if 'LOAD OK' not in wait_for(ser, ['LOAD OK', 'LOAD FAILED'], 20):
        sys.exit(1)
    return ser


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Load an XC2064 bitstream through the Mega shield')
    ap.add_argument('bitstream', help='.rbt or .bit')
    ap.add_argument('--port', help='serial port of the Mega (default: first Arduino Mega found)')
    args = ap.parse_args()
    ser = load(args.bitstream, args.port)
    end = time.time() + 3                                  # a few current readings
    while time.time() < end:
        line = ser.readline().decode('ascii', 'replace').rstrip()
        if line:
            print('  ' + line)
