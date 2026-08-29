#!/usr/bin/env python3
"""Extract usable IR codes from an ESPHome log capture of the RM4 mini.

The RM4 mini's receiver picks up a lot of ambient infrared, which shows up as
one- or two-burst Pronto fragments. Real remote codes are far longer. This
reassembles multi-line Pronto dumps, discards the noise, and de-duplicates
what's left so each button appears once.

    python3 ir_capture.py <logfile> [min_bursts]

Paste the printed Pronto string straight into ir_send_raw_pronto().
"""
import re
import sys
from collections import OrderedDict

logfile = sys.argv[1]
MIN_BURSTS = int(sys.argv[2]) if len(sys.argv) > 2 else 10

lines = open(logfile, errors="replace").read().splitlines()

TS = re.compile(r"\[(\d\d:\d\d:\d\d)\]")
codes = OrderedDict()  # pronto string -> [count, first_ts, bursts]
noise = 0
others = []

i = 0
while i < len(lines):
    line = lines[i]

    # Non-Pronto protocol decodes (NEC, Sony, Samsung, ...) are single-line.
    m = re.search(r"remote\.(\w+):\d+\]: Received (\w+): (.+)", line)
    if m and m.group(1) != "pronto":
        others.append((TS.search(line).group(1) if TS.search(line) else "?", m.group(2), m.group(3).strip()))
        i += 1
        continue

    if "Received Pronto" in line:
        ts = TS.search(line).group(1) if TS.search(line) else "?"
        parts = []
        j = i + 1
        while j < len(lines) and "remote.pronto:233" in lines[j]:
            parts.append(lines[j].split("]: ", 1)[-1].strip())
            j += 1
        words = " ".join(parts).split()
        i = j
        if len(words) < 4:
            continue
        try:
            bursts = int(words[2], 16) + int(words[3], 16)
        except ValueError:
            continue
        if bursts < MIN_BURSTS:
            noise += 1
            continue
        key = " ".join(words)
        if key in codes:
            codes[key][0] += 1
        else:
            codes[key] = [1, ts, bursts]
        continue

    i += 1

print(f"=== {len(codes)} distinct code(s); discarded {noise} noise fragment(s) "
      f"(<{MIN_BURSTS} bursts) ===\n")

for n, (code, (count, ts, bursts)) in enumerate(codes.items(), 1):
    words = code.split()
    carrier = int(words[1], 16)
    khz = 1_000_000 / (carrier * 0.241246) / 1000 if carrier else 0
    print(f"--- code {n} --- first seen {ts}, seen {count}x, "
          f"{bursts} burst pairs, ~{khz:.0f} kHz")
    # NEC leader is ~9ms/4.5ms => 0x015C 0x00AB at 38kHz
    if len(words) > 5 and words[4].upper() in ("015C", "015B", "015D"):
        print("    (looks like an NEC-family frame)")
    print(f"    {code}\n")

if others:
    print("=== decoded by a protocol dumper (easiest to reuse) ===")
    for ts, proto, data in others:
        print(f"  [{ts}] {proto}: {data}")
