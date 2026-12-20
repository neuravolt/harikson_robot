"""Harikson module board: one netlist -> KiCad schematic + routed 2-layer PCB (zip imports into EasyEDA Pro).
Run: python3 make_board.py <output folder>.   Units mm, origin top left, y down."""
import heapq, math, os, sys, uuid, zipfile
import numpy as np

W, H = 100.0, 75.0      # y = 0 is the BACK edge (Type-C, switch, ESP32 USB); the front edge faces the speaker
NAME, TITLE, REV = "harikson_module_board", "Harikson module board", "1.7"
P = 2.54

# ---- parts: ref -> (value, footprint, [(pin, name, net, x, y, drill, pad)], outline shapes, label) ----
parts = {}
def part(ref, value, fp, pins, shapes=(), at=None):
    parts[ref] = dict(value=value, fp=fp, pins=pins, shapes=list(shapes), at=at)
def row(x, y, dx, dy, names, drill=1.0, pad=1.7, start=1):
    """names: list of (pin name, net)"""
    return [(str(start + i), n, net, x + dx * i, y + dy * i, drill, pad) for i, (n, net) in enumerate(names)]
rect = lambda x1, y1, x2, y2: ("rect", x1, y1, x2, y2)
circ = lambda x, y, r: ("circ", x, y, r)

# ESP32-S3-DevKitC-1 (N16R8), USB at the back edge, antenna to the front. The left row has two sets of holes: boards are sold 22.86 and 25.4 mm wide.
EX, EY = 88.138, 56.388                     # on the 0.254 mm routing grid, so a track fits between two pins
J1 = ["3V3", "3V3", "RST", "4", "5", "6", "7", "15", "16", "17", "18", "8", "3", "46", "9", "10", "11", "12", "13", "14", "5V", "GND"]
J3 = ["GND", "TX", "RX", "1", "2", "42", "41", "40", "39", "38", "37", "36", "35", "0", "45", "48", "47", "21", "20", "19", "GND", "GND"]
ESP = {"3V3": "3V3", "5V": "ESP_5V", "GND": "GND", "4": "MIC_SCK", "5": "MIC_WS", "6": "MIC_SD", "7": "MOUTH_IN1",
       "8": "MOUTH_IN2", "9": "HAND_IN3", "10": "HAND_IN4", "11": "MOTOR_EEP", "12": "SPK_BCLK", "13": "SPK_LRC",
       "14": "SPK_DIN", "15": "VOL_UP", "16": "VOL_DOWN", "17": "RTC_SDA", "18": "RTC_SCL", "2": "LED_SIG", "21": "MIC_SW", "47": "CHEST_BTN", "RST": "RESET"}
first = row(EX, EY, 0, -P, [(n, ESP.get(n, "")) for n in J1], 1.0, 1.6)
second = row(EX - 22.86, EY, 0, -P, [(n, ESP.get(n, "")) for n in J3], 1.0, 1.6, start=23)
wide = [(n, a, net, x - P, y, d, p) for n, a, net, x, y, d, p in second]
part("U1", "ESP32-S3-DevKitC-1 N16R8", "ESP32S3_DEVKIT_2x22", first + second + wide, [rect(61.4, 1.2, 89.4, 58.2), rect(66.4, 58.2, 84.4, 64.7)], (67.5, 60))   # user's board: 57 x 28 mm + antenna

# HW-627 (DRV8833), 2x6, rows 15.24 mm apart, motor side towards the motor plugs on the left edge
part("U2", "HW-627 DRV8833", "HW627_2x6",
     row(18.5, 41, 0, P, [("EEP", "MOTOR_EEP"), ("OUT1", "MOUTH_A"), ("OUT2", "MOUTH_B"), ("OUT3", "HAND_A"), ("OUT4", "HAND_B"), ("ULT", "")]) +
     row(33.74, 41, 0, P, [("IN4", "HAND_IN4"), ("IN3", "HAND_IN3"), ("GND", "GND"), ("VCC", "5V"), ("IN2", "MOUTH_IN2"), ("IN1", "MOUTH_IN1")], start=7),
     [rect(16.9, 39.2, 35.3, 55.5)], (18, 38.1))
# MAX98357A, 1x7, module body goes towards the back; speaker screws onto the module itself
part("U3", "MAX98357A", "MAX98357A_1x7",
     row(56, 41, -P, 0, [("VIN", "5V"), ("GND", "GND"), ("SD", ""), ("GAIN", ""), ("DIN", "SPK_DIN"), ("BCLK", "SPK_BCLK"), ("LRC", "SPK_LRC")]),
     [rect(38.8, 23.5, 58, 42.6)], (39.8, 25))
# JST-XH 2.5 mm sockets, wires plug in. down = pins run along the left edge, else along the front edge
def jst(ref, value, x, y, pins, down=False):
    L = 2.5 * (len(pins) - 1)
    part(ref, value, f"JST_XH_B{len(pins)}B", row(x, y, *((0, 2.5) if down else (2.5, 0)), pins),
         [rect(x - 3.4, y - 2.45, x + 2.35, y + L + 2.45) if down else rect(x - 2.45, y - 2.35, x + L + 2.45, y + 3.4)], (x - 3.4 if down else x - 2.4, y - 3.3 if down else y - 5))
