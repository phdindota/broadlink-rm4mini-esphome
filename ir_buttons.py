#!/usr/bin/env python3
"""Turn an ESPHome IR capture into ready-to-paste ESPHome button YAML.

Decodes every captured Pronto frame (repairing ones whose 9ms leader mark was
clipped), groups them by the address/command they carry, orders the groups by
when each was first seen, and pairs them with the button names you supply.

    python3 ir_buttons.py session2.log
    python3 ir_buttons.py session2.log "Power,Volume Up,Volume Down,Mute"

With no names it just reports what it found, so you can check the count first.
"""
import re
import sys
from collections import OrderedDict

logfile = sys.argv[1]
names = [n.strip() for n in sys.argv[2].split(",")] if len(sys.argv) > 2 else []

lines = open(logfile, errors="replace").read().splitlines()
TS = re.compile(r"\[(\d\d:\d\d:\d\d)\]")


def parse(logfile_lines):
    out, i = [], 0
    while i < len(logfile_lines):
        if "Received Pronto" in logfile_lines[i]:
            m = TS.search(logfile_lines[i])
            ts = m.group(1) if m else "?"
            parts, j = [], i + 1
            while j < len(logfile_lines) and "remote.pronto:233" in logfile_lines[j]:
                parts.append(logfile_lines[j].split("]: ", 1)[-1].strip())
                j += 1
            out.append((ts, " ".join(parts).split()))
            i = j
            continue
        i += 1
    return out


def decode(words):
    if len(words) < 8:
        return None
    body = words[4:]
    # Clipped leader: frame starts on the 4.5ms leader space. Restore the mark.
    if body and 0x00A0 <= int(body[0], 16) <= 0x00B5:
        body = ["015C"] + body
    v = [int(x, 16) for x in body]
    pairs = [(v[k], v[k + 1]) for k in range(0, len(v) - 1, 2)]
    if not pairs:
        return None
    lm, ls = pairs[0]
    if not (0x0140 <= lm <= 0x0175 and 0x0090 <= ls <= 0x00C0):
        return None  # not a data frame (repeat frame, or noise)
    bits = [1 if s > 0x30 else 0 for _, s in pairs[1:33]]
    if len(bits) < 32:
        return None
    b = lambda x: sum(val << n for n, val in enumerate(x))
    a0, a1, c0, c1 = b(bits[0:8]), b(bits[8:16]), b(bits[16:24]), b(bits[24:32])
    if (c0 ^ c1) != 0xFF:
        return None
    ext = (a0 ^ a1) != 0xFF
    return ((a1 << 8) | a0 if ext else a0, c0, ext)


groups = OrderedDict()
for ts, words in parse(lines):
    d = decode(words)
    if d:
        groups.setdefault(d, []).append(ts)

# A real button press produces several identical decodes (you press each one
# 3x). Ambient IR noise can occasionally fake a checksum-valid frame, but never
# the same one repeatedly -- so anything seen only once is treated as suspect
# and kept out of the numbered list, where it would shift every later name.
MIN_CONFIRM = 2
confirmed = OrderedDict((k, v) for k, v in groups.items() if len(v) >= MIN_CONFIRM)
suspect = OrderedDict((k, v) for k, v in groups.items() if len(v) < MIN_CONFIRM)

print(f"=== {len(confirmed)} confirmed button(s), in the order first pressed ===\n")
for n, ((addr, cmd, ext), times) in enumerate(confirmed.items(), 1):
    astr = f"0x{addr:04X}" if ext else f"0x{addr:02X}"
    label = names[n - 1] if n <= len(names) else f"(unnamed {n})"
    print(f"{n:>2}. {label:<20} addr={astr} cmd=0x{cmd:02X}  {len(times)}x  [{times[0]}]")

if suspect:
    print(f"\n--- {len(suspect)} seen only once (likely noise; excluded) ---")
    for (addr, cmd, ext), times in suspect.items():
        astr = f"0x{addr:04X}" if ext else f"0x{addr:02X}"
        print(f"    addr={astr} cmd=0x{cmd:02X} at {times[0]}")

if names and len(names) != len(confirmed):
    print(f"\n!! {len(names)} names given but {len(confirmed)} confirmed — "
          f"check the pairing before using the YAML below.")

if names and confirmed:
    print("\n\n# ---- paste into rm4mini.yaml under `button:` ----")
    for n, ((addr, cmd, ext), times) in enumerate(confirmed.items(), 1):
        if n > len(names):
            break
        astr = f"0x{addr:04X}" if ext else f"0x{addr:02X}"
        fn = "ir_send_nec_ext" if ext else "ir_send_nec"
        print(f"""  - platform: template
    name: "{names[n - 1]}"
    on_press:
      - lambda: '{fn}({astr}, 0x{cmd:02X});'""")
