# Arduino Mega Shield 

We decided to use an Arduino Mega Shield for our tests because it is readily available to us, has enough pins and also operates at a 5V logic level. In principle, this setup should allow us to test all the functions of our toolchain. However, we will not be able to test edge cases – particularly those relating to frequency – in this way. For the time being, this shield is intended for evaluation purposes. 

Another idea was to use the openFPGALoader, but this won’t be necessary with this setup, as we can supply the bitstream directly from the ATmega via SPI. The bitstream thus becomes part of the ATmega’s firmware. 

## System

![System context of the Mega shield](docs/images/mega-shield-system.svg)

- **Configuration:** the ATmega2560 loads the bitstream in slave serial mode over its hardware SPI:
  SCK → CCLK, MOSI → DIN (P58), MISO ← M1/RDATA for readback. R1–R7 (10 kΩ to VCC_FPGA) hold
  M0 = M1 = M2 = 1 and CCLK high while the Mega is in reset.
- **Signals:** each of the 58 I/O pads and the six configuration pins goes to its own Mega pin through
  1 kΩ (RN1–RN16). If both sides drive a line against each other, at most 5 mA flow.
- **Supply:** +5V → load switch U2 (on/off from D4) → shunt R9 (1 Ω) → VCC_FPGA. The INA226 (U3,
  I²C address 0x40 on D20/D21) measures the XC2064 current (2.5 µA/LSB, up to 82 mA) and VCC_FPGA.
  The LEDs and their buffer run from +5V, outside the measurement.
- **Clocks:** usually from the Mega itself: its timers generate the clock, D12 (OC1B) drives P9, the
  GCLK input. P2–P8 and P67/P68 are on timer outputs too (see the pinout). Other options are a 4 MHz
  crystal on P43/P46 or an external generator on J8 CLK_IN (P9).
- **User interface:** eight LEDs show P51 and P53–P59 through a 74HCT541 buffer, so they do not load
  the pads. The buffer inputs are on the XC2064 side of the series resistors, so the Mega (D43–D49,
  D51) can drive the LEDs as well, through 1 kΩ, while the XC2064 does not drive these pads, e.g.
  before configuration. Push button SW1 is on D13.

Firmware rule: before VCC_FPGA goes off, all Mega pins become inputs without pull-up, so that no pin
feeds a switched-off XC2064.

## Host software

The scripts in [firmware/](firmware/) talk to [preflight.ino](firmware/preflight/preflight.ino) over the
Mega's USB serial port (115200 baud):

- [shield_gui.py](firmware/shield_gui.py): a window to load a bitstream and work with the running design.
  It drives the FPGA inputs Low, High or releases them, shows the outputs ten times a second, steps the
  clock (single pulses or n pulses, on any input) or lets it run free on P9 (Timer1, 1 Hz to 8 MHz), and
  passes SW1 on to an input. A second tab shows all 64 nets the Mega reaches.
  `pip install PySide6 pyserial`, then `python shield_gui.py [design.rbt] [--port COM8]`.
- [load_bitstream.py](firmware/load_bitstream.py): loads a bitstream from the command line.
- [test_examples.py](firmware/test_examples.py): loads `blinky` or `button_counter` and checks them clock
  by clock.

The GUI takes the pins from the PCF and the port directions from the yosys JSON or the Verilog
([design_ports.py](firmware/design_ports.py)). It looks them up by the name of the bitstream
(`blinky-p11.rbt` and `AND_OR.rt.rbt` count as `blinky-p11`, `blinky` and `AND_OR`): next to the
bitstream, where `flow.sh` puts a copy of the PCF and the JSON, then in `examples/` and
`hardware/*/examples/`. Both files can also be chosen by hand. Only nets the design declares as `input`
or `inout` can be driven.

Opening the port resets the Mega, and its start-up power-cycles VCC_FPGA: every new connection clears
the XC2064.

## PCB

Rev 0.2, KiCad 10 project in [pcb/](pcb/) (4 layers). The interactive BOM is in
[pcb/bom/ibom.html](pcb/bom/ibom.html) (open it locally in a browser).

![Board layout, rev 0.2](docs/images/mega-shield-rev02.png)

*Board layout (KiCad PCB editor). XC2064 socket U1 on the left, series resistor arrays along the
Mega headers, supply (U2, U3) and LED buffer (U4) on the right.*

