"""Shield GUI: load a bitstream onto the XC2064 and work with the running design.

Talks to preflight.ino over the Mega's serial port (115200 baud):
  - loads .rbt/.bit files like load_bitstream.py (b, then length, data, checksum)
  - drives the FPGA inputs of the design Low or High or releases them (w P8 0|1|z)
  - shows the FPGA outputs, read ten times a second (g)
  - clocks the design: single steps or n steps on any input (n P9 1), free-running on P9 from Timer1 (k 1000)
  - passes SW1 on to an input (t P8), power-cycles, switches VCC_FPGA off, re-arms the e-fuse
The pins come from the PCF of the design, the directions from the yosys JSON or the Verilog. Both are found
by the name of the bitstream (design_ports.py) and can be chosen by hand.

Opening the port resets the Mega, and its start-up power-cycles VCC_FPGA: connecting clears the XC2064.

usage: python shield_gui.py [design.rbt] [--port COM15]
needs: pip install PySide6 pyserial
"""
import argparse
import html
import json
import queue
import re
import sys
import threading
import time
from pathlib import Path

import serial
from serial.tools import list_ports
from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSpinBox, QSplitter, QTabWidget, QToolButton, QVBoxLayout, QWidget)

import design_ports as dp
from load_bitstream import BitstreamError, build_stream, firmware_frame, mega_ports, read_bits

BAUD = 115200
BOOT_TIMEOUT = 25.0      # s until the start message of the firmware (power-cycle, maybe the socket test)
POLL_MS = 100            # reading all nets takes ~35 ms at 115200 baud
CLOCK_PIN = 9            # only P9 (D12 = OC1B of Timer1) can get a free-running clock
MAX_HZ = 8_000_000       # 16 MHz / 2, prescaler 1, OCR1A = 0
PRESETS = [('1 Hz', 1), ('10 Hz', 10), ('100 Hz', 100), ('1 kHz', 1000), ('10 kHz', 10_000),
           ('100 kHz', 100_000), ('1 MHz', 1_000_000)]
POWER_RE = re.compile(r'VCC_FPGA=\s*(-?[\d.]+) V\s+I(?:_avg)?=\s*(-?[\d.]+) mA')

GREEN, DARK, GRAY, AMBER, RED, BLUE = '#2da44e', '#424a53', '#c4c9cf', '#bf8700', '#cf222e', '#0969da'


# ---------------------------------------------------------------------------------------------- serial link
class Job:
    """One exchange with the firmware: steps of (bytes to send, tokens that end the step, tokens of failure,
    timeout in s). A step without end tokens is over once it is sent. done(ok, last line) runs in the GUI."""
    def __init__(self, steps, done=None, quiet=False, label=''):
        self.steps, self.done, self.quiet, self.label = steps, done, quiet, label


def command(line, ok=('OK',), fail=('ERR',), timeout=5.0, done=None, quiet=False):
    return Job([(line.encode() + b'\n', ok, fail, timeout)], done, quiet, line)


class Link(QObject):
    """The serial port in a thread of its own. Jobs run one after the other, each waits for its reply."""
    line = Signal(str)                    # a line from the firmware (successful replies of quiet jobs left out)
    sent = Signal(str)                    # label of a job that starts (not for quiet jobs)
    state = Signal(str, str)              # connecting / ready / restarted / closed / error, detail
    finished = Signal(object, bool, str)  # job, success, last line or why it failed

    def __init__(self):
        super().__init__()
        self._thread = None
        self._stop = threading.Event()
        self._jobs = queue.Queue()
        self._job = None
        self.ready = False

    @property
    def is_open(self):
        return self._thread is not None

    def open(self, port):
        self.close()
        self._stop.clear()
        self._jobs = queue.Queue()
        self._thread = threading.Thread(target=self._run, args=(port,), daemon=True)
        self._thread.start()

    def close(self):
        if self._thread:
            self._stop.set()
            self._thread.join(3)
            self._thread = None
        self.ready = False

    def submit(self, job):
        if self._thread:
            self._jobs.put(job)

    def idle(self):
        return self.ready and self._job is None and self._jobs.empty()

    # --- worker thread
    def _run(self, port):
        self.state.emit('connecting', port)
        try:
            ser = serial.Serial(port, BAUD, timeout=0.02)       # opening the port resets the Mega
        except (serial.SerialException, OSError) as e:
            self.state.emit('error', str(e))
            return
        self.ready, self._job = False, None
        boot_end = time.monotonic() + BOOT_TIMEOUT
        buf = b''
        try:
            while not self._stop.is_set():
                if not self.ready and time.monotonic() > boot_end:
                    self.ready = True
                    self.state.emit('ready', f'no start message within {BOOT_TIMEOUT:.0f} s, going on anyway')
                if self.ready and self._job is None:
                    self._next(ser)
                chunk = ser.read(ser.in_waiting or 1)
                if chunk:
                    buf += chunk
                    *lines, buf = buf.split(b'\n')
                    for raw in lines:
                        self._handle(ser, raw.decode('ascii', 'replace').rstrip())
                if self._job and time.monotonic() > self._deadline:
                    self._finish(False, 'no reply (timeout)')
        except (serial.SerialException, OSError) as e:
            self.ready = False
            self.state.emit('error', f'serial port: {e}')
        else:
            self.state.emit('closed', port)
        finally:
            self.ready, self._job = False, None
            ser.close()

    def _next(self, ser):
        try:
            self._job = self._jobs.get_nowait()
        except queue.Empty:
            return
        self._step = 0
        if not self._job.quiet:
            self.sent.emit(self._job.label)
        self._send(ser)

    def _send(self, ser):
        data, ok, _fail, timeout = self._job.steps[self._step]
        ser.write(data)
        self._deadline = time.monotonic() + timeout
        if not ok:
            self._advance(ser, '')

    def _advance(self, ser, text):
        self._step += 1
        if self._step < len(self._job.steps):
            self._send(ser)
        else:
            self._finish(True, text)

    def _finish(self, ok, text):
        job, self._job = self._job, None
        self.finished.emit(job, ok, text)

    def _handle(self, ser, text):
        if not text:
            return
        if 'XC2064 pre-flight' in text and self.ready:
            self.state.emit('restarted', '')
        if not self.ready:
            self.line.emit(text)
            if 'Test I/O:' in text or 'NO SHIELD' in text:
                self.ready = True
                self.state.emit('ready', '')
            return
        job = self._job
        if job:
            _data, ok, fail, _timeout = job.steps[self._step]
            if any(t in text for t in fail):
                self.line.emit(text)
                self._finish(False, text)
                return
            if any(t in text for t in ok):
                if not job.quiet:
                    self.line.emit(text)
                self._advance(ser, text)
                return
        self.line.emit(text)