MIC = lambda lr: [("VDD", "MIC_3V3"), ("SD", "MIC_SD"), ("GND", "GND"), ("SCK", "MIC_SCK"), ("WS", "MIC_WS"), ("L/R", lr)]
jst("J1", "MIC 1 (INMP441)", 11, 70, MIC("GND"))
jst("J7", "CHEST BUTTON", 31, 70, [("BTN", "CHEST_BTN"), ("GND", "GND")])
jst("J2", "MIC 2 (INMP441)", 41, 70, MIC("MIC_3V3"))
jst("J3", "MOUTH N20", 5.5, 41, [("A", "MOUTH_A"), ("B", "MOUTH_B")], True)
jst("J4", "HAND N20", 5.5, 52, [("A", "HAND_A"), ("B", "HAND_B")], True)
# cable to the button board on the side wall: volume +, volume -, reset
jst("J8", "SIDE BUTTONS", 94.5, 40, [("V+", "VOL_UP"), ("V-", "VOL_DOWN"), ("RST", "RESET"), ("GND", "GND")], True)
# RGB ring (8 x WS2812B). GND is in the middle: a reversed cable then swaps only 5V and DATA, through R5, and burns nothing.
# D3 lowers the ring's supply to about 4.3 V, so that the ESP32's 3.3 V signal counts as high
jst("J9", "RGB LIGHT", 5.5, 28.5, [("5V", "LED_5V"), ("GND", "GND"), ("DATA", "LED_DATA")], True)
part("D3", "1N4007", "DO41_P10.16", row(12.34, 35, P * 4, 0, [("K", "LED_5V"), ("A", "5V")], 1.1, 2.0), [rect(14.8, 33.7, 20, 36.3), ("line", 15.9, 33.7, 15.9, 36.3)], (11, 37.3))
part("R5", "330R", "R_P7.62", row(43, 56.6, P * 3, 0, [("1", "LED_DATA"), ("2", "LED_SIG")], 0.8, 1.6), [rect(44.2, 55.6, 49.4, 57.6)], (45.2, 54.6))
# USB-C power-only connector, 6 pins (TYPE-C-31-M-17, pads from the KiCad library), opening over the back edge.
# Pads with a (width, height) size: drill 0 = top side only, else a slot for a shell leg. cc() turns the library's left-edge drawing by 90 degrees.
CX, CY = 16.0, 2.9
cc = lambda dx, dy: (CX - dy, CY + dx)
part("J5", "USB-C 6P 5V IN", "TYPE-C-31-M-17",
     [(n, a, net, *cc(3.18, dy), 0, (h, 1.6)) for n, a, net, dy, h in (("1", "VBUS", "VIN", -1.52, .8), ("1", "VBUS", "VIN", 1.52, .8), ("2", "GND", "GND", -2.75, .9),
      ("2", "GND", "GND", 2.75, .9), ("3", "CC1", "CC1", -.5, .7), ("4", "CC2", "CC2", .5, .7))] +
     [("2", "GND", "GND", *cc(dx, dy), 1, (1.1, 1.8)) for dx in (3.0, -.8) for dy in (-4.32, 4.32)],
     [("line", *cc(-2.5, -5.2), *cc(4.5, -5.2)), ("line", *cc(4.5, -5.2), *cc(4.5, 5.2)), ("line", *cc(4.5, 5.2), *cc(-2.5, 5.2))], (22, 2))
# 5.1k from each CC pin to GND: without them a USB-C charger gives no power
part("R2", "5.1k", "R_P7.62", row(10.5, 13, -P * 3, 0, [("1", "CC1"), ("2", "GND")], 0.8, 1.6), [rect(4.1, 12, 9.3, 14)], (3.2, 11))
part("R3", "5.1k", "R_P7.62", row(10.5, 17.2, -P * 3, 0, [("1", "CC2"), ("2", "GND")], 0.8, 1.6), [rect(4.1, 16.2, 9.3, 18.2)], (3.2, 15.2))
# copper drawn by hand next to the small USB-C pads: (net, layer, x1, y1, x2, y2, width); the router continues from PADS
F = lambda net, a, b, c, d, w: (net, 0, *cc(a, b), *cc(c, d), w)
FIXED = [F("VIN", 3.18, -1.52, 8.6, -1.52, .8), F("VIN", 3.18, 1.52, 8.6, 1.52, .8), F("VIN", 8.6, 1.52, 8.6, -1.52, 1.2),
         F("GND", 3.18, -2.75, 3.0, -4.32, .8), F("GND", 3.18, 2.75, 3.0, 4.32, .8),
         F("CC1", 3.18, -.5, 4.7, -.5, .3), F("CC1", 4.7, -.5, 5.2, -.35, .3), F("CC2", 3.18, .5, 6.4, .55, .3), F("CC2", 6.4, .55, 6.65, .35, .3)]