![3D view from the top, rev 0.2](docs/images/mega-shield-rev02-3d_top.png)

*3D view from the top.*

![3D view from the side, rev 0.2](docs/images/mega-shield-rev02-3d_side.png)

*3D view from the side.*

## Pinout

Derived from the netlist of the rev 0.2 schematic. The same map for the firmware is in
[firmware/preflight/pins.h](firmware/preflight/pins.h); [firmware/check_pins.py](firmware/check_pins.py)
checks it against the PCB.

### XC2064 socket (U1)

- **Port:** AVR port bit, for direct port access.
- **Mega function:** only the timer, interrupt, UART and SPI functions of the pin.
- **Series R:** the 4 × 1 kΩ array between socket pin and Mega pin.
- A `~` marks an active-low signal.

| U1 pin | XC2064 | Mega pin | Port | Mega function | Series R | Note |
|-------:|--------|----------|------|---------------|----------|------|
| 1 | GND | – | – | – | – | GND |
| 2 | P2 | D5 | PE3 | OC3A | RN1 |  |
| 3 | P3 | D6 | PH3 | OC4A | RN1 |  |
| 4 | P4 | D7 | PH4 | OC4B | RN1 |  |
| 5 | P5 | D8 | PH5 | OC4C | RN1 |  |
| 6 | P6 | D9 | PH6 | OC2B | RN2 |  |
| 7 | P7 | D10 | PB4 | OC2A | RN2 |  |
| 8 | P8 | D11 | PB5 | OC1A | RN2 |  |
| 9 | P9 | D12 | PB6 | OC1B | RN2 | GCLK input, J8 CLK_IN |
| 10 | `~PWRDWN` | D22 | PA0 |  | RN3 | 10 kΩ pull-up R7 |
| 11 | P11 | D23 | PA1 |  | RN3 |  |
| 12 | P12 | D24 | PA2 |  | RN3 |  |
| 13 | P13 | D25 | PA3 |  | RN3 |  |
| 14 | P14 | D26 | PA4 |  | RN4 |  |
| 15 | P15 | D27 | PA5 |  | RN4 |  |
| 16 | P16 | D28 | PA6 |  | RN4 |  |
| 17 | P17 | D29 | PA7 |  | RN4 |  |
| 18 | VCC | – | – | – | – | VCC_FPGA |
| 19 | P19 | D30 | PC7 |  | RN5 |  |
| 20 | P20 | D31 | PC6 |  | RN5 |  |
| 21 | P21 | D32 | PC5 |  | RN5 |  |
| 22 | P22 | D33 | PC4 |  | RN5 |  |
| 23 | P23 | D34 | PC3 |  | RN6 |  |
| 24 | P24 | D35 | PC2 |  | RN6 |  |
| 25 | `M1/~RDATA` | D50 | PB3 | MISO | RN6 | 10 kΩ pull-up R5 |
| 26 | M0/RTRIG | D36 | PC1 |  | RN6 | 10 kΩ pull-up R4 |
| 27 | P27/M2 | A0 | PF0 |  | RN7 | 10 kΩ pull-up R6 |
| 28 | P28/HDC | A1 | PF1 |  | RN7 |  |
| 29 | P29 | A2 | PF2 |  | RN7 |  |
| 30 | P30/LDC | A3 | PF3 |  | RN7 |  |
| 31 | P31 | A4 | PF4 |  | RN8 |  |
| 32 | P32 | A5 | PF5 |  | RN8 |  |
| 33 | P33 | A6 | PF6 |  | RN8 |  |
| 34 | P34 | A7 | PF7 |  | RN8 |  |
| 35 | GND | – | – | – | – | GND |
| 36 | P36 | A8 | PK0 |  | RN9 |  |
| 37 | P37 | A9 | PK1 |  | RN9 |  |
| 38 | P38 | A10 | PK2 |  | RN9 |  |
| 39 | P39 | A11 | PK3 |  | RN9 |  |
| 40 | P40 | A12 | PK4 |  | RN10 |  |
| 41 | P41 | A13 | PK5 |  | RN10 |  |
| 42 | P42 | A14 | PK6 |  | RN10 |  |
| 43 | P43/XTL2 | A15 | PK7 |  | RN10 | JP4 closed; JP3 to Y2 |
| 44 | `~RESET` | D53 | PB0 | SS | RN11 | 10 kΩ pull-up R1 |
| 45 | `DONE/~PROG` | D37 | PC0 |  | RN11 | 10 kΩ pull-up R2 |
| 46 | P46/XTL1 | D38 | PD7 | T0 | RN11 | JP5 closed; JP2 to Y2 |
| 47 | P47 | D39 | PG2 |  | RN11 |  |
| 48 | P48 | D40 | PG1 |  | RN12 |  |
| 49 | P49 | D41 | PG0 |  | RN12 |  |
| 50 | P50 | D42 | PL7 |  | RN12 |  |
| 51 | P51 | D43 | PL6 |  | RN12 | LED D1 (via U4) |
| 52 | VCC | – | – | – | – | VCC_FPGA |
| 53 | P53 | D44 | PL5 | OC5C | RN13 | LED D2 (via U4) |
| 54 | P54 | D45 | PL4 | OC5B | RN13 | LED D3 (via U4) |
| 55 | P55 | D46 | PL3 | OC5A | RN13 | LED D4 (via U4) |
| 56 | P56 | D47 | PL2 | T5 | RN13 | LED D5 (via U4) |
| 57 | `P57/~RCLK` | D48 | PL1 | ICP5 | RN14 | LED D6 (via U4) |
| 58 | P58/DIN | D51 | PB2 | MOSI | RN14 | LED D7 (via U4) |
| 59 | P59/DOUT | D49 | PL0 | ICP4 | RN14 | LED D8 (via U4) |
| 60 | CCLK | D52 | PB1 | SCK | RN14 | 10 kΩ pull-up R3 |
| 61 | P61 | D19 | PD2 | RXD1, INT2 | RN15 |  |
| 62 | P62 | D18 | PD3 | TXD1, INT3 | RN15 |  |
| 63 | P63 | D17 | PH0 | RXD2 | RN15 |  |
| 64 | P64 | D16 | PH1 | TXD2 | RN15 |  |
| 65 | P65 | D15 | PJ0 | RXD3 | RN16 |  |
| 66 | P66 | D14 | PJ1 | TXD3 | RN16 |  |
| 67 | P67 | D2 | PE4 | OC3B, INT4 | RN16 |  |
| 68 | P68 | D3 | PE5 | OC3C, INT5 | RN16 |  |

