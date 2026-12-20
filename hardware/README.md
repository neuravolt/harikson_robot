# Harikson module board V1.7 and button board V1.0

A 100 x 75 mm, 2-layer carrier board for the robot's base. The ready-made modules solder or plug into it, and everything outside the board plugs in with JST connectors. A second, small board (70 x 16 mm) holds the volume -, volume + and reset buttons on the right side wall.

**Not yet built.** It passes EasyEDA's design check and its pins match the firmware, but no physical board has been made or tested. (Both boards.)

## Import into EasyEDA Pro

Use `harikson_module_board.epro2`: File > Import > EasyEDA Pro.
If that gives trouble, use `harikson_module_board_kicad.zip`: File > Import > KiCad, then Design > Import Changes from Schematic, then rebuild the copper areas.

`harikson_module_board_gerber.zip` is the file a PCB factory needs.

The button board has its own three files: `harikson_button_board.epro2`, `_kicad.zip` and `_gerber.zip`. Order it separately, or build it on a piece of perfboard: 3 buttons and one 4-pin socket.

The 3D view (`board_3d.png`) comes only with the `.epro2` file. The models are EasyEDA library models, so the first 3D view may need internet. They are for looks and fit, not exact parts:

- The motor driver (U2) is a plain black block with the right 12 pins. Its height is a guess.
- The MAX98357A lies flat with no pin strip or speaker screws. The real one stands about 2.5 mm higher, plus the screw block.
- The ESP32 model is a 25.4 mm (row W) board. It does not prove your board's row spacing: measure it.
- Resistor colour bands and capacitor heights are not the real ones. Measure the tall parts before fixing the box height.

## Box and openings (SolidWorks)

Box outside 120 wide x 115 deep x 50 high, 2.5 mm walls. PCB centred left to right, its back edge touching the inside of the back wall.
X is measured from the box's outer **left** side, seen from the front. Y is measured from the box's outer **back** face.

| Item | X | Y | Size |
|---|---|---|---|
| 4 screw posts, M3, 5 mm tall | 14 and 106 | 6.5 and 73.5 | 92 x 67 mm between centres |
| Type-C opening | 26 | back wall | 13 x 8 mm |
| Mic-off switch slot | 44 | back wall | 8 x 4 mm; thin the wall to 1 mm around it, because the lever is short |
| ESP32 USB opening (both ports) | 86 | back wall | 28 x 9 mm |
| Wire hole to the body | 60 | 45 | 15 mm |

The top of the PCB is 9.1 mm above the bottom of the box (2.5 floor + 5 post + 1.6 board). The Type-C opening's centre is about 1.7 mm above the PCB. **Measure the height of the switch and ESP32 USB on the real parts** before cutting those openings: it depends on the parts and headers you buy.

### Right side wall: button board

The board stands upright, buttons facing out, 5 mm spacers between it and the wall. All centres are 35 mm above the bottom of the box.