FIXVIA = [("CC1", *cc(5.2, -.35)), ("CC2", *cc(6.65, .35))]
# the motor current comes back through U2 GND: a wide strip and four vias into the bottom ground area
FIXED.append(("GND", 0, 33.74, 46.08, 39.6, 46.08, 1.8))
FIXVIA += [("GND", x, 46.08) for x in (36.6, 37.8, 39.0, 40.2)]
# mic-off slide switch, right angle (C&K JS202011AQN). ON feeds both mics; OFF ties their supply to GND through R4 (no hidden power through
# the signal pins, and no short if a switch bridges its contacts while moving) and tells the ESP32 on GPIO 21
part("SW1", "MIC OFF SWITCH DPDT", "SW_JS202011AQN", [(n, a, net, 36.5 - dx, 5.1 - dy, .9, 1.4) for n, a, net, dx, dy in (
      ("1", "ON_A", "3V3", 0, 0), ("2", "COM_A", "MIC_3V3", 2.5, 0), ("3", "OFF_A", "MIC_OFF", 5, 0), ("4", "OFF_B", "GND", 5, 3.3), ("5", "COM_B", "MIC_SW", 2.5, 3.3), ("6", "ON_B", "", 0, 3.3))],
     [("line", 29.5, 1.5, 29.5, 6.5), ("line", 29.5, 6.5, 38.5, 6.5), ("line", 38.5, 6.5, 38.5, 1.5)], (29.4, 7.6))
part("R4", "100R", "R_P7.62", row(30.5, 10.6, P * 3, 0, [("1", "MIC_OFF"), ("2", "GND")], 0.8, 1.6), [rect(31.7, 9.6, 36.9, 11.6)], (31.6, 12.7))
part("J6", "CLOCK DS3231 (optional)", "HDR_1x4", row(96, 24, 0, P, [("SCL", "RTC_SCL"), ("SDA", "RTC_SDA"), ("VCC", "3V3"), ("GND", "GND")]), [rect(94.6, 22.5, 97.4, 33.1)], (91.2, 21.4))
part("JP1", "USB POWER", "HDR_1x2", row(58.2, 14, 0, -P, [("1", "5V"), ("2", "ESP_5V")]), [rect(56.8, 10, 59.6, 15.5)], (54.6, 9))
part("F1", "PTC 3A hold", "PTC_P5.08", row(21.5, 14, P * 2, 0, [("1", "VIN"), ("2", "5V")], 1.1, 2.2), [rect(18.5, 12, 29.6, 16)], (18.5, 11))
part("D1", "1N5822", "DO201_P12.7", row(17.2, 22.3, -12.7, 0, [("K", "5V"), ("A", "GND")], 1.5, 2.8), [rect(6.3, 19.8, 15.4, 24.8), ("line", 14, 19.8, 14, 24.8)], (11.5, 26.1))
part("D2", "1N5822", "DO201_P12.7", row(53.5, 14.6, -12.7, 0, [("K", "ESP_5V"), ("A", "5V")], 1.5, 2.8), [rect(42.6, 12.1, 51.7, 17.1), ("line", 50.3, 12.1, 50.3, 17.1)], (42.6, 18.4))
part("C1", "1000uF 10V", "CP_D10_P5", row(25, 23.5, 5, 0, [("+", "5V"), ("-", "GND")], 1.0, 2.0), [circ(27.5, 23.5, 5.1)], (22.5, 17.5))
part("C2", "470uF 10V", "CP_D8_P3.5", row(39.5, 49, 3.5, 0, [("+", "5V"), ("-", "GND")], 0.9, 1.8), [circ(41.25, 49, 4.1)], (37.3, 54.2))
part("C3", "220uF 10V", "CP_D6.3_P2.5", row(54, 48, -2.5, 0, [("+", "5V"), ("-", "GND")], 0.9, 1.6), [circ(52.75, 48, 3.25)], (49.5, 52.3))
part("C4", "10uF 16V", "CP_D5_P2.5", row(92, 12, 2.5, 0, [("+", "3V3"), ("-", "GND")], 0.8, 1.5), [circ(93.25, 12, 2.6)], (90.6, 8.7))
part("C5", "100nF", "C_P5.08", row(27, 34.5, P * 2, 0, [("1", "5V"), ("2", "GND")], 0.8, 1.6), [rect(27, 33.2, 32.1, 35.8)], (26.5, 32.3))
part("C6", "100nF", "C_P5.08", row(58.6, 55.5, -P * 2, 0, [("1", "5V"), ("2", "GND")], 0.8, 1.6), [rect(53.5, 54.2, 58.6, 56.8)], (53, 58))
part("C7", "100nF", "C_P5.08", row(41, 61, P * 2, 0, [("1", "MIC_3V3"), ("2", "GND")], 0.8, 1.6), [rect(41, 59.7, 46.1, 62.3)], (40.4, 58.8))
part("C8", "100nF", "C_P5.08", row(30, 61, P * 2, 0, [("1", "CHEST_BTN"), ("2", "GND")], 0.8, 1.6), [rect(30, 59.7, 35.1, 62.3)], (29.4, 58.8))
part("C9", "100nF", "C_P5.08", row(92, 54.6, P * 2, 0, [("1", "RESET"), ("2", "GND")], 0.8, 1.6), [rect(92, 53.3, 97.1, 55.9)], (91.1, 57.6))   # keeps motor noise on the cable from resetting the ESP32
part("R1", "100k", "R_P7.62", row(14, 61, P * 3, 0, [("1", "MIC_SD"), ("2", "GND")], 0.8, 1.6), [rect(15.2, 60, 20.4, 62)], (14.6, 59))
BOTTOM = {}                                 # parts on the bottom side
POLY = [(0.5, 0.5), (W - .5, 0.5), (W - .5, H - .5), (90, H - .5), (90, 59), (61, 59), (61, H - .5), (0.5, H - .5)]   # ground areas, none under the antenna
TITLES, POS = {}, {}
HOLES = [(4, 4), (96, 4), (4, 71), (96, 71)]

