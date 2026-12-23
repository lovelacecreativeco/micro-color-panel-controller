# Panel protocol

Decoded from `data/davinci_interaction_capture.pcapng` (Resolve on Linux, USB). VID `1edb`,
PID `da0f`, HID on interface 2. Integers are little endian.

| Report | Direction | Body |
|---|---|---|
| `02` | in | 8-byte button bitmap |
| `05` | in | 9 x int32 movement: x, y, ring for the left, center and right trackball. Steps of 4096. Ball x is positive to the left, y positive downwards (checked on hardware) |
| `06` | in | 16 x int32 movement: the 12 knobs left to right, then 4 unused. Steps of 360 |
| `04` | out | 6-byte indicator LED bitmap. Bit 4 = Shift Up, bit 5 = Shift Down, others unknown |
| `02` | out | 8 bytes, Resolve sends zeros once at connect. Purpose unknown |
| `03` | feature | key brightness, sent twice: `03 64 64` |
| `0a` | feature | `0a 01` at connect and again after 30 s |
| `08` | feature, read | charging flag, battery percent. Over USB on Windows, ask for exactly 3 bytes including the id |
| `01` | feature, read | 7 bytes, looks like a serial or version |

Button bits 0-11 are the knob pushes, 12-51 the keys, in the order of `BUTTONS` in
`micropanel/protocol.py`.

## Bluetooth

Same product id. Trackball movement (`05`), battery (`08`) and `0a 01` work as over USB. Each
feature report took 30-210 ms on one Windows 11 PC, so never send them from the thread that reads.

## Differences from the earlier notes in this repository

- **All three trackballs and rings report over USB.** The notes call the right trackball and
  the center ring unconnected because single bytes of the int32 values were read as axes.
- **All 12 knobs report**, not 6, for the same reason.
- **No authentication is visible.** Resolve only repeats `0a 01`, which probably explains the
  disconnections the notes put down to authentication.
- The numbers in `davinci_panel_mapping.json` are the bit index plus 8.

## Not known yet

Counts per revolution and the other LED bits.
