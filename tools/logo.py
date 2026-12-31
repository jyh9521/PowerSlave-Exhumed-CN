"""Draw assets/logo-zh-CN.png. Only needed after changing the letter shapes, takes a few minutes.

Gold letters with a blue left facet and a deep shadow, under a scratched pink second line.
"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent.parent
S = 12  # pixels per unit; the main letters are 100 units high
PADX, PADY = 26, 16


# ---------- main letters, 100 units high; every item is one polygon
def dg(a, b, y0, c, d, y1):
    return [(a, y0), (b, y0), (d, y1), (c, y1)]


LI = (
    108,
    [
        [(-9, 21), (106, 21), (106, 100), (58, 100), (52, 85), (88, 85), (88, 37), (0, 37), (0, 30)],
        [(34, 0), (60, 0), (60, 42), (57, 56), (21, 100), (0, 100), (40, 51), (43, 40), (43, 9)],
    ],
)
ZHI = (
    114,
    [
        [(40, 0), (64, 0), (76, 16), (52, 16)],
        [(-3, 24), (102, 24), (102, 38), (27, 100), (2, 100), (76, 39), (6, 39), (6, 33)],
        [(17, 65), (36, 65), (55, 84), (118, 84), (110, 100), (47, 100), (17, 73)],
    ],
)
NU = (
    136,
    [
        [(-6, 24), (70, 24), (70, 39), (66, 49), (21, 100), (-1, 100), (48, 46), (51, 39), (3, 39), (3, 33)],
        [(16, 0), (40, 0), (24, 55), (66, 100), (42, 100), (5, 60), (21, 9)],
        [(70, 4), (134, 4), (134, 20), (90, 100), (69, 100), (114, 19), (79, 19), (79, 13)],
        dg(76, 94, 32, 116, 138, 100),
    ],
)
PU = (
    106,
    [
        [(18, 0), (45, 0), (37, 24), (37, 100), (19, 100), (19, 54), (12, 62), (-3, 62), (25, 9)],
        [(48, 0), (76, 0), (76, 30), (108, 56), (108, 77), (76, 51), (76, 100), (57, 100), (57, 9)],
    ],
)
GAP = 9
W = sum(g[0] for g in (LI, ZHI, NU, PU)) + GAP * 3
CW, CH = int((W + 2 * PADX) * S), int((100 + 2 * PADY + 80) * S)


def blank():
    return Image.new('L', (CW, CH), 0)


G = blank()
d = ImageDraw.Draw(G)
x = PADX
for w, ps in (LI, ZHI, NU, PU):
    for p in ps:
        d.polygon([((x + a) * S, (PADY + b) * S) for a, b in p], fill=255)
    x += w + GAP
G = np.array(G) > 0


def shift(m, dx, dy):
    o = np.zeros_like(m)
    h, w = m.shape
    dx, dy = int(round(dx)), int(round(dy))
    o[max(0, dy) : h + min(0, dy), max(0, dx) : w + min(0, dx)] = m[
        max(0, -dy) : h + min(0, -dy), max(0, -dx) : w + min(0, -dx)
    ]
    return o


def sweep(m, dx, dy):
    n = int(max(abs(dx), abs(dy)) // 3) + 1
    o = m.copy()
    for i in range(1, n + 1):
        o |= shift(m, dx * i / n, dy * i / n)
    return o


def grow(m, r):
    return nd.distance_transform_edt(~m) <= r


def aa(m, s=1.2):
    return nd.gaussian_filter(m.astype(np.float32), s)


def noise(sc, seed, ax=(1, 1)):
    r = np.random.default_rng(seed)
    h, w = int(CH / sc / ax[0]) + 3, int(CW / sc / ax[1]) + 3
    n = np.array(Image.fromarray(r.random((h, w)).astype(np.float32)).resize((CW, CH), 3))
    return (n - 0.5) * 2


yy, xx = np.mgrid[0:CH, 0:CW].astype(np.float32)


def crumple(cell, seed, k=1.0):
    """Facets of folded papyrus: random plane per slanted cell, returns shade and distance to the fold."""
    r = np.random.default_rng(seed)
    n = int(CW * CH / (cell * cell * S * S))
    wx = xx + noise(5 * S, seed + 1) * 1.3 * S
    wy = yy + noise(5 * S, seed + 2) * 1.3 * S
    u = (wx * 0.8 - wy * 0.6) * 0.42
    v = wx * 0.6 + wy * 0.8  # cells stretched along the up-right diagonal
    pts = np.c_[r.uniform(u.min(), u.max(), n * 2), r.uniform(v.min(), v.max(), n * 2)]
    dd, ii = cKDTree(pts).query(np.c_[u[::3, ::3].ravel(), v[::3, ::3].ravel()], k=2)
    sh = u[::3, ::3].shape
    g = r.normal(0, 1, (len(pts), 3))
    a = ii[:, 0]
    du = u[::3, ::3].ravel() - pts[a, 0]
    dv = v[::3, ::3].ravel() - pts[a, 1]
    s = (g[a, 0] * 0.55 + (g[a, 1] * du + g[a, 2] * dv) / (cell * S)).reshape(sh)
    e = (dd[:, 1] - dd[:, 0]).reshape(sh)
    up = lambda q: np.array(Image.fromarray(q.astype(np.float32)).resize((CW, CH), 2))
    return up(s), up(e)


s1, e1 = crumple(17, 1)
s2, e2 = crumple(8, 2)
fib = noise(0.35 * S, 5, (1, 9)) * 0.5 + noise(0.3 * S, 6) * 0.5
tex = np.clip(s1 * 0.62 + s2 * 0.30 + fib * 0.28, -2, 2)
crack = np.clip(1 - e1 / (0.42 * S), 0, 1) * (noise(9 * S, 8) > 0.0) * 0.75
crack = np.maximum(crack, np.clip(1 - e2 / (0.25 * S), 0, 1) * (noise(7 * S, 9) > 0.35) * 0.5)
lit = np.clip(1 - abs(e1 - 1.0 * S) / (0.5 * S), 0, 1) * 0.35


def ramp(t, stops):
    p = [a for a, _ in stops]
    return np.stack([np.interp(t, p, [c[i] for _, c in stops]) for i in range(3)], -1).astype(np.float32)


gold = ramp(
    tex + lit,
    [
        (-1.6, (196, 92, 8)),
        (-0.5, (226, 122, 8)),
        (0.2, (243, 156, 10)),
        (0.9, (255, 182, 28)),
        (1.8, (255, 214, 96)),
    ],
)
gold = gold * (1 - crack[..., None]) + np.array([104, 44, 10]) * crack[..., None]
blue = ramp(
    tex * 0.7 + noise(0.4 * S, 12, (1, 5)) * 0.3,
    [(-1.5, (6, 40, 128)), (0, (10, 78, 196)), (1.2, (28, 122, 240))],
)
# ---------- compose main
M = sweep(G, -6.2 * S, 1.6 * S)
rim = grow(M, 0.9 * S)
dark = np.array([20, 23, 36], np.float32)
sh = grow(sweep(grow(M, 2.6 * S), 10 * S, 17 * S), 1)
rgb = np.zeros((CH, CW, 3), np.float32)
al = np.zeros((CH, CW), np.float32)


def put(m, c, s=1.2):
    global rgb, al
    a = aa(m, s) if m.dtype == bool else m
    o = a + al * (1 - a)
    rgb = np.where(
        o[..., None] > 1e-4,
        (c * a[..., None] + rgb * (al * (1 - a))[..., None]) / np.maximum(o, 1e-4)[..., None],
        rgb,
    )
    al = o


put(sh, dark)
put(shift(rim, 0.35 * S, 0.2 * S), np.array([224, 60, 120], np.float32))
put(rim, np.array([26, 64, 214], np.float32))
put(M, blue)
put(G & ~shift(G, 0.75 * S, 0), np.array([255, 176, 226], np.float32))
face = shift(G, 0.55 * S, 0) & G
put(face, gold)
edge = face & ~nd.binary_erosion(face, iterations=int(0.42 * S))
put(edge & ~shift(face, 0, int(0.42 * S)), np.array([255, 232, 140], np.float32))
# ---------- scratched subtitle
CH4 = [
    (
        108,
        [
            [(76, -12), (48, -3), (18, 2)],
            [(-4, 18), (54, 13), (112, 9)],
            [(17, 31), (20, 50), (17, 71)],
            [(13, 31), (54, 28), (94, 26), (89, 48), (91, 70)],
            [(20, 50), (89, 47)],
            [(18, 69), (90, 66)],
            [(55, -4), (53, 50), (55, 104)],
            [(10, 86), (54, 84), (98, 81)],
            [(-10, 106), (54, 102), (110, 101)],
        ],
    ),
    (
        92,
        [
            [(16, 4), (19, 30), (15, 70)],
            [(12, 7), (45, 5), (75, 0), (71, 30), (74, 66)],
            [(45, 17), (44, 50), (28, 76), (3, 103)],
            [(53, 54), (54, 80), (58, 96), (80, 98), (97, 95), (99, 74)],
        ],
    ),
    (
        96,
        [
            [(10, 14), (50, 11), (90, 7)],
            [(-4, 47), (50, 43), (103, 38)],
            [(49, 17), (46, 48), (28, 76), (-6, 106)],
            [(49, 45), (62, 70), (82, 90), (106, 108)],
        ],
    ),
    (
        82,
        [
            [(11, 2), (14, 50), (9, 112)],
            [(7, 5), (40, 3), (79, -2), (75, 50), (78, 104)],
            [(13, 50), (74, 46)],
            [(11, 92), (76, 89)],
        ],
    ),
]
SUBH = 0.66
r = np.random.default_rng(21)


def stroke(dr, pts, w):
    """One claw mark: a slanted blunt start, a needle end that overshoots, torn edges."""
    P = np.array(pts, float)
    v = P[-1] - P[-2]
    P[-1] += v / np.hypot(*v) * r.uniform(5, 9)
    v = P[0] - P[1]
    P[0] += v / np.hypot(*v) * 2
    seg = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
    n = max(5, int(seg[-1] / 6.5))
    t = np.linspace(0, seg[-1], n)
    t[1:-1] += r.uniform(-2.6, 2.6, n - 2)
    t = np.unique(np.r_[t, seg])
    n = len(t)
    C = np.c_[np.interp(t, seg, P[:, 0]), np.interp(t, seg, P[:, 1])] + r.normal(0, 0.6, (n, 2))
    T = np.gradient(C, axis=0)
    T /= np.hypot(*T.T)[:, None] + 1e-6
    N = np.c_[-T[:, 1], T[:, 0]]
    q = t / seg[-1]
    wd = w * np.interp(q, [0, 0.12, 0.5, 0.82, 1], [1.5, 1.2, 0.9, 0.8, 0.02])
    L = C + N * (wd * (1 + r.uniform(-0.22, 0.22, n)))[:, None]
    R = C - N * (wd * (1 + r.uniform(-0.22, 0.22, n)))[:, None]
    L[0] += T[0] * -w * r.uniform(0.6, 1.8)
    R[0] += T[0] * w * r.uniform(0.2, 0.9)
    out = []
    for A, sg in ((L, 1), (R, -1)):  # thorns
        B = []
        for k in range(n):
            B.append(A[k])
            if 0 < k < n - 2 and r.random() < 0.06:
                B.append((A[k] * 0.6 + A[k + 1] * 0.4) + sg * N[k] * w * r.uniform(0.5, 1.1) + T[k] * w * 0.7)
                B.append(A[k] * 0.45 + A[k + 1] * 0.55)
        out.append(np.array(B))
    return np.r_[out[0], out[1][::-1]]


sw = sum(c[0] for c in CH4) + 3 * 15
E = blank()
dr = ImageDraw.Draw(E)
ox = PADX + W / 2 - sw * SUBH / 2 + 3
oy = PADY + 93
cx = 0
dys = [2, -3, 3, -4]
rot = [-0.03, 0.025, -0.02, 0.03]
for (w, ss), dy, ro in zip(CH4, dys, rot):
    for s in ss:
        p = stroke(dr, s, 4.3 if w == 108 else 5.4)
        p = np.c_[p[:, 0] - (p[:, 1] - 50) * ro, p[:, 1] + (p[:, 0] - w / 2) * ro + dy]
        dr.polygon([((ox + (cx + a) * SUBH) * S, (oy + b * SUBH) * S) for a, b in p], fill=255)
    cx += w + 15
E = np.array(E) > 0
E = (
    aa(E, 0.28 * S)
    + noise(0.9 * S, 31) * 0.07
    + noise(0.4 * S, 32) * 0.05
    + np.clip(noise(1.6 * S, 34) - 0.55, 0, 1) * -1.1
) > 0.5
lab, n = nd.label(E)
sz = nd.sum(E, lab, range(1, n + 1))
E = np.isin(lab, 1 + np.flatnonzero(sz > 40 * S))
pink = ramp(
    tex * 0.8 + (noise(3 * S, 33)) * 0.5, [(-1.6, (206, 44, 70)), (0, (240, 82, 104)), (1.5, (255, 136, 146))]
)
e_sh = grow(sweep(grow(E, 1.5 * S), 5 * S, 7.5 * S), 1)
put(e_sh, dark)
put(grow(E, 1.5 * S), np.array([8, 9, 16], np.float32))
put(shift(grow(E, 0.35 * S), -0.45 * S, 0.25 * S), np.array([40, 70, 200], np.float32))
put(E, pink)
put(E & ~shift(E, 0.35 * S, 0.45 * S), np.array([255, 168, 170], np.float32))
out = np.dstack([rgb, al * 255]).clip(0, 255).astype(np.uint8)
im = Image.fromarray(out, 'RGBA')
bb = im.getchannel('A').getbbox()
im = im.crop(bb)
im = im.resize((3840, round(im.height * 3840 / im.width)), Image.LANCZOS)
im.save(ROOT / 'assets/logo-zh-CN.png')
