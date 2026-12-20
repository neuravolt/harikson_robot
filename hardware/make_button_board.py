"""Harikson button board (volume -, volume +, reset) for the right side wall. Uses the writers and router of make_board.py.
Run: python3 make_button_board.py <output folder>.   Seen from outside the box: x = 0 is the FRONT end."""
import sys
import make_board as M

M.W, M.H, M.NAME, M.TITLE, M.REV = 70.0, 16.0, "harikson_button_board", "Harikson button board", "1.0"
M.HOLES[:] = [(4, 8), (66, 8)]
M.POLY[:] = [(.5, .5), (69.5, .5), (69.5, 15.5), (.5, 15.5)]
M.parts.clear(); M.PADS.clear(); M.LABEL.clear(); M.FIXED.clear(); M.FIXVIA.clear()
# ordinary 6 x 6 mm button with 4 legs: the two legs 6.5 mm apart are one contact, the rows 4.5 mm apart open and close
def button(ref, value, cx, net, sig):
    M.part(ref, value, "SW_PUSH_6x6", [(n, nm, t, cx + dx, 8 + dy, 1.1, 1.9) for n, nm, t, dy in (("1", sig, net, -2.25), ("2", "GND", "GND", 2.25)) for dx in (-3.25, 3.25)],
           [M.rect(cx - 2.0, 5, cx + 2.0, 11), M.circ(cx, 8, 1.75)], (cx - 4.4, 13.6))
button("SW1", "VOL - (6x6x8.5)", 17, "VOL_DOWN", "V-")
button("SW2", "VOL + (6x6x8.5)", 32, "VOL_UP", "V+")
button("SW3", "RESET (6x6x5)", 53, "RESET", "RST")
# the cable socket sits on the inner side (bottom), so pin 1 is on the right when seen from the buttons
M.part("J1", "TO MAIN BOARD J8", "JST_XH_B4B", M.row(46.25, 8, -2.5, 0, [("V+", "VOL_UP"), ("V-", "VOL_DOWN"), ("RST", "RESET"), ("GND", "GND")]), [M.rect(36.3, 5.65, 48.7, 11.4)], (48.6, 3.2))
M.BOTTOM["J1"] = 1
M.TITLES.update(SW1="VOL -", SW2="VOL +", SW3="RESET")
M.POS.update(SW1=(60, 50), SW2=(60, 80), SW3=(60, 110), J1=(150, 80))
M.TEXT[:] = [("HARIKSON BUTTONS V1.0", 24.5, 2.2, 1.0), ("FRONT", 10, 8, 1.0, "", 90), ("BACK", 60.5, 8, 1.0, "", 90), ("NEURAVOLT TECHNOLOGY", 50, 2.2, .8),
             ("HARIKSON BUTTONS V1.0", 20, 8, 1.0, "", 0, "B"), ("TO MAIN BOARD J8", 42.5, 13.6, .9, "", 0, "B")] + \
            [(nm, x, 4.2, .8, "", 0, "B") for _, nm, _, x, *_ in M.parts["J1"]["pins"]]
M.ORDER[:] = ["VOL_DOWN", "VOL_UP", "RESET", "GND"]
M.netlist()
if __name__ == "__main__": M.build(sys.argv[1])
