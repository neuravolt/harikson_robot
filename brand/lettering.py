"""Harikson lettering, drawn to match the doorway H. Run it to rebuild every SVG in this folder.
Heights: H 6..94, small letters 32..94, stems 23 wide. Each point is (x, y, corner radius)."""
import math, os
INK, WHITE, BLUE, LIGHT = '#15142b', '#ffffff', '#1b4fd6', '#6f9bff'

def path(pts):
    """Closed outline with rounded corners, as lines and cubic curves only."""
    out, n = [], len(pts)
    for i, (x, y, r) in enumerate(pts):
        (ax, ay, _), (bx, by, _) = pts[i - 1], pts[(i + 1) % n]
        la, lb = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
        u, v = ((ax - x) / la, (ay - y) / la), ((bx - x) / lb, (by - y) / lb)
        ang = math.acos(max(-1, min(1, u[0] * v[0] + u[1] * v[1])))
        d, h = r / math.tan(ang / 2), r * 4 / 3 * math.tan((math.pi - ang) / 4)
        p, q = (x + u[0] * d, y + u[1] * d), (x + v[0] * d, y + v[1] * d)
        c, e = (p[0] - u[0] * h, p[1] - u[1] * h), (q[0] - v[0] * h, q[1] - v[1] * h)
        out.append(f"{'L' if out else 'M'}{p[0]:.2f} {p[1]:.2f}C{c[0]:.2f} {c[1]:.2f} {e[0]:.2f} {e[1]:.2f} {q[0]:.2f} {q[1]:.2f}")
    return ''.join(out) + 'Z'

def dot(cx, cy, r): return path([(cx - r, cy - r, r), (cx + r, cy - r, r), (cx + r, cy + r, r), (cx - r, cy + r, r)])
def hole(x, y, X, Y, r): return [(x, y, r), (x, Y, r), (X, Y, r), (X, y, r)]  # drawn the other way round, so it cuts

LETTERS = {  # letter: (width, outlines)
    'H': (88, [[(0, 6, 16), (28, 6, 8), (28, 42, 15.9), (60, 42, 15.9), (60, 6, 8), (88, 6, 16), (88, 94, 8), (60, 94, 8), (60, 58, 15.9), (28, 58, 15.9), (28, 94, 8), (0, 94, 8)]]),
    'a': (65, [[(0, 32, 29), (65, 32, 7), (65, 94, 7), (0, 94, 29)], hole(22, 51, 42, 75, 9.9)]),
    'r': (43, [[(0, 32, 7), (43, 32, 7), (43, 52, 7), (23, 52, 9), (23, 94, 7), (0, 94, 7)]]),
    'i': (23, [[(0, 32, 7), (23, 32, 7), (23, 94, 7), (0, 94, 7)]]),
    'k': (66, [[(0, 6, 7), (23, 6, 7), (23, 50, 1), (37, 32, 6), (64, 32, 6), (42, 61, 3), (66, 94, 6), (39, 94, 6), (23, 72, 1), (23, 94, 7), (0, 94, 7)]]),
    's': (56, [[(0, 32, 19.4), (53, 32, 6), (53, 48, 6), (22, 48, 3.4), (22, 55, 3.4), (56, 55, 19.4), (56, 94, 19.4), (3, 94, 6), (3, 78, 6), (34, 78, 3.4), (34, 71, 3.4), (0, 71, 19.4)]]),
    'o': (66, [[(0, 32, 30), (66, 32, 30), (66, 94, 30), (0, 94, 30)], hole(22, 51, 44, 75, 10.9)]),
    'n': (66, [[(0, 32, 7), (66, 32, 29), (66, 94, 7), (43, 94, 7), (43, 51, 9.9), (23, 51, 9.9), (23, 94, 7), (0, 94, 7)]]),
}
KERN = {'Ha': 10, 'ri': 6, 'ks': 2}
def word():
    """[(part, svg path)] and the full width. The two lights are parts of their own."""
    x, parts, w = 0, [], 'Harikson'
    for i, ch in enumerate(w):
        width, shapes = LETTERS[ch]
        parts.append((ch, ''.join(path([(a + x, b, r) for a, b, r in s]) for s in shapes)))
        if ch == 'H': parts.append(('light', dot(x + 44, 20, 11)))
        if ch == 'i': parts.append(('light', dot(x + 11.5, 15.5, 11)))
        x += width + KERN.get(w[i:i + 2], 8)
    return parts, x - 8

def svg(ink, light, only_h=False, pad=0):
    parts, w = word()
    if only_h: parts, w = parts[:2], 88
    body = ''.join(f'<path d="{d}" fill="{light if n == "light" else ink}"/>' for n, d in parts)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-pad} {4-pad} {w+2*pad:.0f} {92+2*pad}">{body}</svg>\n'

if __name__ == '__main__':
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    for name, ink, light in (('on-light', INK, BLUE), ('on-dark', WHITE, LIGHT), ('black', '#000', '#000'), ('white', '#fff', '#fff')):
        open(f'harikson-logo-{name}.svg', 'w').write(svg(ink, light))
