#!/usr/bin/env python3
"""Decode a captured Pronto hex string into NEC address/command where possible.

Tells you whether a code can be sent with the compact ir_send_nec(addr, cmd)
or whether it needs the full ir_send_raw_pronto() string.

    python3 ir_decode.py "0000 006D 0022 0000 015C 00AB ..."
"""
import sys

s = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
w = [int(x, 16) for x in s.split()]

carrier = w[1]
unit_us = carrier * 0.241246  # Pronto time unit
once, repeat = w[2], w[3]
pairs = [(w[i] * unit_us, w[i + 1] * unit_us) for i in range(4, len(w) - 1, 2)]

print(f"carrier   : {1000/unit_us:.1f} kHz  (Pronto word 0x{carrier:04X})")
print(f"burst pairs: {once} once + {repeat} repeat, {len(pairs)} parsed")

if not pairs:
    sys.exit("no burst pairs")

lead_m, lead_s = pairs[0]
print(f"leader    : {lead_m:.0f}us mark / {lead_s:.0f}us space")

is_nec = 8000 < lead_m < 10000 and 3800 < lead_s < 5200
is_rpt = 8000 < lead_m < 10000 and 1900 < lead_s < 2600
if is_rpt:
    print("\n=> NEC REPEAT frame (button held). No payload; ignore for capture.")
    sys.exit(0)
if not is_nec:
    sys.exit("\n=> Not an NEC-family leader. Use ir_send_raw_pronto() with the full string.")

bits = []
for mark, space in pairs[1:33]:
    bits.append(1 if space > 1100 else 0)

if len(bits) < 32:
    sys.exit(f"\n=> only {len(bits)} data bits; frame truncated. Use Pronto.")


def lsb_byte(b):
    return sum(v << i for i, v in enumerate(b))


a0, a1 = lsb_byte(bits[0:8]), lsb_byte(bits[8:16])
c0, c1 = lsb_byte(bits[16:24]), lsb_byte(bits[24:32])

print(f"\nbytes     : addr=0x{a0:02X} addr~=0x{a1:02X}  cmd=0x{c0:02X} cmd~=0x{c1:02X}")
cmd_ok = (c0 ^ c1) == 0xFF
addr_ok = (a0 ^ a1) == 0xFF
print(f"command checksum: {'OK' if cmd_ok else 'FAILED'}")
print(f"address checksum: {'OK (standard NEC)' if addr_ok else 'not complementary -> EXTENDED NEC'}")

if not cmd_ok:
    print("\n=> command checksum failed; treat as raw. Use ir_send_raw_pronto().")
elif addr_ok:
    print(f"\n=> Standard NEC. You can use the compact form:")
    print(f"       ir_send_nec(0x{a0:02X}, 0x{c0:02X});")
else:
    print(f"\n=> EXTENDED NEC, 16-bit address 0x{(a1 << 8) | a0:04X}, command 0x{c0:02X}.")
    print("   ir_tx.h's ir_send_nec() derives the address complement itself and")
    print("   CANNOT send this. Use ir_send_raw_pronto() with the full string.")