# pin labels printed beside each pin: ref -> (dx, dy, rotation, justify)
LABEL = {"J9": (3, 0, 0, "left"), "J8": (2.8, 0, 0, "left"), "J3": (3, 0, 0, "left"), "J4": (3, 0, 0, "left"), "J6": (-1.8, 0, 0, "right"), **{k: (0, -3, 0, "") for k in ("J1", "J2", "J7")}, "U3": (0, -1.5, 90, "left")}
TEXT = [("HARIKSON MODULE BOARD V1.7", 76, 72.2, 1.1), ("ANTENNA THIS END", 75.4, 66.6, 1.0), ("W", 62.738, 54.6 + 3.4, .8), ("N", 65.278, 54.6 + 3.4, .8), ("USE ONE ROW:", 75.4, 61.8, .8), ("W = 25.4 mm   N = 22.86 mm", 75.4, 63.2, .8), ("USB THIS END", 76.5, 5.5, 1.0), ("FRONT (SPEAKER SIDE)", 76, 70, .8),
        ("Speaker wires go on", 48.4, 28, 0.8), ("the amplifier module", 48.4, 29.4, 0.8), ("JP1: ONLY IF TYPE-C IS EMPTY", 48.5, 20.8, 0.8), ("CHIP SIDE UP", 26.1, 46.5, 0.8), ("LABELS DOWN", 26.1, 48.1, 0.8), ("K", 14.7, 22.3, 0.8), ("K", 51, 14.6, 0.8), ("K", 12.34, 33.3, 0.8),
        ("DESIGNED BY", 18.2, 29.4, 1.1), ("NEURAVOLT TECHNOLOGY", 18.2, 31.6, 1.2), ("5V ONLY", 26, 4, 1.0), ("OFF", 28, 3, .8), ("ON", 39.8, 3, .8)]

# ---- checks on the netlist ----
nets, allp, TOP = {}, [], set()
def netlist():
    nets.clear()
    for ref, p in parts.items():
        for n, name, net, x, y, d, s in p["pins"]:
            if net: nets.setdefault(net, []).append((ref, n, x, y, s))
    for net, l in nets.items(): assert len({r for r, *_ in l}) > 1, f"{net} goes nowhere"
    # pin 1 is square: its corners reach 1.42 x further than a round pad
    allp.clear(); TOP.clear()                      # a long pad counts as 3 circles; TOP: pads that exist on the top side only
    for ref, p in parts.items():
        for n, _, net, x, y, d, s in p["pins"]:
            if isinstance(s, tuple):
                m = min(s)
                for k in (-1, 0, 1): allp.append((ref, n, net, x + k * (s[0] - m) / 2, y + k * (s[1] - m) / 2, m)); TOP.update([allp[-1][3:5]] if not d else [])
            else: allp.append((ref, n, net, x, y, s * 1.42 if n == "1" else s))
    for i, a in enumerate(allp):
        assert a[5] / 2 + .8 < a[3] < W - a[5] / 2 - .8 and a[5] / 2 + .8 < a[4] < H - a[5] / 2 - .8, a
        for hx, hy in HOLES: assert math.hypot(a[3] - hx, a[4] - hy) > a[5] / 2 + 3.2, ("hole", a)
        for b in allp[i + 1:]: assert a[0] == b[0] == "J5" or math.hypot(a[3] - b[3], a[4] - b[4]) >= (a[5] + b[5]) / 2 + .25, (a, b)
    global NX, NY, XX, YY
    NX, NY = int(W / G) + 1, int(H / G) + 1
    XX, YY = np.meshgrid(np.arange(NX) * G, np.arange(NY) * G, indexing="ij")