| Item | Y (from the box's back face) | Hole in the wall |
|---|---|---|
| Screw, front | 82 | M3 |
| Volume - | 69 | 4.5 mm |
| Volume + | 54 | 4.5 mm |
| Reset | 33 | 2.5 mm pinhole |
| Screw, back | 20 | M3 |

With 5 mm spacers and a 2.5 mm wall, 8.5 mm tall volume buttons stick out about 1 mm, and a 5 mm reset button stays behind the wall. The board and its plug need about 22 mm inside the wall, so they hang over the PCB's right edge: keep parts below them under 15 mm tall.

Seen from behind, left and right swap: the Type-C is on the right.

Front to back: 2.5 wall, 22 speaker (assumed, measure it), 13 for wires, 75 PCB, 2.5 wall. Keep the speaker to the left, away from the ESP32's antenna (front right of the PCB).

## Check before ordering

Module makers change pin order and size. Print the board at 100% scale and lay your parts on the paper.

1. **HW-627**: left EEP, OUT1, OUT2, OUT3, OUT4, ULT; right IN4, IN3, GND, VCC, IN2, IN1. The row spacing (15.24 mm) was estimated from a photo, so measure yours. **Fit it with the chip side up and the printed labels facing down.** The other way up, 5 V reaches a motor output. Leave the J2 solder pads on the module open, because the ESP32 controls EEP.
2. **ESP32-S3**: must be the **N16R8** version. 22 pins a side, 3V3 at the antenna end, 5V and GND at the USB end. The position is set for the 57 x 28 mm board with two Type-C ports. There are two left-hand rows and you use only one: **W** for pin rows 25.4 mm apart (most likely on a 28 mm wide board), **N** for 22.86 mm. The USB ports should reach the board's back edge.
3. **MAX98357A**: LRC, BCLK, DIN, GAIN, SD, GND, VIN from left to right, with the speaker screws towards the back.
4. **Switch and Type-C**: buy the exact part numbers below, or compare the holes first.

Order the smallest batch first.

## Plugs

Sockets are JST-XH, 2.5 mm, on the board. The cable needs the matching female plug (XHP-2, XHP-3, XHP-4 or XHP-6) with crimped wires. Cables sold ready-made can have their wires in reverse order, so follow the names printed on the board, not the wire colours.

| Socket | Goes to | Pins in order |
|---|---|---|
| J1 (6 pins) | Mic 1, one cheek | VDD, SD, GND, SCK, WS, L/R |
| J2 (6 pins) | Mic 2, other cheek | VDD, SD, GND, SCK, WS, L/R |
| J7 (2 pins) | Chest push button (normally open) | BTN, GND |
| J3 (2 pins) | Mouth motor | A, B |
| J4 (2 pins) | Hand motor | A, B |
| J8 (4 pins) | Button board J1, plug on both ends | V+, V-, RST, GND |
| J9 (3 pins) | RGB ring (8 x WS2812B) around the chest button | 5V, GND, DATA |

- **The two mic cables are not the same:** L/R is GND on J1 and 3.3 V on J2. That is how the robot tells the mics apart.
- The J8 cable must join the same names at both ends (V+ to V+, GND to GND). Some ready-made cables are reversed: check with a multimeter first.
- RGB ring: 5V to VCC, GND to GND, DATA to **DI** (not DO). The ring is usually 32 mm outside and 18 mm inside, so the chest button's front ring and nut must be under about 16 mm. Measure yours first.
- Keep mic wires under about 20 cm and away from the motor wires.
- If a motor turns the wrong way, swap its two wires.
- Speaker wires go on the amplifier module's own two screws, never to GND. Use a 4 ohm, 3 W speaker.

## Switch and buttons (firmware 0.5.0)

| Control | Action |
|---|---|
| Mic-off switch | Cuts the power to both mics. The app shows the robot as muted and cannot unmute it |
| Chest button, short press | Talk, without the wake word. Also stops an alarm, and answers or ends a call |
| Chest button, 3 s | Wi-Fi setup hotspot |
| Chest button, 15 s | Factory reset |
| Volume + / - | 10% a press; hold to keep changing. Works offline too. The app shows the new volume within about 10 seconds |
| Reset pinhole | Restarts the robot, nothing is deleted |

**Find the switch's OFF side with a multimeter before marking the box:** in OFF, VDD to GND on J1 reads about 100 ohm with the power off.

## Light colours (firmware 0.6.0)

| Light | Robot is |
|---|---|
| Very dim white | Waiting for the wake word |
| Blue | Listening |
| Blue, going round | Thinking |
| Green, moving with the voice | Speaking |
| Green, slow blink | In a call, or ringing |
| Red, dim | Mic off |
| Orange, dim | No connection to the server |
| Orange, blinking | Wi-Fi setup |
| White, blinking | Alarm |
| White, 0 to 8 LEDs | Volume, after a button press |

The brightness is limited so that the ring takes about 0.12 A at most (`LIGHT_MAX`). The ESP32 board's own RGB LED, if it has one on GPIO 48, shows the same colours.

## Connections

`board_connections.png` and `board_connections_bottom.png` show GND, 5V, 3.3V and the mic supply in colour.

| Pin | ESP32 GPIO |
|---|---|
| Both mics SCK / WS / SD | 4 / 5 / 6 |
| MAX98357A BCLK / LRC / DIN | 12 / 13 / 14 |
| HW-627 EEP | 11 |
| HW-627 IN1 / IN2 (mouth) | 7 / 8 |
| HW-627 IN3 / IN4 (hand) | 9 / 10 |
| Mic-off switch | 21 |
| Chest button | 47 |
| Volume + / - | 15 / 16 |
| RGB ring DATA, through R5 | 2 |
| Reset button | RST |
| J6 DS3231 clock SDA / SCL (optional, no firmware support yet) | 17 / 18 |

## Parts besides the modules

| Ref | Part |
|---|---|
| J5 | USB-C power connector, 6-pin SMD, TYPE-C-31-M-17 (LCSC C283540) |
| SW1 | Right-angle slide switch, 2-pole 2-position, C&K JS202011AQN |
| J1, J2 | JST-XH 6-pin straight socket, B6B-XH-A, with XHP-6 plugs |
| J3, J4, J7 | JST-XH 2-pin straight socket, B2B-XH-A, with XHP-2 plugs |
| J8, and J1 of the button board | JST-XH 4-pin straight socket, B4B-XH-A (2 pieces), and one 4-wire cable with XHP-4 plugs at both ends |
| Button board SW1, SW2 | Ordinary 6 x 6 mm push button, 4 legs, 8.5 mm tall |
| Button board SW3 | Ordinary 6 x 6 mm push button, 4 legs, 5 mm tall |
| J9 | JST-XH 3-pin straight socket, B3B-XH-A, with an XHP-3 plug |
| RGB ring | 8 x WS2812 ring (CJMCU-8) |
| D3 | 1N4007 diode: lowers the ring's supply to about 4.3 V, so that it reads the 3.3 V signal |
| R5 | 330 ohm |
| F1 | Resettable fuse, 3 A hold |
| D1, D2 | 1N5822 diode |
| C1 / C2 / C3 | 1000 uF / 470 uF / 220 uF, 10 V or more |
| C4 | 10 uF, 10 V or more |
| C5, C6, C7, C8, C9 | 100 nF ceramic |
| R1 | 100k |
| R2, R3 | 5.1k (needed, or USB-C chargers give no power) |
| R4 | 100 ohm |
| J6, JP1 | 4-pin and 2-pin headers, 2.54 mm |
| Chest button | Any normally-open push button that fits the belly |

## Assembly order

Every part's number and value is printed on the board.

1. J5 first (small pads: use flux and a fine tip, and solder its four legs well).
2. R1 to R5, D1, D2 and D3. The stripe on each diode goes to the side marked **K**.
3. C5 to C9, SW1 and F1.
4. J1, J2, J3, J4, J7, J8, J9, J6 and JP1. Put the sockets so the body matches the printed box.
5. C4, C3, C2, C1. The long leg goes to the **+** mark, which is the square pad.
6. Do the first power-up check below, then fit U2 (chip side up), U3 and U1.
7. Button board: the three buttons on the side marked VOL - / VOL + / RESET, the socket on the other side.

## Power

Plug a phone USB-C charger marked **5 V 3 A** into J5. A fast charger is fine: the board never asks for a higher voltage, so it stays at 5 V. The ESP32's own USB port is only for programming.

**JP1**: leave it open when J5 is in use. Fit it only when the ESP32's own USB port is the only power. Never use JP1 and J5 together.

The N20 motors are 3 V types. Firmware 0.4.0 limits them to 3 V average (`MOT_MAX 153`). **Do not connect them to a robot running older firmware.**

## First power-up

1. Before fitting modules, check with a multimeter that 5V-GND and 3V3-GND are not shorted.
2. Connect 5 V and measure 5 V at the HW-627 VCC and MAX98357A VIN holes. The ESP32 5V pin will read a little lower, because of D2.
3. Switch off, fit the modules, then test one at a time.

## Changing the board

Edit `make_board.py` (or `make_button_board.py`, which uses it) and run `python3 make_board.py <output folder>`. It places, routes and checks the board, then writes the KiCad zip. The KiCad zip has no 3D models; they have to be attached again in EasyEDA.
