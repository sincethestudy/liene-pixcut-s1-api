# liene-pixcut-s1-api

Reverse-engineered macOS Bluetooth API for the **Liene PixCut S1** (DHP700) dye-sublimation sticker printer. Print and cut stickers from the command line — no app needed.

## What's Included

| Tool | Description |
|------|-------------|
| `liene_print.swift` | Print images and/or cut stickers over Bluetooth |
| `generate_plt.py` | Generate PLT cut paths from PNG transparency or rectangle dimensions |
| `stack_photos.py` | Stack multiple copies of a photo and generate matching cut lines |

## Requirements

- macOS (uses IOBluetooth framework)
- Liene PixCut S1 paired via Bluetooth
- Python 3 + Pillow (for `stack_photos.py` and `generate_plt.py`)
- OpenCV (`pip install opencv-python`) — optional, for contour-based cut paths

## Quick Start

```bash
# Build
bash build.sh

# Print only
./liene_print photo.jpg

# Print + cut (combo)
./liene_print photo.jpg --cut cutpath.plt

# Generate a rectangle cut path for a 1200x700 image
python3 generate_plt.py --rect 1200 700 cut.plt

# Generate cut path from PNG with transparency
python3 generate_plt.py sticker.png cut.plt

# Stack 3 copies of a photo and generate cut lines
python3 stack_photos.py photo.jpg 3
# Then print+cut the result:
./liene_print photo_x3.jpg --cut photo_x3.plt
```

## Options

```
./liene_print <image> [--cut <file.plt>] [--addr XX-XX-XX-XX-XX-XX] [--copies N]
```

| Flag | Default | Description |
|------|---------|-------------|
| `--cut` | — | PLT cut file (enables combo print+cut mode) |
| `--addr` | `F0-13-C1-68-03-73` | Printer Bluetooth MAC address |
| `--copies` | `1` | Number of copies |

## Protocol Reference

### Connection Flow

1. Pair the printer via macOS Bluetooth settings
2. Open RFCOMM channel 22 (control), wait for ready
3. Send iAP2 trigger: `FF 55 02 00 EE 10`
4. Open RFCOMM channel 2 (data)
5. Send JSON-RPC commands wrapped in Hannto framed packets

### Hannto Packet Format

```
[0x7E] [version=100] [0] [connectType] [interactive] [encoding]
[terminalId: 4 bytes LE] [msgSn: 4 bytes LE]
[pkgTotal: 2 bytes LE] [pkgNum: 2 bytes LE]
[attributes: 2 bytes LE] [body...] [checksum] [0x7E]
```

- Total overhead: 22 bytes (20 header + 1 checksum + 1 trailer)
- Checksum: sum of bytes 1 through (bodyLen + 19), truncated to UInt8
- Attributes: bits 0-9 = body length, bit 13 = subpackage flag

### JSON-RPC Methods

| Method | Protocol | Description |
|--------|----------|-------------|
| `device_status` | — | Query printer status |
| `print_job` | BT (underscore) | Create print-only job |
| `confirm_job` | BT | Confirm print-only job (triggers printing) |
| `combo-job` | Spec (hyphenated) | Create print+cut combo job |

### Print-Only Flow

1. `print_job` with params: `file_size`, `file_name`, `copies`, `file_type`, `job_type: 0`, `channel: 528`, `media_type`, `media_size`, `picture_size`
2. Send image data in 892-byte chunks (each prefixed with 4-byte job ID)
3. `confirm_job` with params: `[jobId]`
4. Monitor `device_status` until idle

### Combo Print+Cut Flow

1. `combo-job` with `spec-type: 1`, containing sub-jobs array:
   - `print-job` with `document-format`, `document-name`, `file-size`, `job-type: 600`
   - `cut-job` with `document-format: 18`, `file-size` (PLT size)
2. Send combined data: **PLT first, then image** in 892-byte chunks
3. **No `confirm_job`** — printer starts automatically
4. Monitor `device_status` until idle

### PLT Cut Path Format

HPGL-variant used by the Liene cutter:

```
IN VER0.1.0 KP42 U{a},{b} D{a},{b} D{a},{b} ... U0,0 @
```

- `U` = pen up (move), `D` = pen down (cut)
- Coordinates are comma-separated integers
- Commands are space-separated

**Pixel to PLT coordinate conversion:**
```
plt_a = (pixel_y * 1.01333 - 14.0) * 3.3866668
plt_b = (pixel_x * 1.01333 - 8.0) * 3.3866668
```

### Constants

| Constant | Value | Meaning |
|----------|-------|---------|
| `media_size` | 5013 | 4x7" sticker sheet |
| `media_type` | 2030 | Sticker media |
| `channel` | 528 | Bluetooth channel |
| `document-format` 9 | JPEG | |
| `document-format` 10 | PNG | |
| `document-format` 18 | PLT | |
| `file_type` 11 | JPEG (BT protocol) | |
| `file_type` 12 | PNG (BT protocol) | |
| `job_type` 0 | Print only | |
| `job_type` 600 | Print + cut combo | |

### Print Phases

`decoding` → `init` → `printing_Y` → `printing_M` → `printing_C` → `printing_OC` → `cutting_pick` → `cutting_home` → `cutting_cutting` → `cutting_eject` → `idle`

## How This Was Built

The protocol was reverse-engineered by decompiling the Liene Android app (Hannto SDK) and tracing the Bluetooth communication flow. Key source files examined:

- `CommunicationManager.java` — JSON-RPC dispatch
- `HanntoComboFileRequest.java` — Combo data concatenation (PLT first, then image)
- `DeviceComboJobBean.java` — Hyphenated field names via `@SerializedName`
- `RequestController.java` — 892-byte chunk sending logic
- `PrintJobEvent.java` — `spec-type` field structure

## License

MIT
