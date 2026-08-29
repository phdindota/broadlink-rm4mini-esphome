# Broadlink RM4 Mini — ESPHome via LibreTiny

First known public ESPHome flash of the **Broadlink RM4 Mini** (board `RM4_MINI-MAIN-V4.0.1`).

The RM4 Mini uses a **Realtek RTL8720CF** (ARM Cortex-M33, 100MHz) inside the BL3357-P WiFi module — not an ESP32. This project uses [LibreTiny](https://github.com/libretiny-eu/libretiny) to run ESPHome on it.

See also: [Broadlink RM4 Pro ESPHome](https://github.com/phdindota/broadlink-rm4pro-esphome) (same chip, adds 433MHz RF).

## What Works

- ✅ IR Receive — full protocol decoding (NEC, Pronto, RC5, Samsung, Sony, etc.)
- ✅ IR Transmit — custom PWM carrier via `ir_tx.h` (NEC, raw timing, Pronto hex)
- ✅ Status LED
- ✅ Physical button
- ✅ Temperature/humidity — SHTC3 over bit-banged soft I2C (`sht30_i2c.h`)
- ❌ OTA updates — **not supported by LibreTiny on the RTL8720CF** (see Known Limitations)
- ✅ Home Assistant API integration

## Pin Map

Extracted from stock firmware boot log:

| Function | Pin | Notes |
|---|---|---|
| IR TX (carrier) | PA4 | 38kHz PWM via `analogWrite()` |
| IR RX (data) | PA18 | `remote_receiver`, **`inverted: true` required**, LibreTiny patch |
| Status LED | PA7 | Inverted |
| Keypad Button | PA19 | Inverted, pull-up |
| Network Button | PA15 | Inverted, pull-up |
| I2C SDA (temp/humidity) | PA3 | Soft I2C — HTS2 sensor cable |
| I2C SCL (temp/humidity) | PA17 | Soft I2C — HTS2 sensor cable |

The temperature/humidity sensor is **not on the board** — it lives in Broadlink's
HTS2 USB sensor cable and speaks I2C over the micro-USB data lines. On the unit
tested it is an **SHTC3 at address 0x70**, not the SHT30 the stock firmware also
supports (both `sht30` and `shtc3` appear as strings in the stock image). If your
cable holds an SHT3x instead, it will answer at 0x44/0x45; `sht30_i2c.h` probes
for both and falls back to scanning every unused pin pair if the seeded pins fail.

## Hardware

- **Board:** RM4_MINI-MAIN-V4.0.1 (2021-03-17)
- **WiFi Module:** BL3357-P (Realtek RTL8720CF)
- **Flash:** 2MB
- **Test Points (back of board):** IOA0, IOA13, 3.3V, U2-TX, U2-RX, GND, 5V, T4, T8

## Requirements

- [ESPHome](https://esphome.io/) 2024.2+
- [ltchiptool](https://github.com/libretiny-eu/ltchiptool) for initial UART flash
- 3.3V UART adapter (e.g., DSD TECH SH-U09C5)
- Soldering or test clips for UART pads

## Flashing

### 1. Open the case

Peel the rubber pad on the bottom to reveal screws. Remove screws and separate the case.

### 2. Connect UART

Wire your UART adapter to the test points on the back of the board:

| UART Adapter | Board Pad |
|---|---|
| GND | GND |
| TX | U2-RX |
| RX | U2-TX |

**Do NOT connect the UART adapter's 3.3V to the board.** Power the RM4 Mini from its own USB cable.

### 3. Backup stock firmware

Bridge **IOA0 → 3.3V** (download mode), then power cycle via USB:

```bash
ltchiptool flash read -d /dev/ttyUSB0 rtl8720c rm4mini_stock.bin
```

Keep this backup safe in case you want to restore stock firmware.

### 4. Compile ESPHome

```bash
git clone https://github.com/phdindota/broadlink-rm4mini-esphome.git
cd broadlink-rm4mini-esphome
cp secrets.yaml.example secrets.yaml
# Edit secrets.yaml with your WiFi credentials and API key
esphome compile rm4mini.yaml
```

The included `patch_libretiny.py` will automatically patch LibreTiny during compilation. You should see `*** PATCH: Applied ***` in the compile output.

### 5. Flash

**Unplug for a full 5 seconds when power cycling.** A brief unplug leaves enough
charge on the 3.3V rail that IOA0 is not sampled correctly as it rises, and
ltchiptool then fails with `TimeoutError: Timeout while linking` even though the
wiring is fine. If linking fails, this is the first thing to retry.

With IOA0 still bridged to 3.3V, power cycle and flash:

```bash
ltchiptool flash write -d /dev/ttyUSB0 .esphome/build/broadlink-rm4mini/.pioenvs/broadlink-rm4mini/image_flash_is.0x000000.bin
```

### 6. Boot

Remove the IOA0 bridge, power cycle. The device should connect to WiFi and appear in Home Assistant.

### 7. Future updates

**OTA does not work on this chip.** LibreTiny only defines `LT_HAS_OTA` for
`realtek-ambz`, `beken-72xx` and `lightning-ln882h` — not for `realtek-ambz2`
(RTL8720C). `Update::begin()` therefore fails immediately:

```
[E][ota.arduino_libretiny:032]: Begin error: 11     # UPDATE_ERROR_BAD_ARGUMENT
ERROR Error binary size: Unknown error from ESP     # misleading: not a size problem
```

Every firmware change needs another UART flash, so **keep the UART pads
accessible** — bring the wires out of the case, or leave the case openable.
Repeat steps 2, 5 and 6: bridge IOA0 to 3.3V, power cycle, then write.

Because each update is this costly, batch your changes: capture all your IR
codes first, then flash the buttons in one go.

## ESPHome Dashboard Setup

To manage this device from the ESPHome dashboard add-on in Home Assistant:

1. Copy `rm4mini.yaml`, `ir_tx.h`, `patch_libretiny.py`, and `secrets.yaml` to `/config/esphome/` on your HA instance (via Samba, SSH, or File Editor).

2. **Important:** Change the patch script path in the YAML to an absolute path:

```yaml
  platformio_options:
    extra_scripts:
      - pre:/config/esphome/patch_libretiny.py
```

3. The device should appear in the ESPHome dashboard. Use **Clean Build Files** on the first compile to ensure the patch applies.

## LibreTiny Patch — Why It's Needed

LibreTiny's `digitalRead()` has a bug on RTL8720CF that breaks ESPHome's `remote_receiver` component. Two issues:

1. **`pinCheckGetData` only checks `PIN_GPIO`** — but `remote_receiver` uses `attachInterrupt()` which sets the `PIN_IRQ` flag instead. So `digitalRead()` fails the flag check and returns `LOW` without ever reading the pin.

2. **`digitalRead` must use `gpio_irq_read()` in interrupt context** — the standard `gpio_read()` doesn't work inside ISR handlers on this chip.

The included `patch_libretiny.py` fixes both issues automatically during compilation. It modifies `wiring_digital.c` to:
- Accept `PIN_GPIO | PIN_IRQ` in the flag check
- Use `gpio_irq_read(data->irq)` when an IRQ is active on the pin

This fix benefits **all** LibreTiny RTL8720CF users, not just this project.

## IR Transmitter — Why Custom?

ESPHome's built-in `remote_transmitter` component uses software bit-banging for the 38kHz carrier signal. On the RTL8720CF's 100MHz Cortex-M33, this tight loop triggers the hardware watchdog and crashes the MCU.

The included `ir_tx.h` uses hardware PWM via `analogWrite()` instead, which runs in the background without blocking the CPU.

## UART Logging

Hardware UART logging (`baud_rate: 115200`) can interfere with GPIO interrupts on this chip. The YAML sets `baud_rate: 0` to disable hardware UART output. Logs are still available over the network via the ESPHome API (i.e., the dashboard logs and `esphome logs` command work fine).

### Capturing IR Codes

1. The YAML already includes `remote_receiver` with `dump: all`
2. Watch ESPHome logs: `esphome logs rm4mini.yaml --device broadlink-rm4mini.local`
3. Point any IR remote at the RM4 Mini and press buttons
4. Copy the raw/NEC/Pronto codes from the log output
5. Use them with the `ir_tx.h` functions below

### Sending Raw Codes

Use raw timing arrays captured from `remote_receiver` logs. Values are in microseconds — positive for mark (IR on), negative for space (IR off). Uses `int32_t` to support long repeat gaps (e.g. -39712).

```yaml
button:
  - platform: template
    name: "Yamaha Volume Up"
    on_press:
      - lambda: |-
          static const int32_t code[] = {
            9042, -4430, 624, -500, 620, -1618, 624, -498, 624, -1616,
            624, -1616, 624, -1618, 624, -1616, 624, -500, 622, -1616,
            624, -500, 620, -1618, 624, -498, 624, -498, 622, -498,
            622, -498, 622, -1618, 624, -498, 622, -1618, 624, -498,
            622, -1618, 624, -1616, 624, -498, 622, -500, 622, -498,
            622, -1618, 622, -500, 622, -1616, 626, -498, 622, -498,
            622, -1618, 624, -1616, 624, -1618, 624, -39712, 9018,
            -2190, 622
          };
          ir_send_raw(code, sizeof(code) / sizeof(code[0]));
```

### Sending NEC Codes

`ir_send_nec()` handles **standard** NEC only: it derives the address complement
itself (`addr`, `~addr`). Many remotes use **extended** NEC, where the two
address bytes are independent — those need `ir_send_nec_ext(uint16_t address,
uint8_t command)`, which takes the full 16-bit address:

```yaml
      - lambda: 'ir_send_nec_ext(0xBD02, 0x27);'   # 16-bit address, 8-bit command
```

To tell them apart, decode a capture: if the second address byte is not the
bitwise complement of the first, it is extended NEC and `ir_send_nec()` cannot
reproduce it. `ir_decode.py` in this repo reports which form a Pronto code uses.

For devices using standard NEC, pass the address and command directly:

```yaml
button:
  - platform: template
    name: "TV Power"
    on_press:
      - lambda: |-
          ir_send_nec(0x04, 0x08);
```

### Sending Pronto Codes

Pronto hex codes can be sent as a string. These are often found in device databases and remote control forums:

```yaml
button:
  - platform: template
    name: "AC Power"
    on_press:
      - lambda: |-
          ir_send_raw_pronto("0000 006D 0022 0000 015A 00AD 0016 0015 ...");
```

## Stock Firmware Boot Log (Reference)

```
== Rtl8710c IoT Platform ==
Chip VID: 5, Ver: 3
ROM Version: v3.0

[APP]==== rmparam in profile ====
[APP]app_network_pin 15
[APP]app_keypad_pin  19
[APP]th_support 1
[APP]energy_support 0

[APP]==== irda in profile ====
[APP]is_support 1
[APP]capin_work_level 0
[APP]carrier_pin 4
[APP]data_pin 18
[APP]data_gpt 8
[APP]carrier_gpt 1
[APP]carrier_gpt_channel 4
[APP]led_pin 7

[APP]==== rf in profile ====
[APP]is_support 0
```

## Known Limitations

- **IR TX** uses a custom PWM implementation (`ir_tx.h`) because ESPHome's `remote_transmitter` crashes the MCU
- **UART logging** must be disabled (`baud_rate: 0`) to avoid interference with IR receiver interrupts
- **Temp/humidity sensor** — solved: SHTC3 @ 0x70 on SDA=PA3, SCL=PA17 (soft I2C, `sht30_i2c.h`). Requires the HTS2 sensor cable; there is no sensor on the board itself
- **IR receiver polarity** — the PA18 pin needs `inverted: true`. The demodulator
  idles HIGH and pulls LOW on a burst, so without it every captured frame is
  polarity-inverted: raw waveforms begin with a 9ms *space* instead of a 9ms
  *mark*. Consequences: ESPHome's NEC/Sony/etc. decoders never match (they
  require the leader mark first, so only the Pronto dumper ever produces
  output), and raw timings are the inverse of what a transmitter needs, so
  captured codes cannot be replayed. Verified by decoding the same button both
  ways: inverted, it yields address 0xBD02 command 0x27; uncorrected, nothing.
- **OTA is impossible** — LibreTiny has no OTA implementation for `realtek-ambz2`, so every update is a UART reflash. Keep the UART pads reachable
- **`gitignore` is misnamed** — the file ships without its leading dot, so `secrets.yaml` is **not** ignored and can be committed with your WiFi password. Rename it to `.gitignore`
- **ESPHome dashboard** may show "unknown board" warnings (cosmetic only)
- **Noise filtering** — `filter: 200us` is needed in `remote_receiver` to reject ambient IR noise

## License

MIT

## Credits

Reverse engineered and flashed with ❤️ for the Home Assistant community.