# ---------------------------------------------------------------------------------------------- widgets
class Led(QLabel):
    def __init__(self, tip=''):
        super().__init__()
        self.setFixedSize(18, 18)
        self.setToolTip(tip)
        self.value = 'unset'
        self.set(None)

    def set(self, value):
        if value == self.value:
            return
        self.value = value
        color = {1: GREEN, 0: DARK}.get(value, GRAY)
        self.setStyleSheet(f'background:{color}; border-radius:9px; border:1px solid rgba(31,35,40,0.35);')


class BitButton(QToolButton):
    """Drive state of one FPGA input: 0, 1, z (released) or sw1 (SW1 passed on). Click: 0/1, right click: z."""
    LOOK = {'1': (GREEN, 'white', '1'), '0': (DARK, 'white', '0'), 'z': ('transparent', '#57606a', 'Z'),
            'sw1': (AMBER, 'white', 'SW1')}

    def __init__(self, pin, tip):
        super().__init__()
        self.pin = pin
        self.state = None
        self.setFixedSize(34, 26)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setToolTip(f'{tip}\nclick: Low/High, right click: release (Z)')
        self.set('z')

    def set(self, state):
        if state == self.state:
            return
        self.state = state
        bg, fg, text = self.LOOK[state]
        border = '1px dashed #8c959f' if state == 'z' else '1px solid rgba(31,35,40,0.35)'
        self.setText(text)
        self.setStyleSheet(f'QToolButton {{ background:{bg}; color:{fg}; border:{border}; border-radius:4px;'
                           f' font-weight:bold; }} QToolButton:disabled {{ color:#8c959f; }}')


def vline():
    f = QFrame()
    f.setFrameShape(QFrame.VLine)
    f.setFrameShadow(QFrame.Sunken)
    return f


