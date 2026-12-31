"""Pack the translation into one installer for players: dist/PowerSlave-Exhumed-CN-v<version>.exe

Run build.py and ramses.py first. Needs the Visual Studio build tools, found with vswhere.
The installer holds the translation, not game files: it makes the packages and the
subtitled movies on the player's computer, from the player's own copy of the game.
"""
import argparse
import hashlib
import io
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from PIL import Image

import build
import fonts
import movies
import ramses
import title

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'src/installer'
WORK = ROOT / 'build/installer'
TITLE = '《力之奴仆：重见天日》简体中文汉化补丁'  # window title and file properties
VSWHERE = Path(os.environ.get('ProgramFiles(x86)', '')) / 'Microsoft Visual Studio/Installer/vswhere.exe'
RATE = 30  # frames per second in all three movies
BLOCK = 16
LIBRARIES = {
    'zlib-1.4': ('https://github.com/madler/zlib/releases/download/v1.4/zlib-1.4.tar.gz',
                 '02dd159783677a749c04adbdd02b55b8a2bcc7e054f51b76b549199a916ad584'),
    'libogg-1.3.6': ('https://downloads.xiph.org/releases/ogg/libogg-1.3.6.tar.gz',
                     '83e6704730683d004d20e21b8f7f55dcb3383cdf84c0daedf30bde175f774638'),
    'libtheora-1.2.0': ('https://downloads.xiph.org/releases/theora/libtheora-1.2.0.tar.gz',
                        '279327339903b544c28a92aeada7d0dcfd0397b59c2f368cc698ac56f515906e'),
}
ZLIB = 'adler32 compress crc32 deflate inffast inflate inftrees trees uncompr zutil'
THEORA = ('analyze apiwrapper bitpack decapiwrapper decinfo decode dequant encapiwrapper encfrag encinfo encode enquant '
          'fdct fragment huffdec huffenc idct info internal mathops mcenc quant rate state tokenize '
          'x86_vc/mmxencfrag x86_vc/mmxfdct x86_vc/mmxfrag x86_vc/mmxidct x86_vc/mmxstate x86_vc/x86cpu x86_vc/x86enc x86_vc/x86state')
CXX = '/nologo /std:c++17 /utf-8 /O2 /MT /EHsc /W4 /DUNICODE /D_UNICODE /DNOMINMAX'
SYSTEM = 'user32.lib gdi32.lib gdiplus.lib shell32.lib ole32.lib advapi32.lib bcrypt.lib comctl32.lib'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def delta(old, new):
    """Records of (offset in old, bytes to copy, new bytes that follow), then the new bytes."""
    index = {}
    for i in range(0, len(old) - BLOCK + 1):
        index.setdefault(old[i:i + BLOCK], i)
    out, pos, done, source, length = bytearray(), 0, 0, 0, 0
    while pos <= len(new) - BLOCK:
        at = index.get(new[pos:pos + BLOCK])
        if at is None:
            pos += 1
            continue
        n = BLOCK
        while at + n < len(old) and pos + n < len(new) and old[at + n] == new[pos + n]:
            n += 1
        out += struct.pack('<III', source, length, pos - done) + new[done:pos]
        source, length, done = at, n, pos + n
        pos = done
    return bytes(out + struct.pack('<III', source, length, len(new) - done) + new[done:])


def png(image):
    data = io.BytesIO()
    image.save(data, 'PNG', optimize=True)
    return data.getvalue()