# ---- router: A* on a 0.254 mm grid, 2 layers ----
G, CLR = 0.254, 0.25
netlist()
WIDTH = {"GND": 0.8, "3V3": 0.6, "5V": 2.0, "VIN": 2.4, "ESP_5V": 1.2, "LED_5V": .8, "MIC_3V3": .6, "CC1": .3, "CC2": .3, "MOUTH_A": 1.2, "MOUTH_B": 1.2, "HAND_A": 1.2, "HAND_B": 1.2}
VIA, VDR = 1.0, 0.55                     # EasyEDA's import rules want holes over 0.5 mm
tracks, vias = [], []                       # (net, layer, x1, y1, x2, y2, w), (net, x, y)
def seg_dist(x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1; L = dx * dx + dy * dy
    t = np.clip(((XX - x1) * dx + (YY - y1) * dy) / L, 0, 1) if L else 0
    return np.hypot(XX - x1 - t * dx, YY - y1 - t * dy)
def free_space(net):
    """distance from every grid point to the nearest foreign copper, per layer"""
    edge = np.minimum(np.minimum(XX, W - XX), np.minimum(YY, H - YY)) - 0.25
    f = [edge.copy(), edge.copy()]
    for hx, hy in HOLES:
        for k in (0, 1): f[k] = np.minimum(f[k], np.hypot(XX - hx, YY - hy) - 2.8)
    ant = np.where((XX > 61) & (XX < 90) & (YY > 59), -1.0, 99.0)   # nothing under the antenna
    for k in (0, 1): f[k] = np.minimum(f[k], ant)
    for ref, n, nt, x, y, s in allp:
        if nt != net or not nt:
            for k in (0, 1): f[k] = np.minimum(f[k], np.hypot(XX - x, YY - y) - s / 2)
    for nt, k, x1, y1, x2, y2, w in tracks:
        if nt != net: f[k] = np.minimum(f[k], seg_dist(x1, y1, x2, y2) - w / 2)
    for nt, x, y in vias:
        if nt != net:
            for k in (0, 1): f[k] = np.minimum(f[k], np.hypot(XX - x, YY - y) - VIA / 2)
    return f
PADS = {"VIN": [(*cc(8.6, 0), 1.2), (21.5, 14, 2.2)], "CC1": [(*cc(5.2, -.35), 1.0), (10.5, 13, 1.6)], "CC2": [(*cc(6.65, .35), 1.0), (10.5, 17.2, 1.6)],
        "GND": [(x, y, s if not isinstance(s, tuple) else min(s)) for r, n, x, y, s in nets["GND"] if (x, y) not in TOP]}
def route(net):
    w = WIDTH.get(net, 0.35); f = free_space(net)
    pads = PADS.get(net) or [(x, y, s) for _, _, x, y, s in nets[net]]
    cell = lambda x, y: (round(x / G), round(y / G))
    while True:
        ok = [a > w / 2 + CLR + 0.03 for a in f]
        for x, y, s in pads:                      # leaving a pad is always allowed inside its own copper
            m = np.hypot(XX - x, YY - y) <= max(s / 2 - w / 2, 0.2)
            for k in (0, 1): ok[k] |= m
        break
    vok = (np.minimum(f[0], f[1]) > VIA / 2 + CLR + 0.03)
    for ref, n, nt, x, y, s in allp: vok &= np.hypot(XX - x, YY - y) > s / 2 + VIA / 2 + .2
    tree = {(k, *cell(*pads[0][:2])) for k in ((0,) if net == "VIN" else (0, 1))}    # the USB-C copper is on top only
    todo = [p for p in pads[1:]]
    while todo:
        goal = {(k, *cell(x, y)): (x, y, s) for x, y, s in todo for k in (0, 1)}
        gx = np.array([g[1] for g in goal]); gy = np.array([g[2] for g in goal])
        h = lambda i, j: float(np.min(np.maximum(abs(gx - i), abs(gy - j)) + .414 * np.minimum(abs(gx - i), abs(gy - j))))
        q = [(h(i, j), 0.0, (k, i, j), None) for k, i, j in tree]; heapq.heapify(q); came, hit = {}, None
        while q:
            _, c, s, pr = heapq.heappop(q)
            if s in came: continue
            came[s] = pr
            if s in goal: hit = s; break
            k, i, j = s
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    a, b = i + di, j + dj
                    if (di or dj) and 0 <= a < NX and 0 <= b < NY and ok[k][a, b] and (k, a, b) not in came:
                        st = math.hypot(di, dj)
                        bias = 1.12 if (dj if k == 0 else di) else 1.0     # top prefers horizontal, bottom vertical
                        turn = .3 if pr and pr[0] == k and (i - pr[1], j - pr[2]) != (di, dj) else 0
                        heapq.heappush(q, (c + st * bias + turn + h(a, b), c + st * bias + turn, (k, a, b), s))
            if vok[i, j] and (1 - k, i, j) not in came:
                heapq.heappush(q, (c + 8 + h(i, j), c + 8, (1 - k, i, j), s))
        if not hit: raise RuntimeError(f"cannot route {net}: {len(todo)} pads left")
        path = [hit]
        while came[path[-1]]: path.append(came[path[-1]])
        path.reverse(); tree |= set(path)
        gx_, gy_, _ = goal[hit]
        tree |= {(k, *cell(gx_, gy_)) for k in (0, 1)}
        todo = [p for p in todo if p[:2] != (gx_, gy_)]
        xy = {cell(x, y): (x, y) for x, y, _ in pads}
        pt = lambda s: xy.get((s[1], s[2]), (s[1] * G, s[2] * G))
        a = path[0]; last = None
        for p, n in zip(path, path[1:]):
            if p[0] != n[0]:
                if pt(a) != pt(p): tracks.append((net, a[0], *pt(a), *pt(p), w))
                if (p[1], p[2]) not in xy: vias.append((net, p[1] * G, p[2] * G))
                a, last = n, None; continue
            d = (n[1] - p[1], n[2] - p[2])
            if last and d != last: tracks.append((net, a[0], *pt(a), *pt(p), w)); a = p
            last = d
        if pt(a) != pt(path[-1]): tracks.append((net, a[0], *pt(a), *pt(path[-1]), w))
ORDER = ["VIN", "CC1", "CC2", "5V", "ESP_5V", "MOUTH_A", "MOUTH_B", "HAND_A", "HAND_B", "SPK_DIN", "SPK_BCLK", "SPK_LRC", "MIC_SCK", "MIC_WS", "MIC_SD",
         "MOUTH_IN1", "MOUTH_IN2", "HAND_IN3", "HAND_IN4", "MOTOR_EEP", "RTC_SDA", "RTC_SCL", "CHEST_BTN", "VOL_UP", "VOL_DOWN", "LED_5V", "LED_DATA", "LED_SIG", "RESET", "MIC_SW", "MIC_OFF", "MIC_3V3", "3V3", "GND"]
def route_all():
    assert set(ORDER) == set(nets)
    order = list(ORDER)
    for attempt in range(25):                # a net that fails goes to the front and everything is routed again
        tracks[:] = FIXED; vias[:] = FIXVIA
        for n in order:
            try: route(n)
            except RuntimeError as e: print(" ", e); order.remove(n); order.insert(0, n); break
        else: return print(f"routed {len(order)} nets in {attempt + 1} tries, {len(tracks)} tracks, {len(vias)} vias")
    sys.exit("routing failed")

# ---- own check: every net joined, nothing closer than 0.2 mm ----
def check():
    def pts(t): n = max(2, int(math.hypot(t[4] - t[2], t[5] - t[3]) / .1)); return np.stack([np.linspace(t[2], t[4], n), np.linspace(t[3], t[5], n)], 1)
    items = [(t[0], {t[1]}, pts(t), t[6] / 2) for t in tracks] + [(n, {0, 1}, np.array([[x, y]]), VIA / 2) for n, x, y in vias]
    items += [(nt or f"nc{i}", {0} if (x, y) in TOP else {0, 1}, np.array([[x, y]]), s / 2) for i, (r, n, nt, x, y, s) in enumerate(allp)]
    up = list(range(len(items)))
    def find(i):
        while up[i] != i: i = up[i]
        return i
    worst = 9
    for i, a in enumerate(items):
        for j in range(i):
            b = items[j]
            if not a[1] & b[1]: continue
            d = np.sqrt(((a[2][:, None] - b[2][None]) ** 2).sum(2)).min() - a[3] - b[3]
            if a[0] == b[0]:
                if d < 0: up[find(i)] = find(j)
            else: worst = min(worst, d)
    for net in nets: assert len({find(i) for i, it in enumerate(items) if it[0] == net}) == 1, f"{net} is broken"
    assert worst >= 0.2, f"gap {worst:.3f}"
    print(f"own check: {len(nets)} nets joined, smallest gap {worst:.2f} mm")

# ---- KiCad files ----
uid = lambda *a: str(uuid.uuid5(uuid.NAMESPACE_URL, NAME.split("_module")[0] + "/" + "/".join(map(str, a))))
OX, OY = 50, 40
def pcb():
    num = {n: i + 1 for i, n in enumerate(sorted(nets))}
    o = ['(kicad_pcb (version 20211014) (generator pcbnew)', ' (general (thickness 1.6))', ' (paper "A4")',
         ' (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (36 "B.SilkS" user "B.Silkscreen") (37 "F.SilkS" user "F.Silkscreen") (38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user) (46 "B.CrtYd" user "B.Courtyard") (47 "F.CrtYd" user "F.Courtyard") (48 "B.Fab" user) (49 "F.Fab" user))',
         ' (setup (pad_to_mask_clearance 0.05))', ' (net 0 "")'] + [f' (net {i} "{n}")' for n, i in num.items()]
    eff = lambda s, j="": f'(effects (font (size {s} {s}) (thickness {max(.12, s * .15):.3f})){f" (justify {j})" if j else ""})'
    for ref, p in parts.items():
        first_line = len(o)
        x0, y0 = p["pins"][0][3:5]; R = lambda x, y: f"{x - x0:.3f} {y - y0:.3f}"
        o.append(f' (footprint "Harikson:{p["fp"]}" (layer "F.Cu") (tedit 0) (tstamp {uid(ref)}) (at {x0 + OX:.3f} {y0 + OY:.3f}) (path "/{uid("sym", ref)}") (attr through_hole)')
        o.append(f'  (fp_text reference "{ref}" (at {R(*p["at"])}) (layer "F.SilkS") {eff(.9, "left")} (tstamp {uid(ref, "r")}))')
        o.append(f'  (fp_text value "{p["value"]}" (at {R(p["at"][0], p["at"][1])}) (layer "F.Fab") {eff(.9, "left")} (tstamp {uid(ref, "v")}))')
        for i, s in enumerate(p["shapes"]):
            t = f'(layer "F.SilkS") (width 0.15) (tstamp {uid(ref, "s", i)})'
            if s[0] == "circ": o.append(f'  (fp_circle (center {R(s[1], s[2])}) (end {R(s[1] + s[3], s[2])}) (layer "F.SilkS") (width 0.15) (fill none) (tstamp {uid(ref, "s", i)}))')
            else:
                x1, y1, x2, y2 = s[1:]
                lines = [(x1, y1, x2, y2)] if s[0] == "line" else [(x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)]
                o += [f'  (fp_line (start {R(a, b)}) (end {R(c, d)}) (layer "F.SilkS") (width 0.15) (tstamp {uid(ref, "s", i, k)}))' for k, (a, b, c, d) in enumerate(lines)]
        for i, (n, name, net, x, y, d, s) in enumerate(p["pins"]):
            if isinstance(s, tuple):
                kind = f'thru_hole oval (at {R(x, y)}) (size {s[0]} {s[1]}) (drill oval {max(s[0] - .5, .6):.1f} {max(s[1] - .5, .6):.1f}) (layers *.Cu *.Mask)' if d else f'smd roundrect (at {R(x, y)}) (size {s[0]} {s[1]}) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25)'
                o.append(f'  (pad "{n}" {kind} (net {num[net]} "{net}") (tstamp {uid(ref, "p", i)}))'); continue
            o.append(f'  (pad "{n}" thru_hole {"rect" if n == "1" else "circle"} (at {R(x, y)}) (size {s} {s}) (drill {d}) (layers *.Cu *.Mask)' + (f' (net {num[net]} "{net}")' if net else "") + f' (tstamp {uid(ref, "p", i)}))')
        o.append(" )")
        if ref in BOTTOM: o[first_line:] = [l.replace('"F.', '"B.').replace("(justify left)", "(justify left mirror)") for l in o[first_line:]]
    for i, (x, y) in enumerate(HOLES):      # 3.2 mm for M3 screws, cut as part of the board outline
        o.append(f' (gr_circle (center {x + OX} {y + OY}) (end {x + OX + 1.6} {y + OY}) (layer "Edge.Cuts") (width 0.1) (fill none) (tstamp {uid("h", i)}))')
    texts = list(TEXT)
    for ref, p in parts.items():
        if ref in LABEL:
            dx, dy, r, j = LABEL[ref]
            texts += [(name, x + dx, y + dy, .8, j, r) for n, name, net, x, y, d, s in p["pins"]]
    for n, name, net, x, y, d, s in parts.get("U1", {"pins": ()})["pins"]:          # inside the module outline, beside the pins
        if int(n) <= 22: texts.append((name, x - 1.3, y, .8, "right"))
        elif x > EX - 24: texts.append((name, x + 1.3, y, .8, "left"))
    for n, name, net, x, y, d, s in parts.get("U2", {"pins": ()})["pins"]: texts.append((name, x + (1.3 if int(n) < 7 else -1.3), y, .8, "left" if int(n) < 7 else "right"))
    title = TITLES or {"J1": "MIC 1 INMP441", "J2": "MIC 2 INMP441", "J3": "MOUTH MOTOR", "J4": "HAND MOTOR", "J5": "TYPE-C", "J6": "CLOCK", "J7": "BUTTON", "JP1": "USB", "SW1": "MIC SWITCH", "J8": "BUTTONS", "J9": "LIGHT",
             "U1": "ESP32-S3 N16R8", "U2": "HW-627", "U3": "MAX98357A", "F1": "PTC 3A", **{r: p["value"] for r, p in parts.items() if r[0] in "RCD"}}
    texts += [(t, parts[r]["at"][0] + len(r) * .85 + .6, parts[r]["at"][1], .8, "left") for r, t in title.items() if r not in BOTTOM]
    for r in [c for c in ("C1", "C2", "C3", "C4") if c in parts]: n, _, _, x, y, _, s = parts[r]["pins"][0]; texts.append(("+", x - s / 2 - .5, y - 1.2, 1.0))
    for i, t in enumerate(texts): o.append(f' (gr_text "{t[0]}" (at {t[1] + OX:.3f} {t[2] + OY:.3f} {t[5] if len(t) > 5 else 0}) (layer "{"B" if len(t) > 6 else "F"}.SilkS") (tstamp {uid("t", i)}) {eff(t[3], (t[4] if len(t) > 4 else "") + (" mirror" if len(t) > 6 else ""))})')
    for i, (a, b, c, d) in enumerate([(0, 0, W, 0), (W, 0, W, H), (W, H, 0, H), (0, H, 0, 0)]):
        o.append(f' (gr_line (start {a + OX} {b + OY}) (end {c + OX} {d + OY}) (layer "Edge.Cuts") (width 0.1) (tstamp {uid("e", i)}))')
    for i, (n, k, x1, y1, x2, y2, w) in enumerate(tracks):
        o.append(f' (segment (start {x1 + OX:.3f} {y1 + OY:.3f}) (end {x2 + OX:.3f} {y2 + OY:.3f}) (width {w}) (layer "{["F.Cu", "B.Cu"][k]}") (net {num[n]}) (tstamp {uid("tr", i)}))')
    for i, (n, x, y) in enumerate(vias): o.append(f' (via (at {x + OX:.3f} {y + OY:.3f}) (size {VIA}) (drill {VDR}) (layers "F.Cu" "B.Cu") (net {num[n]}) (tstamp {uid("vi", i)}))')
    for k, l in enumerate(("F.Cu", "B.Cu")):
        o.append(f' (zone (net {num["GND"]}) (net_name "GND") (layer "{l}") (tstamp {uid("z", k)}) (hatch edge 0.5) (connect_pads (clearance 0.3)) (min_thickness 0.25) (filled_areas_thickness no) (fill yes (thermal_gap 0.4) (thermal_bridge_width 0.6)) (polygon (pts ' + " ".join(f"(xy {x + OX} {y + OY})" for x, y in POLY) + ")))")
    return "\n".join(o) + "\n)\n"

def sch():
    lib, sym, lab = [], [], []
    pos = POS or {"U1": (150, 100), "U2": (235, 60), "U3": (235, 110), "J1": (45, 45), "J2": (45, 75), "J6": (45, 102), "R1": (45, 122), "J7": (45, 138), "J3": (330, 50), "J4": (330, 70),
           "SW1": (330, 150), "R4": (330, 175), "J9": (150, 225), "D3": (150, 245), "R5": (235, 230), "J8": (330, 195), "C9": (45, 245), "C8": (330, 215), "J5": (45, 160), "R2": (90, 155), "R3": (90, 170), "F1": (45, 185), "D1": (45, 205), "C1": (45, 225), "D2": (150, 185), "JP1": (150, 205), "C2": (235, 150), "C5": (235, 170), "C3": (235, 190), "C6": (235, 210), "C4": (330, 100), "C7": (330, 120)}
    g = 1.27
    for ref, p in parts.items():
        seen, pins = set(), []
        for n, name, net, *_ in p["pins"]:
            if n not in seen: seen.add(n); pins.append((n, name, net))
        split = 22 if ref == "U1" else 6 if ref == "U2" else (len(pins) if len(pins) > 2 else 1)
        L, Rr = pins[:split], pins[split:]; hgt = max(len(L), len(Rr)) * 2.54 / 2 + 1.27; hgt = math.ceil(hgt / g) * g; wid = 12.7 if len(pins) > 7 else 7.62
        top = math.floor((hgt - 2.54) / g) * g
        x0, y0 = (round(v / g) * g for v in pos[ref]); s = [f'  (symbol "Harikson:{ref}" (pin_names (offset 0.5)) (in_bom yes) (on_board yes)',
             f'   (property "Reference" "{"".join(c for c in ref if c.isalpha())}" (id 0) (at 0 {hgt + 1.27} 0) (effects (font (size 1.27 1.27))))', f'   (property "Value" "{p["value"]}" (id 1) (at 0 {-hgt - 1.27} 0) (effects (font (size 1.27 1.27))))',
             f'   (property "Footprint" "Harikson:{p["fp"]}" (id 2) (at 0 0 0) (effects (font (size 1.27 1.27)) hide))', '   (property "Datasheet" "" (id 3) (at 0 0 0) (effects (font (size 1.27 1.27)) hide))',
             f'   (symbol "{ref}_0_1" (rectangle (start {-wid} {hgt}) (end {wid} {-hgt}) (stroke (width 0.254) (type default)) (fill (type background))))', f'   (symbol "{ref}_1_1"']
        for side, l in ((-1, L), (1, Rr)):
            for i, (n, name, net) in enumerate(l):
                px, py = side * (wid + 2.54), top - 2.54 * i
                s.append(f'    (pin passive line (at {px} {py:.2f} {0 if side < 0 else 180}) (length 2.54) (name "{name}" (effects (font (size 1 1)))) (number "{n}" (effects (font (size 1 1)))))')
                X, Y = x0 + px, y0 - py; e = X + side * 5.08
                if net:
                    lab.append(f' (wire (pts (xy {X:.2f} {Y:.2f}) (xy {e:.2f} {Y:.2f})) (stroke (width 0) (type default)) (uuid {uid("w", ref, n)}))')
                    lab.append(f' (global_label "{net}" (shape passive) (at {e:.2f} {Y:.2f} {180 if side < 0 else 0}) (effects (font (size 1.1 1.1)) (justify {"right" if side < 0 else "left"})) (uuid {uid("l", ref, n)}))')
                else: lab.append(f' (no_connect (at {X:.2f} {Y:.2f}) (uuid {uid("n", ref, n)}))')
        lib.append("\n".join(s) + "\n   )\n  )")
        sym.append(f' (symbol (lib_id "Harikson:{ref}") (at {x0:.2f} {y0:.2f} 0) (unit 1) (in_bom yes) (on_board yes) (uuid {uid("sym", ref)})\n  (property "Reference" "{ref}" (id 0) (at {x0:.2f} {y0 - hgt - 1.27:.2f} 0) (effects (font (size 1.27 1.27))))\n  (property "Value" "{p["value"]}" (id 1) (at {x0:.2f} {y0 + hgt + 1.27:.2f} 0) (effects (font (size 1.27 1.27))))\n  (property "Footprint" "Harikson:{p["fp"]}" (id 2) (at {x0:.2f} {y0:.2f} 0) (effects (font (size 1.27 1.27)) hide))\n  (property "Datasheet" "" (id 3) (at {x0:.2f} {y0:.2f} 0) (effects (font (size 1.27 1.27)) hide))\n' +
                   "\n".join(f'  (pin "{n}" (uuid {uid("pin", ref, n)}))' for n, *_ in pins) + "\n )")
    inst = "\n".join(f'  (path "/{uid("sym", r)}" (reference "{r}") (unit 1) (value "{p["value"]}") (footprint "Harikson:{p["fp"]}"))' for r, p in parts.items())
    return f'(kicad_sch (version 20211123) (generator eeschema)\n (uuid {uid("root")})\n (paper "A3")\n (title_block (title "{TITLE}") (rev "{REV}"))\n (lib_symbols\n' + "\n".join(lib) + "\n )\n" + "\n".join(lab + sym) + f'\n (sheet_instances (path "/" (page "1")))\n (symbol_instances\n{inst}\n )\n)\n'

def build(out):
    os.makedirs(out, exist_ok=True)
    route_all(); check()
    files = {NAME + ".kicad_pcb": pcb(), NAME + ".kicad_sch": sch(), NAME + ".kicad_pro": '{"meta":{"filename":"%s.kicad_pro","version":1},"board":{},"schematic":{},"sheets":[["%s",""]]}' % (NAME, uid("root"))}
    for n, t in files.items():
        assert t.count("(") == t.count(")") or n.endswith("pro"), n
        open(os.path.join(out, n), "w").write(t)
    with zipfile.ZipFile(os.path.join(out, NAME + "_kicad.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for n in files: z.write(os.path.join(out, n), n)

if __name__ == "__main__": build(sys.argv[1])