# ---------------------------------------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self, bitstream=None, port=None):
        super().__init__()
        self.setWindowTitle('XC2064 Mega shield')
        self.settings = QSettings('xc2064', 'shield-gui')
        self.poll_timer = QTimer(self, interval=POLL_MS, timeout=self.poll)
        self.freq_timer = QTimer(self, singleShot=True, interval=300, timeout=self.freq_changed)
        self.mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self.nets = dp.read_nets()
        self.net_by_pin = {n.u1: n for n in self.nets}

        self.link = Link()
        self.link.line.connect(self.on_line)
        self.link.sent.connect(self.on_sent)
        self.link.state.connect(self.on_state)
        self.link.finished.connect(self.on_finished)

        self.ready = False          # firmware answers commands
        self.configured = None      # name of the loaded bitstream, None: the XC2064 is not configured
        self.loading = False
        self.tripped = False
        self.bitstream = self.pcf = self.dir_source = None
        self.ports = []
        self.clock = None           # Port of the clock input
        self.running = False        # free-running clock on P9
        self.sent_hz = 0
        self.cycles = 0
        self.sw1_pin = None
        self.drive = {}             # pin -> 0 / 1 / z / sw1, as sent to the firmware
        self.levels = {}            # pin -> 0 / 1, as last read
        self.poll_busy = False
        self.bit_buttons, self.port_leds, self.port_values, self.value_edits = {}, [], [], []
        self.net_leds = {}

        self._build_ui()
        self.fill_ports(port, explicit=port is not None)
        self.freq.setValue(int(self.settings.value('freq', 1000)))
        self.n_spin.setValue(int(self.settings.value('nsteps', 10)))
        if self.settings.value('geometry'):
            self.restoreGeometry(self.settings.value('geometry'))
        last = bitstream or self.settings.value('bitstream')
        if last and Path(last).is_file():
            self.set_bitstream(last)
        else:
            self.reload_design()

    # --- layout
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)

        bar = QHBoxLayout()
        self.port_box = QComboBox(minimumWidth=280)
        refresh = QToolButton(text='↻', toolTip='Search the serial ports again')
        refresh.clicked.connect(lambda: self.fill_ports())
        self.connect_btn = QPushButton('Connect', toolTip='Opening the port resets the Mega and power-cycles '
                                                          'VCC_FPGA: the XC2064 loses its configuration')
        self.connect_btn.clicked.connect(self.toggle_connection)
        self.status = QLabel()
        self.power_label = QLabel(font=self.mono)
        self.cycle_btn = QPushButton('Power-cycle', toolTip='VCC_FPGA off and on: clears the XC2064 (p)')
        self.off_btn = QPushButton('VCC off', toolTip='Switch VCC_FPGA off (o)')
        self.rearm_btn = QPushButton('Re-arm', toolTip='Re-arm the e-fuse and switch VCC_FPGA on (r)')
        self.cycle_btn.clicked.connect(lambda: self.power('p'))
        self.off_btn.clicked.connect(lambda: self.power('o'))
        self.rearm_btn.clicked.connect(lambda: self.power('r'))
        for w in (QLabel('Port'), self.port_box, refresh, self.connect_btn):
            bar.addWidget(w)
        bar.addSpacing(12)
        bar.addWidget(self.status)
        bar.addStretch()
        for w in (self.power_label, self.cycle_btn, self.off_btn, self.rearm_btn):
            bar.addWidget(w)
        root.addLayout(bar)

        design = QGroupBox('Design')
        g = QGridLayout(design)
        self.bit_edit, self.pcf_edit, self.dir_edit = (QLineEdit(readOnly=True) for _ in range(3))
        rows = [('Bitstream', self.bit_edit, self.browse_bitstream, 'Open a bitstream (Ctrl+O)'),
                ('PCF', self.pcf_edit, self.browse_pcf, 'Pins: found by the name of the bitstream'),
                ('Directions', self.dir_edit, self.browse_dirs, 'yosys JSON of the flow or the Verilog source')]
        for r, (name, edit, browse, tip) in enumerate(rows):
            g.addWidget(QLabel(name), r, 0)
            g.addWidget(edit, r, 1)
            b = QToolButton(text='…', toolTip=tip)
            b.clicked.connect(browse)
            g.addWidget(b, r, 2)
        self.flash_btn = QPushButton('Flash  (F9)', minimumHeight=48, toolTip='Load the bitstream onto the XC2064')
        f = self.flash_btn.font()
        f.setBold(True)
        self.flash_btn.setFont(f)
        self.flash_btn.clicked.connect(self.flash)
        g.addWidget(self.flash_btn, 0, 3, 2, 1)
        self.design_info = QLabel(wordWrap=True)
        g.addWidget(self.design_info, 3, 0, 1, 4)
        g.setColumnStretch(1, 1)
        root.addWidget(design)

        clock = QGroupBox('Clock')
        h = QHBoxLayout(clock)
        self.clock_box = QComboBox(minimumWidth=130, toolTip='The input that gets the clock')
        self.clock_box.currentIndexChanged.connect(self.clock_chosen)
        self.step_btn = QPushButton('Step  (F10)', toolTip='One clock pulse: Low, High, Low')
        self.step_btn.clicked.connect(lambda: self.step(1))
        self.n_spin = QSpinBox(minimum=1, maximum=1_000_000)
        self.n_spin.setGroupSeparatorShown(True)
        self.n_btn = QPushButton('Steps', toolTip='This number of clock pulses (about 10 µs each)')
        self.n_btn.clicked.connect(lambda: self.step(self.n_spin.value()))
        self.run_btn = QPushButton('Free-running  (F5)', checkable=True)
        width = self.run_btn.sizeHint().width()
        self.run_btn.setStyleSheet(f'QPushButton:checked {{ background:{GREEN}; color:white; border:1px solid {GREEN};'
                                   ' border-radius:3px; }')
        self.run_btn.setMinimumWidth(width)
        self.run_btn.toggled.connect(self.run_toggled)
        self.freq = QSpinBox(minimum=1, maximum=MAX_HZ, suffix=' Hz')
        self.freq.setGroupSeparatorShown(True)
        self.freq.valueChanged.connect(lambda _v: self.freq_timer.start())
        self.preset = QComboBox(toolTip='Frequency presets')
        self.preset.addItem('preset')
        for text, hz in PRESETS:
            self.preset.addItem(text, hz)
        self.preset.activated.connect(self.preset_chosen)
        self.freq_actual = QLabel(font=self.mono)
        self.cycle_label = QLabel(font=self.mono)
        reset = QToolButton(text='0', toolTip='Reset the counter of clock pulses')
        reset.clicked.connect(self.reset_cycles)
        for w in (QLabel('Input'), self.clock_box, vline(), self.step_btn, self.n_spin, self.n_btn, vline(),
                  self.run_btn, self.freq, self.preset, self.freq_actual):
            h.addWidget(w)
        h.addStretch()
        h.addWidget(self.cycle_label)
        h.addWidget(reset)
        root.addWidget(clock)

        self.tabs = QTabWidget()
        ports = QWidget()
        ph = QHBoxLayout(ports)
        ins = QGroupBox('Inputs of the FPGA (the Mega drives)')
        iv = QVBoxLayout(ins)
        ih = QHBoxLayout()
        all0 = QPushButton('All 0')
        allz = QPushButton('All Z')
        all0.clicked.connect(lambda: self.set_all('0'))
        allz.clicked.connect(lambda: self.set_all('z'))
        self.sw1_box = QComboBox(toolTip='Pass the push button SW1 on to an input (High while pressed)')
        self.sw1_box.currentIndexChanged.connect(self.sw1_chosen)
        self.bulk_buttons = (all0, allz)
        for w in (all0, allz):
            ih.addWidget(w)
        ih.addStretch()
        ih.addWidget(QLabel('SW1 →'))
        ih.addWidget(self.sw1_box)
        iv.addLayout(ih)
        self.inputs_holder = QVBoxLayout()
        iv.addLayout(self.inputs_holder)
        iv.addStretch()
        outs = QGroupBox('Outputs of the FPGA (the Mega reads)')
        ov = QVBoxLayout(outs)
        self.outputs_holder = QVBoxLayout()
        ov.addLayout(self.outputs_holder)
        ov.addStretch()
        ph.addWidget(ins, 1)
        ph.addWidget(outs, 1)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(ports)
        self.tabs.addTab(scroll, 'Design ports')
        self.tabs.addTab(self._nets_tab(), 'All nets')

        logbox = QWidget()
        lv = QVBoxLayout(logbox)
        lv.setContentsMargins(0, 0, 0, 0)
        self.log_view = QPlainTextEdit(readOnly=True, font=self.mono)
        self.log_view.setMaximumBlockCount(5000)
        lv.addWidget(self.log_view)
        rh = QHBoxLayout()
        self.raw = QLineEdit(font=self.mono, placeholderText='firmware command, e.g. g, c, w P46 1, m')
        self.raw.setToolTip('Sent as typed. The GUI does not follow pins changed this way.')
        self.raw.returnPressed.connect(self.send_raw)
        self.raw_btn = QPushButton('Send')
        self.raw_btn.clicked.connect(self.send_raw)
        rh.addWidget(self.raw)
        rh.addWidget(self.raw_btn)
        lv.addLayout(rh)

        split = QSplitter(Qt.Vertical)
        split.addWidget(self.tabs)
        split.addWidget(logbox)
        split.setSizes([420, 200])
        root.addWidget(split, 1)
        self.setCentralWidget(central)
        self.resize(1100, 820)

        QShortcut(QKeySequence('Ctrl+O'), self, self.browse_bitstream)
        QShortcut(QKeySequence('F9'), self, self.flash)
        QShortcut(QKeySequence('F10'), self, lambda: self.step(1))
        QShortcut(QKeySequence('F5'), self, lambda: self.run_btn.isEnabled() and self.run_btn.toggle())

    def _nets_tab(self):
        w = QWidget()
        g = QGridLayout(w)
        for k, net in enumerate(sorted(self.nets, key=lambda n: n.u1)):
            led = Led(f'U1.{net.u1} = Mega {net.mega}')
            self.net_leds[net.u1] = led
            text = net.name if net.name.startswith(f'P{net.u1}') else f'{net.name} (P{net.u1})'
            label = QLabel(text, toolTip=f'U1.{net.u1} = Mega {net.mega}')
            r, c = divmod(k, 8)
            g.addWidget(led, r, 2 * c)
            g.addWidget(label, r, 2 * c + 1)
        g.setRowStretch(g.rowCount(), 1)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(w)
        return scroll

    # --- serial port
    def fill_ports(self, prefer=None, explicit=False):
        """Megas first; keeps the chosen or last used port if it is still there."""
        prefer = prefer or self.port_box.currentData() or self.settings.value('port')
        megas = set(mega_ports())
        self.port_box.clear()
        for p in sorted(list_ports.comports(), key=lambda p: (p.device not in megas, p.device)):
            self.port_box.addItem(f'{p.device}  {"Arduino Mega" if p.device in megas else p.description}', p.device)
        if explicit and self.port_box.findData(prefer) < 0:
            self.port_box.addItem(prefer, prefer)
        if prefer and self.port_box.findData(prefer) >= 0:
            self.port_box.setCurrentIndex(self.port_box.findData(prefer))

    def toggle_connection(self):
        if self.link.is_open:
            self.disconnect_link()
            return
        port = self.port_box.currentData()
        if not port:
            QMessageBox.information(self, 'Port', 'No serial port found. Is the Mega plugged in?')
            return
        self.settings.setValue('port', port)
        self.poll_busy = False
        self.tripped = False
        self.set_configured(None)
        self.link.open(port)
        self.update_all()

    def disconnect_link(self):
        self.poll_timer.stop()
        self.link.close()
        self.ready = False
        self.poll_busy = False
        self.loading = False
        self.set_configured(None)
        self.note('disconnected')
        self.update_all()

    def on_state(self, state, detail):
        if state == 'connecting':
            self.note(f'opening {detail}: the Mega restarts and power-cycles VCC_FPGA')
        elif state == 'ready':
            self.ready = True
            if detail:
                self.note(detail)
            self.poll_timer.start()
        elif state == 'restarted':
            self.note('the Mega restarted: VCC_FPGA was power-cycled, the XC2064 is not configured')
            self.set_configured(None)
        elif state == 'error':                     # 'closed' only follows a Disconnect, handled there
            self.note(detail, RED)
            QMessageBox.warning(self, 'Serial port', detail)
            self.poll_timer.stop()
            self.link.close()
            self.ready = self.loading = False
            self.set_configured(None)
        self.update_all()

    def on_sent(self, label):
        self.log(f'> {label}', BLUE)

    def on_finished(self, job, ok, text):
        if not ok and not job.quiet and 'timeout' in text:
            self.note(f'{job.label}: {text}', RED)
        if job.done:
            job.done(ok, text)

    def on_line(self, text):
        bad = re.search(r'\bERR\b|FAIL|!!!', text)
        self.log(text, RED if bad else None)
        m = POWER_RE.search(text)
        if m:
            self.power_label.setText(f'VCC_FPGA {float(m.group(1)):.3f} V   {float(m.group(2)):6.2f} mA')
        if 'E-FUSE TRIPPED' in text:
            self.tripped = True
            self.set_configured(None)
        elif text == 'VCC_FPGA off' or (text.startswith('[power] VCC_FPGA off') and not self.loading):
            self.set_configured(None)
        if text == 'VCC_FPGA off':
            self.power_label.setText('VCC_FPGA off')
        self.update_all()

    # --- log
    def log(self, text, color=None):
        style = 'white-space:pre;' + (f' color:{color};' if color else '')
        self.log_view.appendHtml(f'<span style="{style}">{html.escape(text)}</span>')

    def note(self, text, color='#6e7781'):
        self.log(f'# {text}', color)

    def send_raw(self):
        text = self.raw.text().strip()
        if not text or not self.ready:
            return
        if text[0].lower() == 'b':
            QMessageBox.information(self, 'Command', 'Loading needs the data right after b: use Flash.')
            return
        self.raw.clear()
        self.link.submit(Job([(text.encode() + b'\n', (), (), 0.0)], label=text))

    # --- design
    def shown(self, path):
        if not path:
            return ''
        try:
            return str(Path(path).relative_to(dp.REPO.parents[1]))
        except ValueError:
            return str(path)

    def pin_text(self, pin):
        net = self.net_by_pin.get(pin)
        return f'P{pin} = Mega {net.mega}' if net else f'P{pin} (not reachable from the Mega)'

    def start_dir(self, path=None):
        if path:
            return str(Path(path).parent)
        last = self.settings.value('dir')
        return last if last and Path(last).is_dir() else str(dp.FAT_BUILD if dp.FAT_BUILD.is_dir() else dp.REPO)

    def browse_bitstream(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Bitstream', self.start_dir(self.bitstream),
                                              'Bitstreams (*.rbt *.bit);;All files (*)')
        if path:
            self.set_bitstream(path)

    def browse_pcf(self):
        path, _ = QFileDialog.getOpenFileName(self, 'PCF', self.start_dir(self.pcf or self.bitstream),
                                              'Pin constraints (*.pcf);;All files (*)')
        if path:
            self.pcf = Path(path).resolve()
            self.dir_source = dp.find_direction_source(self.bitstream, self.pcf)
            self.reload_design()

    def browse_dirs(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Directions', self.start_dir(self.dir_source or self.pcf),
                                              'yosys JSON or Verilog (*.json *.v *.sv);;All files (*)')
        if path:
            self.dir_source = Path(path).resolve()
            self.reload_design()

    def set_bitstream(self, path):
        self.bitstream = Path(path).resolve()
        self.settings.setValue('bitstream', str(self.bitstream))
        self.settings.setValue('dir', str(self.bitstream.parent))
        self.pcf, self.dir_source = dp.find_design(self.bitstream)
        self.reload_design()

    def reload_design(self):
        error = None
        self.ports = []
        if self.pcf:
            try:
                self.ports = dp.load_design(self.pcf, self.dir_source)
            except (OSError, ValueError, KeyError, json.JSONDecodeError) as e:
                error = str(e)
        old = self.clock.name if self.clock else None
        singles = [p for p in self.ports if p.direction == 'input' and not p.is_bus]
        self.clock = next((p for p in singles if p.name == old), None) or dp.guess_clock(self.ports)
        if self.running and (not self.clock or self.clock.bits[None] != CLOCK_PIN):
            self.run_btn.setChecked(False)

        self.bit_edit.setText(self.shown(self.bitstream))
        self.pcf_edit.setText(self.shown(self.pcf))
        self.dir_edit.setText(self.shown(self.dir_source))
        self.clock_box.blockSignals(True)
        self.clock_box.clear()
        self.clock_box.addItem('(none)')
        for p in singles:
            self.clock_box.addItem(f'{p.name}  P{p.bits[None]}', p.name)
        self.clock_box.setCurrentIndex(max(0, self.clock_box.findData(self.clock.name)) if self.clock else 0)
        self.clock_box.blockSignals(False)
        self.build_port_rows()
        self.design_info.setText(self.describe(error))
        self.update_all()

    def describe(self, error):
        if error:
            return f'<span style="color:{RED}">{html.escape(error)}</span>'
        if not self.bitstream:
            return 'Open a bitstream (.rbt or .bit). Its PCF and directions are looked up by its name.'
        if not self.pcf:
            return (f'<span style="color:{AMBER}">No PCF found for {html.escape(self.bitstream.name)}.</span> '
                    'Choose one, or use the tab "All nets".')
        count = lambda d: sum(p.direction == d for p in self.ports)
        parts = [f'{len(self.ports)} ports: {count("input")} in, {count("output")} out'
                 + (f', {count("inout")} inout' if count('inout') else '')]
        if self.clock:
            pin = self.clock.bits[None]
            parts.append(f'clock {self.clock.name} on P{pin}'
                         + ('' if pin == CLOCK_PIN else ' (steps only: a free-running clock needs P9)'))
        unknown = [p.name for p in self.ports if p.direction == '?']
        if unknown:
            why = 'no direction source' if not self.dir_source else 'not in the direction source'
            parts.append(f'<span style="color:{AMBER}">{why}, read only: {html.escape(", ".join(unknown))}</span>')
        far = [f'P{pin}' for p in self.ports for pin in p.bits.values() if pin not in self.net_by_pin]
        if far:
            parts.append(f'<span style="color:{AMBER}">not reachable from the Mega: {", ".join(far)}</span>')
        return ' · '.join(parts)

    def build_port_rows(self):
        self.bit_buttons, self.port_leds, self.port_values, self.value_edits = {}, [], [], []
        ins, outs = QWidget(), QWidget()
        gi, go = QGridLayout(ins), QGridLayout(outs)
        for g in (gi, go):
            g.setContentsMargins(0, 0, 0, 0)
            g.setColumnStretch(3, 1)
        for port in self.ports:
            if port is self.clock:
                continue
            tip = '\n'.join(f'{port.bit_name(i)}: {self.pin_text(pin)}' for i, pin in port.msb_first())
            if port.direction in ('input', 'inout'):
                r = gi.rowCount()
                gi.addWidget(QLabel(port.label(), toolTip=tip), r, 0)
                gi.addWidget(self._bits(port, True), r, 1)
                if port.is_bus:
                    edit = QLineEdit(font=self.mono, placeholderText='value',
                                     toolTip='Number (decimal, 0x.., 0b..) or z; Enter sets all bits')
                    edit.setFixedWidth(90)
                    edit.returnPressed.connect(lambda p=port, e=edit: self.set_bus(p, e))
                    gi.addWidget(edit, r, 2)
                    self.value_edits.append(edit)
            if port.direction in ('output', 'inout', '?'):
                r = go.rowCount()
                go.addWidget(QLabel(port.label() + ('  (?)' if port.direction == '?' else ''), toolTip=tip), r, 0)
                go.addWidget(self._bits(port, False), r, 1)
                if port.is_bus:
                    value = QLabel('–', font=self.mono)
                    go.addWidget(value, r, 2)
                    self.port_values.append((port, value))
        for g in (gi, go):
            g.setRowStretch(g.rowCount(), 1)
        self._replace(self.inputs_holder, ins)
        self._replace(self.outputs_holder, outs)
        self.sw1_box.blockSignals(True)
        self.sw1_box.clear()
        self.sw1_box.addItem('off')
        for p in self.ports:
            if p.direction == 'input' and not p.is_bus and p is not self.clock and p.bits[None] in self.net_by_pin:
                self.sw1_box.addItem(p.name, p.bits[None])
        self.sw1_box.setCurrentIndex(max(0, self.sw1_box.findData(self.sw1_pin)) if self.sw1_pin else 0)
        self.sw1_box.blockSignals(False)
        self.show_levels()

    def _bits(self, port, buttons):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(3)
        lsb = min(i for i in port.bits) if port.is_bus else 0
        for k, (index, pin) in enumerate(port.msb_first()):
            if k and port.is_bus and (index - lsb + 1) % 4 == 0:
                h.addSpacing(8)
            tip = f'{port.bit_name(index)}: {self.pin_text(pin)}'
            if buttons:
                b = BitButton(pin, tip)
                b.set(self.drive.get(pin, 'z'))
                b.clicked.connect(lambda _=False, b=b: self.set_drive(b.pin, '0' if b.state == '1' else '1'))
                b.customContextMenuRequested.connect(lambda _pos, b=b: self.set_drive(b.pin, 'z'))
                self.bit_buttons[pin] = b
                h.addWidget(b)
            else:
                led = Led(tip)
                self.port_leds.append((pin, led))
                h.addWidget(led)
        h.addStretch()
        return w

    @staticmethod
    def _replace(layout, widget):
        while layout.count():
            old = layout.takeAt(0).widget()
            if old:
                old.hide()                         # deleteLater only acts once the event loop runs again
                old.setParent(None)
                old.deleteLater()
        layout.addWidget(widget)

    # --- loading and power
    def flash(self):
        if not self.ready or self.loading:
            self.statusBar().showMessage('Connect to the Mega first' if not self.ready else 'Still loading', 4000)
            return
        if not self.bitstream:
            self.browse_bitstream()
            return
        try:
            data, length, programmed = build_stream(read_bits(str(self.bitstream)))
        except (BitstreamError, OSError) as e:
            QMessageBox.warning(self, 'Bitstream', f'{self.bitstream.name}: {e}')
            return
        self.reload_design()                       # the PCF may have changed since it was read
        name = self.bitstream.name
        self.note(f'{name}: length count {length}, 160 frames, {programmed} programmed bits, {len(data)} bytes')
        self.loading = True
        self.set_configured(None)
        self.link.submit(Job([(b'b', ('[load] send',), ('LOAD FAILED',), 5.0),
                              (firmware_frame(data), ('LOAD OK',), ('LOAD FAILED',), 40.0)],
                             done=lambda ok, text: self.flashed(name, ok, text), label=f'b   ({name})'))
        self.update_all()

    def flashed(self, name, ok, text):
        self.loading = False
        self.set_configured(name if ok else None)
        if not ok:
            self.statusBar().showMessage(f'{name}: {text}', 10000)

    def power(self, cmd):
        if not self.ready:
            return
        if cmd == 'r':
            self.tripped = False
        self.set_configured(None)
        done_token = ('VCC_FPGA off',) if cmd == 'o' else ('on:  VCC_FPGA',)
        label = {'p': 'p   (power-cycle)', 'o': 'o   (VCC_FPGA off)', 'r': 'r   (re-arm, power on)'}[cmd]
        self.link.submit(Job([(cmd.encode(), done_token, (), 10.0)], label=label))

    def set_configured(self, name):
        """New state of the XC2064. Each change goes with a power-cycle or a load, after which the firmware has
        released all nets and stopped the clock."""
        self.configured = name
        self.drive = {}
        self.sw1_pin = None
        self.sw1_box.blockSignals(True)
        self.sw1_box.setCurrentIndex(0)
        self.sw1_box.blockSignals(False)
        for b in self.bit_buttons.values():
            b.set('z')
        if self.running:
            self.running = False
            self.run_btn.blockSignals(True)
            self.run_btn.setChecked(False)
            self.run_btn.blockSignals(False)
        self.freq_actual.clear()
        self.cycles = 0
        self.update_all()

    # --- inputs
    def can_drive(self):
        return self.ready and self.configured is not None and not self.tripped and not self.loading

    def set_drive(self, pin, state):
        if not self.can_drive() or pin == self.sw1_pin or pin not in self.net_by_pin:
            return
        self.drive[pin] = state
        if pin in self.bit_buttons:
            self.bit_buttons[pin].set(state)
        self.link.submit(command(f'w P{pin} {state}', done=lambda ok, text: ok or self.failed(f'P{pin}', text)))

    def set_bus(self, port, edit):
        text = edit.text().strip().lower()
        try:
            value = None if text == 'z' else int(text, 0)
        except ValueError:
            self.statusBar().showMessage(f'{port.name}: {text!r} is not a number', 5000)
            return
        if value is not None and not 0 <= value < 1 << port.width:
            self.statusBar().showMessage(f'{port.name}: {value} does not fit into {port.width} bits', 5000)
            return
        lsb = min(port.bits)
        for index, pin in port.bits.items():
            self.set_drive(pin, 'z' if value is None else str(value >> (index - lsb) & 1))

    def set_all(self, state):
        for pin in list(self.bit_buttons):
            if pin != self.sw1_pin:
                self.set_drive(pin, state)

    def sw1_chosen(self, index):
        old, new = self.sw1_pin, self.sw1_box.itemData(index)
        if not self.can_drive():
            return
        self.sw1_pin = new
        self.link.submit(command(f't P{new}' if new else 't', done=lambda ok, text: ok or self.failed('SW1', text)))
        if new:
            self.drive[new] = 'sw1'
            self.bit_buttons[new].set('sw1')
        if old:                                    # the firmware leaves the old net driven: make it a clear Low
            self.set_drive(old, '0')
        self.update_all()

    def failed(self, what, text):
        self.statusBar().showMessage(f'{what}: {text}', 8000)

    # --- clock
    def clock_chosen(self, index):
        name = self.clock_box.itemData(index)
        if self.running:
            self.run_btn.setChecked(False)
        self.clock = next((p for p in self.ports if p.name == name), None)
        if self.clock and self.clock.bits[None] == self.sw1_pin:
            self.sw1_box.setCurrentIndex(0)
        self.build_port_rows()
        self.design_info.setText(self.describe(None))
        self.update_all()

    def clock_pin(self):
        return self.clock.bits[None] if self.clock else None

    def step(self, n):
        if not self.can_drive() or not self.clock or self.clock_pin() not in self.net_by_pin:
            return
        if self.running:
            self.run_btn.setChecked(False)
        pin = self.clock_pin()
        self.drive[pin] = '0'
        self.link.submit(command(f'n P{pin} {n}', timeout=5 + n * 3e-5, quiet=n == 1,
                                 done=lambda ok, text: self.stepped(n, ok, text)))

    def stepped(self, n, ok, text):
        if ok:
            self.cycles += n
            self.update_cycles()
        else:
            self.failed('clock', text)

    def reset_cycles(self):
        self.cycles = 0
        self.update_cycles()

    def run_toggled(self, on):
        if on and not (self.can_drive() and self.clock_pin() == CLOCK_PIN):
            self.run_btn.blockSignals(True)
            self.run_btn.setChecked(False)
            self.run_btn.blockSignals(False)
            return
        self.running = on
        self.sent_hz = self.freq.value() if on else 0
        if self.ready:
            self.link.submit(command(f'k {self.sent_hz}', done=self.clock_set))
        if not on:
            self.drive[CLOCK_PIN] = 'z'            # Timer1 off: the firmware releases P9
            self.freq_actual.clear()
        self.settings.setValue('freq', self.freq.value())
        self.update_all()

    def clock_set(self, ok, text):
        m = re.search(r'clock on P9: ([\d.]+) Hz', text)
        if m:
            hz = float(m.group(1))
            self.freq_actual.setText(f'= {hz:,.1f} Hz' if hz != round(hz) else f'= {hz:,.0f} Hz')
        elif ok:
            self.freq_actual.clear()
        else:
            self.failed('clock', text)
            self.run_btn.blockSignals(True)
            self.run_btn.setChecked(False)
            self.run_btn.blockSignals(False)
            self.running = False
            self.update_all()

    def freq_changed(self):
        self.settings.setValue('freq', self.freq.value())
        if self.running and self.can_drive() and self.freq.value() != self.sent_hz:
            self.sent_hz = self.freq.value()
            self.link.submit(command(f'k {self.sent_hz}', done=self.clock_set))

    def preset_chosen(self, index):
        hz = self.preset.itemData(index)
        if hz:
            self.freq.setValue(hz)
        self.preset.setCurrentIndex(0)

    def update_cycles(self):
        self.cycle_label.setText(f'pulses: {self.cycles:,}' + ('  + free-running' if self.running else ''))

    # --- reading
    def poll(self):
        if self.poll_busy or not self.link.idle():
            return
        self.poll_busy = True
        self.link.submit(command('g', ok=('NETS',), quiet=True, done=self.polled))

    def polled(self, ok, text):
        self.poll_busy = False
        if ok:
            self.levels = {int(p): int(v) for p, v in re.findall(r'P(\d+)=([01])', text)}
            self.show_levels()

    def show_levels(self):
        for pin, led in self.port_leds:
            led.set(self.levels.get(pin))
        for pin, led in self.net_leds.items():
            led.set(self.levels.get(pin))
        for port, label in self.port_values:
            bits = [self.levels.get(pin) for pin in port.bits.values()]
            if None in bits:
                label.setText('–')
                continue
            lsb = min(port.bits)
            v = sum(self.levels[pin] << (i - lsb) for i, pin in port.bits.items())
            label.setText(f'0x{v:0{(port.width + 3) // 4}X}  {v:>{len(str((1 << port.width) - 1))}}')

    # --- state of the widgets
    def update_all(self):
        connected = self.link.is_open
        drive = self.can_drive()
        self.port_box.setEnabled(not connected)
        self.connect_btn.setText('Disconnect' if connected else 'Connect')
        self.flash_btn.setEnabled(self.ready and not self.loading and self.bitstream is not None)
        for b in (self.cycle_btn, self.off_btn, self.rearm_btn, self.raw_btn, self.raw):
            b.setEnabled(self.ready and not self.loading)
        for b in self.bit_buttons.values():
            b.setEnabled(drive and b.pin != self.sw1_pin and b.pin in self.net_by_pin)
        for w in (*self.value_edits, *self.bulk_buttons):
            w.setEnabled(drive)
        self.sw1_box.setEnabled(drive and self.sw1_box.count() > 1)
        can_clock = drive and self.clock is not None and self.clock_pin() in self.net_by_pin
        for w in (self.step_btn, self.n_btn, self.n_spin):
            w.setEnabled(can_clock)
        self.run_btn.setEnabled(can_clock and self.clock_pin() == CLOCK_PIN)
        self.run_btn.setToolTip('Free-running clock from Timer1, only on P9 (D12)')
        self.clock_box.setEnabled(not self.running)
        self.update_cycles()

        if not connected:
            text, color = 'not connected', GRAY
        elif not self.ready:
            text, color = 'connecting: the Mega restarts', AMBER
        elif self.tripped:
            text, color = 'e-fuse tripped: Re-arm switches VCC_FPGA on again', RED
        elif self.loading:
            text, color = 'loading the bitstream', AMBER
        elif self.configured:
            text, color = f'configured: {self.configured}', GREEN
        else:
            text, color = 'ready, the XC2064 is not configured', BLUE
        self.status.setText(f'<span style="color:{color}; font-size:16px">●</span> {html.escape(text)}')

    def closeEvent(self, event):
        self.settings.setValue('geometry', self.saveGeometry())
        self.settings.setValue('nsteps', self.n_spin.value())
        self.poll_timer.stop()
        self.link.close()
        super().closeEvent(event)


def main():
    ap = argparse.ArgumentParser(description='Load bitstreams onto the XC2064 on the Mega shield and work with them')
    ap.add_argument('bitstream', nargs='?', help='.rbt or .bit (default: the last one)')
    ap.add_argument('--port', help='serial port of the Mega (default: the last one or the first Mega found)')
    args = ap.parse_args()
    app = QApplication(sys.argv[:1])
    app.setStyle('Fusion')
    w = MainWindow(args.bitstream, args.port)
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