def collect(game, face_folder):
    """Everything the installer needs and the game does not have."""
    expected = json.loads((ROOT / 'docs/inputs.json').read_text(encoding='utf-8'))
    entries = expected['kpf_entries'] | expected['ramses_scripts']
    with zipfile.ZipFile(game / 'PowerslaveEX.kpf') as z:
        old = {name: z.read(name) for name in entries}
    if any(digest(data) != entries[name] for name, data in old.items()):
        raise SystemExit('unsupported game files')
    new = {}
    for package in (build.PACKAGE, ramses.PACKAGE):
        with zipfile.ZipFile(ROOT / 'dist' / package) as z:
            new |= {name: z.read(name) for name in z.namelist()}

    parts = {}
    for name, data in new.items():
        if name.endswith('.txt') and name in old:
            parts[name + '.delta'] = delta(old[name], data)
        elif name not in old:
            parts[name] = data
    for name, spec in build.FONTS.items():
        path = f'fonts/{name}'
        _, _, before = fonts.parse_kfont(old[f'{path}.kfont'].decode('cp1252', 'replace'))
        _, _, after = fonts.parse_kfont(new[f'{path}.kfont'].decode('ascii'))
        sheet = Image.open(io.BytesIO(new[f'{path}.png'])).convert('RGBA')
        places = {before[code][:4]: after[code][:4] for code in before}
        for x, y, w, h in places.values():
            sheet.paste(spec['color'] + (0,), (x, y, x + w, y + h))
        rows = [spec['color']] + [a + b for a, b in places.items()]
        parts[f'{path}.latin'] = '\n'.join(' '.join(map(str, r)) for r in rows).encode('ascii')
        parts[f'{path}.kfont'] = new[f'{path}.kfont']
        parts[f'{path}.png'] = png(sheet)
    before, after = (np.asarray(Image.open(io.BytesIO(files[title.TITLE])).convert('RGB')) for files in (old, new))
    changed = (before != after).any(-1)
    parts[title.TITLE] = png(Image.fromarray(np.dstack([after * changed[..., None], changed * np.uint8(255)]), 'RGBA'))

    face = fonts.load_face(face_folder / movies.FONT, movies.SIZE, movies.WEIGHT)
    for name in movies.MOVIES:
        cues = movies.parse_srt((ROOT / f'locales/zh-CN/movies/{name}.srt').read_text(encoding='utf-8'))
        sheet = Image.new('RGBA', (movies.WIDTH, movies.STRIP * len(cues)))
        for i, (_, _, text) in enumerate(cues):
            sheet.paste(movies.strip(text, face), (0, i * movies.STRIP))
        frame = [[math.ceil(t * RATE - 1e-6) for t in cue[:2]] for cue in cues]
        parts[f'movies/{name}.png'] = png(sheet)
        parts[f'movies/{name}.txt'] = '\n'.join(f'{a} {b}' for a, b in frame).encode('ascii')
    return parts, expected


def libraries():
    """Download the three libraries once and check them."""
    for name, (url, sha) in LIBRARIES.items():
        if (WORK / name).exists():
            continue
        with urllib.request.urlopen(url) as r:
            data = r.read()
        if digest(data) != sha:
            raise SystemExit(f'{url}: unexpected content')
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            t.extractall(WORK, filter='data')


def compile_with_msvc(commands, name):
    vs = subprocess.run([str(VSWHERE), '-latest', '-products', '*', '-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
                         '-property', 'installationPath'], capture_output=True, text=True, check=True).stdout.strip()
    script = WORK / f'{name}.cmd'
    lines = ['@echo off', f'set "PATH={VSWHERE.parent};%PATH%"',
             f'call "{vs}\\VC\\Auxiliary\\Build\\vcvars32.bat" >nul || exit /b 1'] + [c + ' || exit /b 1' for c in commands]
    script.write_text('\n'.join(lines) + '\n', encoding='mbcs')
    r = subprocess.run(['cmd', '/d', '/c', str(script)], cwd=WORK, capture_output=True, text=True, errors='replace')
    if r.returncode:
        raise SystemExit(r.stdout + r.stderr)
    print('\n'.join(line for line in r.stdout.splitlines() if 'warning' in line))


def compile_libraries():
    if (WORK / 'media.lib').exists():
        return
    (WORK / 'obj').mkdir(exist_ok=True)
    include = '/Ilibogg-1.3.6/include /Ilibtheora-1.2.0/include /Ilibtheora-1.2.0/lib'
    sources = {'zlib-1.4': ZLIB.split(), 'libogg-1.3.6/src': ['bitwise', 'framing'], 'libtheora-1.2.0/lib': THEORA.split()}
    files = ' '.join(f'{folder}/{f}.c' for folder, names in sources.items() for f in names)
    compile_with_msvc([f'cl /nologo /O2 /MT /MP /w /c /DOC_X86_ASM {include} /Foobj/ {files}', 'lib /nologo /OUT:media.lib obj/*.obj'], 'libraries')


