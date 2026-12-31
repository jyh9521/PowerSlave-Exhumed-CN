"""Draw the pictures of the installer window: a temple hall with burning bowls, and a marble slab below it.

usage: draw_installer.py FOLDER FONT VERSION

Everything is made here from shapes and noise; no picture from the game is used. Places of the
controls come from src/installer/resource.h. The pictures have twice the size of the window at 96 dpi.
"""
import math
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
RESOURCE = ROOT / 'src/installer/resource.h'
K = 2
GOLD = (255, 196, 78)


def places():
    text = RESOURCE.read_text(encoding='utf-8')
    found = {m[1]: tuple(int(v) for v in m[2].split(',')) for m in re.finditer(r'#define R_(\w+) ([\d, ]+)', text)}
    return found, int(re.search(r'#define FRAMES (\d+)', text)[1])


def noise(h, w, cell, seed, octaves=4):
    """Smooth noise from 0 to 1."""
    rng, out, total = np.random.default_rng(seed), np.zeros((h, w), np.float32), 0
    for i in range(octaves):
        c = max(cell / 2 ** i, 1)
        grid = rng.random((int(h / c) + 4, int(w / c) + 4)).astype(np.float32)
        y, x = np.mgrid[0:h, 0:w].astype(np.float32) / c + 1
        out += ndimage.map_coordinates(grid, [y, x], order=3, mode='wrap') / 2 ** i
        total += 1 / 2 ** i
    out /= total
    return np.clip((out - .5) * 1.5 + .5, 0, 1)


def marble(h, w, seed, dark, light, vein):
    """Mottled stone with thin dark veins."""
    a, b = noise(h, w, 70, seed), noise(h, w, 26, seed + 1)
    t = np.clip(a * .65 + b * .5 - .08, 0, 1)[..., None]
    out = np.array(dark) * (1 - t) + np.array(light) * t
    for k in range(2):
        line = np.abs(noise(h, w, 90 - 40 * k, seed + 5 + k, 5) - .5)
        out += (np.array(vein) - out) * (np.exp(-(line / .012) ** 2) * (.6 - .2 * k))[..., None]
    return out + np.random.default_rng(seed).normal(0, 3.5, (h, w, 1))