Some groups fill a whole 8-bit port and can be read or written at once:
PORTA = `~PWRDWN`, P11–P17; PORTC = P19–P24, M0, DONE; PORTF = P27–P34; PORTK = P36–P43;
PORTL = P50, P51, P53–P57, P59.

### Other Mega pins

| Mega pin | Port | Use |
|----------|------|-----|
| D0, D1 | PE0, PE1 | USB serial, left free |
| D4 | PG5 | ON input of load switch U2 (VCC_FPGA). R8 (100 kΩ to +5V) keeps VCC_FPGA on while the Mega is in reset. |
| D13 | PB7 | Push button SW1 to GND through R22 (1 kΩ), use the internal pull-up. D13 also drives the on-board LED and blinks in the bootloader; R22 limits the current then. |
| D20 / SDA | PD1 | INA226 SDA, pull-up R10 (4.7 kΩ) |
| D21 / SCL | PD0 | INA226 SCL, pull-up R11 (4.7 kΩ) |
| 5V (J7) | – | +5V for U2, U3, U4 |
| GND (J1, J2, J7) | – | GND |

AREF, IOREF, RESET, 3V3, VIN and the second SDA/SCL and 5V pins on J1/J2 are not connected.

### Jumpers and clock input

| Ref | Default | Function |
|-----|---------|----------|
| JP2 | open | P46/XTL1 to the crystal circuit |
| JP3 | open | P43/XTL2 to the crystal circuit |
| JP4 | closed | P43 to Mega A15 |
| JP5 | closed | P46 to Mega D38 |
| J8 | – | CLK_IN: external clock on P9 (pin 1) and GND (pin 2), for speed tests beyond the 8 MHz of the Mega timers. Set D12 to input first. |

To use the crystal Y2 (4 MHz), close JP2 and JP3 and cut JP4 and JP5. Without it, P43 and P46 are
ordinary I/O.