def engine():
    """The part without a window, as a command line program for this script and the tests."""
    include = '/Izlib-1.4 /Ilibogg-1.3.6/include /Ilibtheora-1.2.0/include'
    src = os.path.relpath(SOURCE, WORK)
    compile_with_msvc([f'cl {CXX} {include} /MP /c {src}/make.cpp {src}/movie.cpp {src}/core.cpp',
                       f'cl {CXX} {include} {os.path.relpath(ROOT / "tests", WORK)}/installer_cli.cpp make.obj movie.obj core.obj '
                       f'media.lib {SYSTEM} /Fe:engine.exe'], 'engine')


def write_parts(parts, version, expected, made, target=WORK / 'parts.zip'):
    """The list comes first: what the game files must be and what the results will be."""
    rows = [('version', version)]
    rows += [('entry', n, h) for n, h in sorted((expected['kpf_entries'] | expected['ramses_scripts']).items())]
    rows += [('movie', n.removesuffix('-en.ogv'), h, made.get(f'movies/{n}', '')) for n, h in expected['movies'].items()]
    rows += [('package', n, made.get(f'mods/{n}', '')) for n in (build.PACKAGE, ramses.PACKAGE)]
    files = parts | {'list.txt': ''.join('\t'.join(r) + '\n' for r in rows).encode('ascii')}
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_STORED) as z:
        for name in sorted(files):
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), files[name])


def window_font(face_folder):
    text = ''.join((SOURCE / f).read_text(encoding='utf-8') for f in ('main.cpp', 'core.cpp', 'installer.rc')) + TITLE
    text += ''.join(map(chr, range(32, 127)))
    face = instancer.instantiateVariableFont(TTFont(face_folder / movies.FONT), {'wght': 700})
    cut = subset.Subsetter(subset.Options(layout_features=[], name_IDs=[], hinting=False, notdef_outline=True))
    cut.populate(text=text)
    cut.subset(face)
    for number in (1, 4, 6):
        face['name'].setName('InstallerSerif', number, 3, 1, 0x409)
    face['name'].setName('Regular', 2, 3, 1, 0x409)
    face['OS/2'].usWeightClass, face['OS/2'].fsSelection, face['head'].macStyle = 400, 0x40, 0
    face.save(WORK / 'ui.ttf')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--version', required=True)
    ap.add_argument('--game', required=True, type=Path, help='game folder')
    ap.add_argument('--fonts', required=True, type=Path, help='folder with the two font files')
    ap.add_argument('--engine', action='store_true', help='stop before the window')
    args = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    libraries()
    compile_libraries()
    engine()
    parts, expected = collect(args.game, args.fonts)
    write_parts(parts, args.version, expected, {})
    made = WORK / 'made'
    shutil.rmtree(made, ignore_errors=True)
    subprocess.run([str(WORK / 'engine.exe'), 'make', str(args.game), str(WORK / 'parts.zip'), str(made)], check=True)
    write_parts(parts, args.version, expected, {f.relative_to(made).as_posix(): digest(f.read_bytes()) for f in made.rglob('*') if f.is_file()})
    if args.engine:
        return

    import draw_installer
    draw_installer.draw_all(WORK, args.fonts / movies.FONT, args.version)
    window_font(args.fonts)
    numbers = ','.join((args.version.split('.') + ['0'] * 4)[:4])
    (WORK / 'version.h').write_text(f'#define TITLE_TEXT "{TITLE}"\n#define VERSION_TEXT "{args.version}"\n#define VERSION_NUMBERS {numbers}\n',
                                    encoding='utf-8')
    src = os.path.relpath(SOURCE, WORK)
    compile_with_msvc([f'rc /nologo /I. /I{src} /fo installer.res {src}/installer.rc',
                       f'cl {CXX} /I. /Izlib-1.4 {src}/main.cpp make.obj movie.obj core.obj installer.res media.lib /Fe:installer.exe '
                       f'/link /SUBSYSTEM:WINDOWS /MANIFEST:NO {SYSTEM}'], 'window')
    target = ROOT / 'dist' / f'PowerSlave-Exhumed-CN-v{args.version}.exe'
    shutil.copyfile(WORK / 'installer.exe', target)
    print(f'{target}  {target.stat().st_size} bytes  sha256 {digest(target.read_bytes())}')


if __name__ == '__main__':
    sys.exit(main())
