"""Build the Chinese mod package from an installed copy of the game."""
import argparse
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

from PIL import Image

import catalog
import fonts
import title
from settings import FONTS

ROOT = Path(__file__).resolve().parent.parent
LOC = 'localization/loc_english.txt'
PACKAGE = 'PowerslaveCN.kpf'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_kpf(path, files):
    """The engine only reads stored (uncompressed) entries. Fixed dates keep builds identical."""
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_STORED) as z:
        for name in sorted(files):
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), files[name])


def verify(path, files, table):
    with zipfile.ZipFile(path) as z:
        if z.testzip() or sorted(z.namelist()) != sorted(files):
            raise SystemExit('package check failed')
        if any(i.compress_type != zipfile.ZIP_STORED for i in z.infolist()):
            raise SystemExit('package has compressed entries')
        loc = catalog.parse_loc(z.read(LOC).decode('utf-8'))
        if loc != {k: r['target'] for k, r in table.items()}:
            raise SystemExit('translated text does not read back')
        text = {c for v in loc.values() for c in v.replace('\\n', '')} - set('${}')
        for name in FONTS:
            _, _, glyphs = fonts.parse_kfont(z.read(f'fonts/{name}.kfont').decode('ascii'))
            image = Image.open(io.BytesIO(z.read(f'fonts/{name}.png')))
            for code, (x, y, w, h, _) in glyphs.items():
                if x + w > image.width or y + h > image.height:
                    raise SystemExit(f'{name}: glyph {code} is outside the atlas')
            missing = {c for c in text if ord(c) not in glyphs}
            if name == 'bigfont':
                missing -= set('./')  # absent from the original big font as well
            if missing:
                raise SystemExit(f'{name}: missing glyphs {"".join(sorted(missing))}')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--game', required=True, type=Path, help='game folder')
    ap.add_argument('--fonts', required=True, type=Path, help='folder with the two font files')
    ap.add_argument('--out', type=Path, default=ROOT / 'dist')
    args = ap.parse_args()

    expected = json.loads((ROOT / 'docs/inputs.json').read_text(encoding='utf-8'))
    with zipfile.ZipFile(args.game / 'PowerslaveEX.kpf') as z:
        source = {name: z.read(name) for name in expected['kpf_entries']}
    wrong = [n for n, data in source.items() if digest(data) != expected['kpf_entries'][n]]
    wrong += [n for n, h in expected['fonts'].items() if digest((args.fonts / n).read_bytes()) != h]
    if wrong:
        raise SystemExit('unsupported input: ' + ', '.join(wrong))

    text = source[LOC].decode('utf-8')
    table = catalog.load_table(ROOT / 'locales/zh-CN/strings.tsv')
    problems = catalog.check(catalog.parse_loc(text), table)
    if problems:
        raise SystemExit('\n'.join(problems))

    files = {LOC: catalog.translate_loc(text, table).encode('utf-8')}
    chars = {c for r in table.values() for c in r['target'].replace('\\n', '')}
    for name, spec in FONTS.items():
        kfont, sheet, _ = fonts.build(source[f'fonts/{name}.kfont'].decode('cp1252', 'replace'),
                                      Image.open(io.BytesIO(source[f'fonts/{name}.png'])),
                                      chars, spec, args.fonts / spec['file'])
        png = io.BytesIO()
        sheet.save(png, 'PNG')
        files[f'fonts/{name}.kfont'] = kfont.encode('ascii')
        files[f'fonts/{name}.png'] = png.getvalue()

    files[title.TITLE] = title.build(source[title.TITLE])

    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / PACKAGE
    write_kpf(target, files)
    verify(target, files, table)
    print(f'{target}  {target.stat().st_size} bytes  sha256 {digest(target.read_bytes())}')


if __name__ == '__main__':
    sys.exit(main())