def curve(points, n=12):
    """Closed Catmull-Rom curve. A point given as (x, y, 1) stays a sharp corner."""
    out, p = [], points
    for i in range(len(p)):
        a, b, c, d = p[i - 1], p[i], p[(i + 1) % len(p)], p[(i + 2) % len(p)]
        a = b if len(b) > 2 else a
        d = c if len(c) > 2 else d
        for j in range(n):
            t = j / n
            out.append(tuple(.5 * (2 * b[k] + (c[k] - a[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t
                                   + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * t ** 3) for k in (0, 1)))
    return out


def shape(size, points):
    """Coverage of a polygon, from 0 to 1, drawn four times as large."""
    w, h = size
    image = Image.new('L', (w * 4, h * 4))
    ImageDraw.Draw(image).polygon([(x * K * 4, y * K * 4) for x, y in points], fill=255)
    return np.asarray(image.resize(size, Image.BOX), np.float32) / 255


def relief(cover, colour, grain, depth=9., light=(-.5, -.65), shine=.5):
    """A shape as rounded stone: the slope of its blurred coverage decides how much light it gets."""
    bump = sum(ndimage.gaussian_filter(cover, depth * s) * s for s in (.5, 1, 2))
    gy, gx = np.gradient(bump + grain * .05)
    lit = -(gx * light[0] + gy * light[1]) * depth * 1.4
    base = np.array(colour, np.float32) * (.62 + grain[..., None] * .5)
    return base * (1 + np.clip(lit, -.75, 1.4))[..., None] + 255 * shine * np.clip(lit - .5, 0, 1)[..., None] ** 2


def over(canvas, picture, cover):
    canvas += (picture - canvas) * cover[..., None]


def statue(canvas, size):
    """A jackal guard at the left edge, looking to the right."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w] / K
    grain = noise(h, w, 9, 21)
    skin, cloth = (74, 80, 112), (44, 50, 78)
    whole = np.zeros((h, w), np.float32)

    def add(points, colour, depth=9., shine=.35, shadow=.55):
        nonlocal whole
        cover = shape(size, points)
        dark = ndimage.shift(ndimage.gaussian_filter(cover, 7), (7, 5)) * shadow * np.minimum(whole, 1)
        canvas[...] *= (1 - dark * (1 - cover))[..., None]
        over(canvas, relief(cover, colour, grain, depth, shine=shine), cover)
        whole = np.maximum(whole, cover)
        return cover

    add(curve([(-30, 236), (6, 214), (60, 206), (128, 208), (176, 222), (204, 256), (212, 300), (214, 350, 1), (-30, 350, 1)]), skin, 16)
    for line in ([(100, 262), (103, 262), (102, 350), (98, 350)], curve([(98, 326), (60, 336), (18, 322), (20, 326), (60, 341), (98, 331)]),
                 curve([(104, 326), (150, 334), (190, 312), (190, 316), (150, 339), (104, 331)])):  # the chest
        canvas[...] *= (1 - .55 * ndimage.gaussian_filter(shape(size, line), 2.5))[..., None]
    # Collar: three rings with a gap between the plates.
    for ring, (rx, ry, tone) in enumerate(((104, 62, (196, 136, 34)), (86, 48, (46, 70, 140)), (72, 38, (222, 160, 46)))):
        cover = add([(100 + rx * math.cos(t), 218 + ry * math.sin(t)) for t in np.linspace(0, math.tau, 90, False)], tone, 5, .8, .5)
        angle = np.arctan2((yy - 218) / ry, (xx - 100) / rx)
        gap = np.exp(-((((angle * (9 + ring * 3) / math.pi) % 1) - .5) / .06) ** 2)
        canvas[...] *= (1 - .55 * gap * cover)[..., None]
    # Far ear, headdress, near ear, head.
    add(curve([(112, 82), (120, 40), (133, 6, 1), (141, 44), (142, 88)]), cloth, 5)
    add(curve([(62, 96), (84, 74), (126, 70), (146, 92), (142, 140), (150, 196), (152, 226), (112, 240), (60, 228), (44, 190), (50, 136)]), cloth, 11)
    for i in range(7):  # folds of the cloth
        y = 128 + i * 15
        fold = np.exp(-((yy - y - (xx - 90) * .22) / 1.5) ** 2) * np.clip((xx - 40) / 12, 0, 1) * np.clip((104 - xx) / 26, 0, 1)
        canvas[...] += (np.array([176, 126, 40]) - canvas) * (fold * whole * .5)[..., None]
    ear = add(curve([(66, 100), (64, 58), (78, 0, 1), (98, 46), (108, 88), (88, 104)]), skin, 6)
    over(canvas, relief(ear, (28, 26, 48), grain, 5), shape(size, curve([(76, 90), (73, 58), (80, 22, 1), (92, 54), (97, 86)])))
    add(curve([(82, 100), (100, 82), (126, 80), (146, 94), (162, 113), (194, 129), (222, 143), (232, 156), (226, 171), (196, 177), (166, 181),
               (140, 187), (112, 184), (90, 158)]), skin, 6, .5)
    for line in (curve([(166, 128), (196, 141), (220, 150), (219, 153), (194, 146), (166, 134)]),
                 curve([(118, 132), (128, 152), (150, 168), (148, 171), (124, 156), (114, 134)])):  # muzzle and cheek
        canvas[...] *= (1 - .5 * ndimage.gaussian_filter(shape(size, line), 2))[..., None]
    add(curve([(150, 180), (190, 177), (214, 176), (208, 187), (176, 195), (146, 196), (128, 186)]), (58, 62, 92), 5)
    add(curve([(216, 142), (228, 146), (235, 156), (228, 161), (218, 154)]), (24, 24, 38), 3, .9)
    mouth = shape(size, curve([(150, 180), (186, 173), (225, 170), (223, 174), (188, 180), (152, 186)]))
    canvas[...] *= (1 - .85 * mouth)[..., None]
    for x in (178, 192, 206, 217):
        over(canvas, np.full_like(canvas, 214), shape(size, [(x - 3, 174), (x + 3, 173), (x, 181)]))
    brow = shape(size, curve([(112, 100), (132, 98), (156, 111), (172, 128, 1), (150, 120), (128, 108)]))
    over(canvas, relief(brow, (104, 110, 148), grain, 3), brow)
    for line in (curve([(172, 127, 1), (150, 130), (130, 122), (104, 118, 1), (106, 122), (128, 128), (150, 135)]),
                 curve([(136, 129), (141, 131), (136, 146), (124, 156, 1), (131, 144)])):  # golden lines around the eye
        paint = shape(size, line)
        over(canvas, relief(paint, (214, 152, 44), grain, 2, shine=.8), paint)
    eye = shape(size, curve([(126, 113, 1), (142, 113), (166, 127, 1), (144, 126)]))
    socket = ndimage.gaussian_filter(shape(size, curve([(120, 112), (142, 106), (172, 126), (144, 133)])), 4)
    canvas[...] *= (1 - .5 * socket * (1 - eye))[..., None]
    over(canvas, np.full_like(canvas, 1) * (255, 36, 28), eye)
    over(canvas, np.full_like(canvas, 1) * (255, 196, 150), shape(size, curve([(142, 119), (147, 117), (152, 121), (147, 123)])))
    canvas += np.array([255, 26, 20]) * (ndimage.gaussian_filter(eye, 9) * 1.5 + ndimage.gaussian_filter(eye, 26) * 2.2)[..., None]
    # A golden edge from the light behind the statue.
    edge = whole * (1 - ndimage.gaussian_filter(np.maximum(ndimage.shift(whole, (5, 0)), 0) * ndimage.shift(whole, (2, 4), mode='nearest')
                                                * ndimage.shift(whole, (2, -4)), 1.2))
    canvas += (np.array([255, 196, 84]) - canvas) * np.clip(edge * 1.15, 0, .95)[..., None]
    return whole


def sky(h, w):
    """What is seen through the door: a red evening over pyramids."""
    y = np.linspace(0, 1, h)[:, None, None]
    out = np.array([88, 14, 14]) * (1 - y) + np.array([246, 104, 30]) * y
    clouds = ndimage.zoom(noise(h, w // 6 + 2, 40, 3), (1, 6), order=1)[:h, :w]
    out = out * (.6 + 1.1 * clouds[..., None])
    yy, xx = np.mgrid[0:h, 0:w] / K
    for x, top, half, tone in ((186, 196, 120, 92), (74, 214, 100, 70)):
        for side in (-1, 1):
            inside = (yy > top + np.abs(xx - x) / half * 110) & ((xx - x) * side >= 0)
            out[inside] = np.array([tone, tone * .4, tone * .26]) * (.8 if side > 0 else 1.5)
    return out


def bowl(canvas, size, x, top):
    """A stone stand with a wide bowl."""
    grain = noise(size[1], size[0], 8, 40)
    for points in ([(x - 11, top + 20), (x + 11, top + 20), (x + 17, 350), (x - 17, 350)],
                   curve([(x - 40, top, 1), (x + 40, top, 1), (x + 30, top + 17), (x, top + 26), (x - 30, top + 17)]),
                   [(x - 43, top - 5), (x + 43, top - 5), (x + 41, top + 4), (x - 41, top + 4)]):
        cover = shape(size, points)
        over(canvas, relief(cover, (150, 98, 44), grain, 4, (0, -.9), .5), cover)


def flame(size, x, top, phase, seed):
    """Fire that repeats after one round of the phase: the noise wraps around and moves up by its own height."""
    w, h = size
    tall, wide = 96 * K, 92 * K
    rng = np.random.default_rng(seed)
    y, u = np.mgrid[0:tall, 0:wide]
    field = np.zeros((tall, wide))
    for rows, turns, share in ((3, 1, .55), (6, 1, .3), (10, 2, .22)):
        grid = rng.random((rows, 14))
        field += share * ndimage.map_coordinates(grid, [(y / tall + turns * phase) * rows, u / wide * 12], order=3, mode='grid-wrap')
    up = 1 - y / tall
    spread = np.abs(u / wide - .5) * 2
    body = 1.02 - up * 1.05 - spread ** 2 * (.9 + up * 3.2) + (field - .53) * (1.5 + up * 1.3)
    heat = np.clip(body * 1.5, 0, 1) * np.clip((1.06 - up) * 5, 0, 1)
    out = np.zeros((h, w, 3), np.float32)
    left, low = round((x - 46) * K), round((top - 94) * K)
    part = np.stack([np.clip(heat * 2.4, 0, 1) * 255, np.clip(heat * 1.45 - .25, 0, 1) * 205, np.clip(heat * 2 - 1.35, 0, 1) * 130], -1)
    out[low:low + tall, left:left + wide] = part
    return out


def hall(size):
    """The scene without fire, and how strongly the fire lights each place."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w] / K
    wall = marble(h, w, 11, (70, 44, 26), (146, 100, 58), (46, 28, 18))
    row = np.floor(yy / 42)
    offset = (xx + row % 2 * 46) % 92
    seam = np.minimum(np.minimum(yy % 42, 42 - yy % 42), np.minimum(offset, 92 - offset))
    wall *= (.42 + .58 * np.clip(seam / 2.2, 0, 1))[..., None]
    for y in (28, 40):  # carved lines under the ceiling
        wall *= (1 - .4 * np.exp(-((yy - y) / 1.4) ** 2))[..., None]
    # The door with its frame, narrower at the top.
    def gate(half, top):
        return shape(size, [(410 - half + 12, top), (410 + half - 12, top), (410 + half, 350), (410 - half, 350)])
    frame, opening = gate(168, 92), gate(136, 118)
    grain = noise(h, w, 10, 12)
    over(wall, relief(frame, (168, 116, 62), grain, 5), frame)
    view = np.zeros_like(wall)
    view[:, 270 * K:550 * K] = sky(h, 280 * K)
    over(wall, view, opening)
    wall *= (1 - .75 * np.clip(ndimage.gaussian_filter(opening, 10) * 1.4, 0, 1) * (1 - opening) * .6)[..., None]
    shade = .2 + .95 * sum(np.exp(-(((xx - x) / 150) ** 2 + ((yy - 236) / 120) ** 2)) for x in (252, 568))
    wall *= np.where(opening > .5, .95, np.clip(shade, 0, 1.25))[..., None]
    half, out = w // 2, 16 * K  # a little of the back is outside of the window
    for side in (1, -1):
        sheet = np.pad(wall[:, ::side], ((0, 0), (out, 0), (0, 0)), mode='edge')
        statue(sheet, (w + out, h))
        wall[:, ::side][:, :half] = sheet[:, out:out + half]
    for x in (252, 568):
        bowl(wall, size, x, 292)
    wall *= (1 - .55 * np.clip((yy - 296) / 40, 0, 1) ** 2)[..., None]
    return wall


def lettering(size, face):
    """The logo of the translation and the line below it."""
    w, h = size
    layer = Image.new('RGBA', size)
    logo = Image.open(ROOT / 'assets/logo-zh-CN.png').convert('RGBA')
    width = 490 * K
    logo = logo.resize((width, round(logo.height * width / logo.width)), Image.LANCZOS)
    layer.alpha_composite(logo, ((w - width) // 2 + 3 * K, 14 * K))
    pen = ImageDraw.Draw(layer)
    text, step, y = '简体中文汉化补丁', 30, 292
    for i, c in enumerate(text):
        at = ((410 + (i - 3.5) * step) * K, y * K)
        pen.text((at[0] + 2 * K, at[1] + 2 * K), c, font=face, anchor='mm', fill=(0, 0, 0, 255), stroke_width=2 * K, stroke_fill=(0, 0, 0, 255))
    for i, c in enumerate(text):
        pen.text(((410 + (i - 3.5) * step) * K, y * K), c, font=face, anchor='mm', fill=(255, 214, 112, 255), stroke_width=2 * K, stroke_fill=(24, 14, 10, 255))
    return layer


def picture(a):
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def slab(size, where):
    """The lower part of the window, like the stone menus of the game."""
    w, h = size
    top = where['SCENE'][3]
    out = marble(h, w, 60, (74, 42, 28), (158, 104, 74), (48, 26, 18))
    yy, xx = np.mgrid[0:h, 0:w] / K

    def edge(x0, y0, x1, y1, width, raised):
        near = [yy - y0, xx - x0, y1 - yy, x1 - xx]
        inside = np.minimum.reduce(near)
        side = np.argmin(near, 0)
        ring = (inside >= 0) & (inside < width)
        gain = np.where(side < 2, 1.55 if raised else .35, .42 if raised else 1.35)
        out[ring] *= gain[ring][:, None]
        return inside

    edge(0, top, w / K, h / K, 6, True)
    edge(10, top + 10, w / K - 10, h / K - 10, 2, False)
    x, y, bw, bh = where['FOLDER']
    x0, y0, x1, y1 = x - 12, y - 9, x + bw + 8, y + bh + 9
    field = (xx >= x0) & (xx < x1) & (yy >= y0) & (yy < y1)
    out[field] = (38, 22, 16)
    edge(x0 - 3, y0 - 3, x1 + 3, y1 + 3, 3, False)
    for y in (418, 500):  # grooves between the rows
        for d, gain in ((0, .4), (1, 1.5)):
            out[(yy >= y + d) & (yy < y + d + 1) & (xx > 24) & (xx < w / K - 24)] *= gain
    return out


def draw_icon(path):
    """The eye of the title: red, in a golden outline, on dark stone."""
    s = 256
    global K
    keep, K = K, 1
    size = (s, s)
    tile = shape(size, curve([(14, 14), (128, 6), (242, 14), (250, 128), (242, 242), (128, 250), (14, 242), (6, 128)]))
    grain = noise(s, s, 20, 80)
    canvas = np.zeros((s, s, 3), np.float32)
    over(canvas, relief(tile, (64, 40, 30), grain, 8, shine=.4), tile)
    lid = shape(size, curve([(26, 118, 1), (76, 72), (134, 62), (190, 84), (232, 122, 1), (186, 152), (130, 164), (72, 150)]))
    inner = shape(size, curve([(48, 118, 1), (86, 88), (134, 80), (180, 98), (208, 122, 1), (174, 140), (130, 148), (82, 138)]))
    brow = shape(size, curve([(26, 76), (78, 36), (140, 26), (204, 46), (236, 78), (200, 62), (140, 46), (80, 54)]))
    tail = shape(size, curve([(116, 158), (138, 158), (132, 196), (120, 226, 1), (114, 196)]))
    curl = shape(size, curve([(146, 158), (166, 152), (182, 184), (212, 200), (226, 186), (222, 210), (196, 218), (164, 200)]))
    for part in (brow, tail, curl, lid):
        dark = ndimage.gaussian_filter(part, 6)
        canvas *= (1 - .6 * ndimage.shift(dark, (6, 5)) * (1 - part))[..., None]
        over(canvas, relief(part, (236, 168, 48), grain, 5, shine=.8), part)
    over(canvas, np.full_like(canvas, 1) * (20, 12, 16), inner)
    y, x = np.mgrid[0:s, 0:s]
    r = np.hypot(x - 130, y - 113)
    iris = np.clip(34 - r, 0, 1) * inner
    over(canvas, np.array([255, 40, 26]) * np.clip(1.25 - r / 44, 0, 1)[..., None], iris)
    over(canvas, np.full_like(canvas, 255) * (1, .84, .7), np.clip(9 - np.hypot(x - 122, y - 103), 0, 1) * inner)
    icon = Image.fromarray(np.dstack([canvas, tile * 255]).clip(0, 255).astype(np.uint8), 'RGBA')
    icon.save(path, sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    K = keep
    return icon


def draw_all(folder, face_path, version):
    import fonts
    folder = Path(folder)
    where, frames = places()
    w, h = (v * K for v in where['WINDOW'][2:])
    size = (w, where['SCENE'][3] * K)
    face = fonts.load_face(face_path, 27 * K, 900)
    scene, words = hall(size), lettering(size, face)
    glow = np.zeros((size[1], size[0]))
    yy, xx = np.mgrid[0:size[1], 0:size[0]] / K
    for x in (252, 568):
        glow += np.exp(-(((xx - x) / 85) ** 2 + ((yy - 246) / 80) ** 2))
    for i in range(frames):
        t = i / frames
        light = 1 + .05 * math.sin(t * math.tau) + .035 * math.sin(2 * t * math.tau + 1)
        page = scene * (.94 + .12 * glow * light)[..., None] + np.array([64, 26, 5]) * (glow * light * .62)[..., None]
        for x, seed in ((252, 1), (568, 2)):
            fire = flame(size, x, 292, t, seed)
            page = 255 - (255 - page.clip(0, 255)) * (255 - fire) / 255
        page = picture(page).convert('RGBA')
        page.alpha_composite(words)
        page.convert('RGB').save(folder / f'frame{i}.jpg', quality=90, subsampling=0)
    panel = picture(slab((w, h), where))
    pen, y = ImageDraw.Draw(panel), where['FOLDER'][1] + where['FOLDER'][3] / 2
    for shift, colour in ((1.6, (16, 9, 8)), (0, GOLD)):
        pen.text(((40 + shift) * K, (y + shift) * K), '游戏目录', font=fonts.load_face(face_path, 19 * K, 700), anchor='lm', fill=colour,
                 stroke_width=K if shift else 0, stroke_fill=colour)
        pen.text(((300 + shift * .7) * K, (539 + shift * .7) * K), f'v{version}', font=fonts.load_face(face_path, 14 * K, 700), anchor='lm',
                 fill=colour if shift else (206, 160, 104))
    panel.save(folder / 'panel.jpg', quality=93, subsampling=0)
    picture(marble(100, 320, 70, (112, 70, 48), (196, 140, 102), (76, 44, 30))).save(folder / 'stone.jpg', quality=93, subsampling=0)
    picture(marble(100, 320, 71, (112, 6, 4), (190, 22, 14), (70, 2, 2))).save(folder / 'red.jpg', quality=93, subsampling=0)
    draw_icon(folder / 'app.ico')
    (folder / 'frames.rc').write_text(''.join(f'{120 + i} RCDATA "frame{i}.jpg"\n' for i in range(frames)), encoding='ascii')


if __name__ == '__main__':
    draw_all(*sys.argv[1:4])
