"""Add Chinese glyphs to the two kfont bitmap fonts, keeping the original Latin glyphs.

Each font is redrawn on one larger atlas with a smaller scale, so glyphs keep
their on-screen size. The engine divides by the texture width for both axes when it
changes page, so the atlas is always one square texture.
"""
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROW = re.compile(r'^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(-?\d+)')
GAP = 3


def parse_kfont(text):
    scale = float(re.search(r'(?m)^scale\s+([\d.]+)', text)[1])
    pad = re.search(r'(?m)^padwidth\s+([\d.]+)', text)
    glyphs = {}
    for line in text[text.index('mapchar'):].splitlines():
        m = ROW.match(line)
        if m:
            code, *box = map(int, m.groups())
            glyphs[code] = tuple(box)
    return scale, float(pad[1]) if pad else 0.0, glyphs


def load_face(path, size, weight=None):
    face = ImageFont.truetype(str(path), size)
    if weight:
        face.set_variation_by_axes([weight])
    return face


def mask(face, char, size, stroke=0):
    """Draw one character with the em box centred in a size x size mask."""
    image = Image.new('L', (size, size), 0)
    asc, desc = face.getmetrics()
    em = face.size
    # CJK fonts place the em box from 0.88 above to 0.12 below the baseline
    y = (size - em) / 2 + 0.88 * em
    x = (size - face.getlength(char)) / 2
    ImageDraw.Draw(image).text((x, y), char, font=face, fill=255, anchor='ls', stroke_width=stroke)
    return image


def flat_glyph(face, char, size, color, spec):
    m = mask(face, char, size)
    out = Image.new('RGBA', m.size, color + (0,))
    out.putalpha(m)
    return out


def bevel_glyph(face, char, size, color, spec):
    """Blue strokes with a gold rim, lit from the upper right like the original."""
    ss = 3
    big = face.font_variant(size=face.size * ss)
    core = mask(big, char, size * ss)
    rim = mask(big, char, size * ss, round(spec['rim'] * ss))
    r = np.asarray(rim, np.float32) / 255
    c = np.asarray(core, np.float32) / 255
    soft = np.asarray(rim.filter(ImageFilter.GaussianBlur(ss * 1.6)), np.float32) / 255
    gy, gx = np.gradient(soft)
    light = np.clip((-gx * -0.6 + gy * 1.0) * ss * 3.2, -1, 1)[..., None]
    gold = np.array([255., 160., 8.])
    gold = np.where(light > 0, gold + (np.array([255., 214., 120.]) - gold) * light,
                    gold + (np.array([190., 122., 36.]) - gold) * -light)
    csoft = np.asarray(core.filter(ImageFilter.GaussianBlur(ss * 1.6)), np.float32) / 255
    cy, cx = np.gradient(csoft)
    dark = np.clip((cx - cy * 0.4) * ss * 2.2, 0, 1)[..., None]
    blue = np.array([24., 78., 184.]) * (1 - dark) + np.array([20., 44., 100.]) * dark
    rgb = blue * c[..., None] + gold * (1 - c[..., None])
    rgba = np.dstack([np.where(r[..., None] > 0, rgb, gold), r * 255])
    # premultiply while shrinking, so the edge does not pick up dark fringes
    a = rgba[..., 3:] / 255
    pre = np.dstack([rgba[..., :3] * a, rgba[..., 3:]])
    pre = pre.reshape(size, ss, size, ss, 4).mean((1, 3))
    alpha = pre[..., 3:]
    rgb = np.where(alpha > 0, pre[..., :3] * 255 / np.maximum(alpha, 1), np.array([255., 160., 8.]))
    return Image.fromarray(np.dstack([rgb, alpha]).round().clip(0, 255).astype('uint8'), 'RGBA')


def build(kfont_text, atlas, chars, spec, face_path):
    old_scale, old_pad, old = parse_kfont(kfont_text)
    scale = spec['scale']
    zoom = old_scale / scale
    size = spec['cell']
    side = spec['atlas']
    face = load_face(face_path, spec['em'], spec.get('weight'))
    draw = {'flat': flat_glyph, 'bevel': bevel_glyph}[spec['style']]
    sheet = Image.new('RGBA', (side, side), spec['color'] + (0,))
    rows, pos = {}, [GAP, GAP, 0]

    def place(image):
        x, y, tall = pos
        if x + image.width + GAP > side:
            x, y, tall = GAP, y + tall + GAP, 0
        if y + image.height + GAP > side:
            raise ValueError('font atlas is full')
        sheet.paste(image, (x, y))
        pos[:] = [x + image.width + GAP, y, max(tall, image.height)]
        return x, y

    seen = {}
    atlas = atlas.convert('RGBA')
    for code, (x, y, w, h, off) in sorted(old.items(), key=lambda kv: (kv[1][3], kv[0])):
        if (x, y, w, h) not in seen:
            part = atlas.crop((x, y, x + w, y + h))
            px = np.asarray(part).copy()
            px[px[..., 3] == 0] = spec['color'] + (0,)
            part = Image.fromarray(px, 'RGBA')
            new = (round(w * zoom), round(h * zoom))
            method = Image.NEAREST if spec['style'] == 'flat' else Image.BICUBIC
            seen[x, y, w, h] = place(part.resize(new, method)) + new
        rows[code] = seen[x, y, w, h] + (round(off * zoom),)
    top = round(spec['centre'] / scale - size / 2)
    for char in sorted(chars):
        if ord(char) in old:
            continue
        image = draw(face, char, size, spec['color'], spec)
        width = spec['width']
        if char in spec.get('narrow', ''):
            box = image.getbbox(alpha_only=True) if hasattr(image, 'getbbox') else None
            left = max(0, box[0] - 4)
            image = image.crop((left, 0, min(size, left + round(width * 0.62)), size))
        else:
            left = (size - width) // 2
            image = image.crop((left, 0, left + width, size))
        rows[ord(char)] = place(image) + (image.width, image.height, top)

    name = spec['name']
    head = [f'texture "fonts/{name}.png"', f'scale {scale:g}', 'filter linear', 'unicode',
            f'lineheight {spec["line"] / scale:g}']
    if old_pad:
        head.append(f'padwidth {old_pad * zoom:g}')
    body = [f'    {c} {x} {y} {w} {h} {o}' for c, (x, y, w, h, o) in sorted(rows.items())]
    return '\r\n'.join(head + ['', 'mapchar', '{'] + body + ['}', '']), sheet, rows
