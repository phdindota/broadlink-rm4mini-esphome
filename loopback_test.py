#!/usr/bin/env python3
"""Loopback-test a USB-UART adapter before wiring it to the RM4 mini.

Short the adapter's TX and RX wires together (nothing else connected, and
NOTHING connected to the RM4 mini). Anything sent must come straight back.

    python3 loopback_test.py            # auto-detect the port
    python3 loopback_test.py /dev/ttyACM0

Passing this proves the port opens, the driver works, you have permission,
and TX/RX are the wires you think they are. It does NOT prove logic level --
measure that with a multimeter separately.
"""
import sys
import serial
from serial.tools import list_ports


def discover():
    """List candidate serial ports, most-likely-adapter first."""
    ports = [p for p in list_ports.comports() if p.device.startswith(("/dev/ttyUSB", "/dev/ttyACM"))]
    # A Debug Probe / USB-serial adapter has a USB VID:PID; built-in
    # motherboard serial ports do not.
    return sorted(ports, key=lambda p: p.vid is None)


if len(sys.argv) > 1:
    port = sys.argv[1]
else:
    found = discover()
    if not found:
        print("FAIL: no /dev/ttyUSB* or /dev/ttyACM* ports found.")
        print("  -> Is the adapter plugged in? Check with: ls -l /dev/serial/by-id/")
        sys.exit(1)
    for p in found:
        print(f"  found {p.device}  {p.description}")
    port = found[0].device
    print(f"Using {port} (pass a port explicitly to override)\n")

BAUD = 115200  # what ltchiptool uses for ambz2

payload = b"RM4MINI-LOOPBACK-0123456789"

try:
    s = serial.Serial(port, BAUD, timeout=2)
except serial.SerialException as e:
    print(f"FAIL: could not open {port}\n  {e}")
    if "Permission denied" in str(e):
        print("\n  -> You are not in the 'dialout' group. Run:")
        print("       sudo usermod -aG dialout $USER")
        print("     then log out and back in (or run: newgrp dialout).")
    sys.exit(1)

with s:
    s.reset_input_buffer()
    s.write(payload)
    s.flush()
    echoed = s.read(len(payload))

if echoed == payload:
    print(f"PASS: {port} echoed all {len(payload)} bytes at {BAUD} baud.")
    print("Adapter works and TX/RX are correctly identified.")
elif not echoed:
    print(f"FAIL: {port} opened but nothing came back.")
    print("  -> TX and RX are not actually shorted, or you have the wrong pins,")
    print("     or the jumper shorting them is not making contact.")
    sys.exit(1)
else:
    print(f"FAIL: garbled echo ({echoed!r}).")
    print("  -> Usually a baud-rate or grounding problem.")
    sys.exit(1)
