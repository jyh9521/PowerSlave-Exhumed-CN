"""Rebuild the title picture: paint out the original logo and put the Chinese one in its place."""
import io
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
TITLE = 'gfx/title_backdrop.png'
LOGO = ROOT / 'assets/logo-zh-CN.png'
MASK = ROOT / 'assets/title-mask.png'      # white where the original logo covers the picture
LOGO_BOX = (522, 52, 880)                  # left, top, width in the 1920x1080 picture
MIRROR = 1894                              # the statues mirror each other: x <-> MIRROR - x
TIP_ROW, BASE_ROW = 204, 253               # rows of the hidden part of the inner ear


def background(picture):
    """Fill the logo area with the surrounding wall, then complete the two hidden ear tips."""
    a = np.asarray(picture.convert('RGB'), np.float32)
    mask = np.asarray(Image.open(MASK).convert('L')) > 127
    height, width = mask.shape
    yy, xx = np.mgrid[0:height, 0:width]

    # The statues must not bleed into the wall colour.
    statue = np.zeros_like(mask)
    for x in (xx, MIRROR - xx):
        statue |= (x > 380) & (x < 585) & (yy > 150) & (yy < 345) & (a.max(-1) > 62)
        statue |= (x > 520) & (x < 585) & (yy > 200) & (yy < 345) & (a[..., 2] > a[..., 0] + 4)
    statue = ndimage.binary_dilation(statue, iterations=5)
    usable = ~mask & ~statue

    # Average the nearest usable wall, widening the search until every pixel has a value.
    low = ndimage.gaussian_filter(a, (1.5, 1.5, 0))
    known = np.where(usable[..., None], low, 0)
    wall, weight = np.zeros_like(a), np.zeros(mask.shape, np.float32)
    for sigma in (3, 6, 12, 24, 48, 96):
        near = ndimage.gaussian_filter(usable.astype(np.float32), sigma)
        value = ndimage.gaussian_filter(known, (sigma, sigma, 0)) / np.maximum(near, 1e-6)[..., None]
        share = np.clip(near / .12, 0, 1) * (1 - weight)
        wall += value * share[..., None]
        weight += share
    wall /= np.maximum(weight, 1e-6)[..., None]
    box = np.s_[60:400, 440:1480]      # contains the whole mask
    part, inside = wall[box], mask[box][..., None]
    fixed = np.where(usable[box][..., None], low[box], part)
    for _ in range(400):
        part = np.where(inside, ndimage.uniform_filter(part, (5, 5, 1)), fixed)
    wall[box] = part

    # Film grain, copied from a flat part of the picture and scaled to the local brightness.
    blurred = ndimage.gaussian_filter(a, (2, 2, 0))
    grain = np.tile((a - blurred)[20:90, 900:1100], (height // 70 + 1, width // 200 + 1, 1))[:height, :width]
    grain = grain * np.clip(wall.mean(-1) / blurred[20:90, 900:1100].mean(), .25, 1.1)[..., None] ** .7
    out = np.where(mask[..., None], wall + grain, a)

    # Left ear: narrow the last visible rows towards the point.
    right, start = 556.5, 536.5
    profile = a[BASE_ROW:BASE_ROW + 4, 530:557].mean(0)
    for y in range(TIP_ROW, BASE_ROW):
        left = right - (right - start) * max((y - 205.5) / (252 - 205.5), 0) ** .95
        for x in range(int(left) - 1, 558):
            at = (x - left) / max(right - left, 1.5)
            if at < -.6 or not mask[y, x]:
                continue
            colour = [np.interp(start - 530 + at * (right - start), np.arange(27), profile[:, i]) for i in range(3)]
            cover = np.clip(x - left + 1, 0, 1)
            out[y, x] = out[y, x] * (1 - cover) + (np.array(colour) + grain[y, x] * .8) * cover
    # Right ear: the same pixels mirrored.
    for y in range(TIP_ROW - 9, BASE_ROW + 9):
        for x in range(530, 612):
            if mask[y, MIRROR - x] and (statue[y, x] or (x <= 556 and y >= 205)):
                colour = out[y, x]
                cover = 1 if colour[2] > colour[0] else np.clip((colour.max() - 45) / 20, 0, 1)
                out[y, MIRROR - x] = out[y, MIRROR - x] * (1 - cover) + colour * cover
    return Image.fromarray(out.clip(0, 255).astype(np.uint8))


def build(data):
    """Return the translated title picture as PNG bytes."""
    picture = background(Image.open(io.BytesIO(data))).convert('RGBA')
    logo = Image.open(LOGO).convert('RGBA')
    left, top, width = LOGO_BOX
    logo = logo.resize((width, round(logo.height * width / logo.width)), Image.LANCZOS)
    picture.alpha_composite(logo, (left, top))
    png = io.BytesIO()
    picture.convert('RGB').save(png, 'PNG')
    return png.getvalue()
