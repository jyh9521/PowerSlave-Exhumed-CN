"""Build the optional package that shows Chinese subtitles while King Ramses speaks.

The game has no subtitle support, so each line is a sprite in front of the player,
switched by the same counter that drives the lip movement (30 steps per second)."""
import argparse
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

import build
import fonts
from movies import parse_srt

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = 'PowerslaveCN-Ramses.kpf'
FONT, WEIGHT, SIZE = 'NotoSerifSC-VF.ttf', 700, 36
SHEET, CELL_W, CELL_H = (2048, 4096), 1024, 56
STEPS, SCALE = 30, 0.23
SPRITE = 'misc/ramses_subtitle'
SPEECHES = 14

# Map script, first speech number, script slot, English speeches, where the player is held, what the view turns to.
MAPS = {
    'scripts/map/TOMB_script.txt': dict(first=1, slot=9, count=12, eye=(0, 2816, -864), target=(-13, 3143, -734)),
    'scripts/map/TOMBEND_script.txt': dict(first=13, slot=12, count=2, eye=(0, 2816, -224), target=(0, 3136, -64)),
}


def place(eye, target, ahead=130, below=49, view=98):
    """A point in front of the eyes, below the centre of the view."""
    d = [t - e for t, e in zip(target, eye)]
    size = sum(v * v for v in d) ** 0.5
    x, y, z = (v / size for v in d)
    flat = (x * x + y * y) ** 0.5
    up = (-x * z / flat, -y * z / flat, flat)
    base = (eye[0], eye[1], eye[2] + view)
    return tuple(b + ahead * v - below * u for b, v, u in zip(base, (x, y, z), up))


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f'expected one match in the map script: {old!r}')
    return text.replace(old, new)


def patch(text, spec, cues):
    """cues: (speech index in this map, first step, last step, frame)."""
    newline = '\r\n' if '\r\n' in text else '\n'
    text = text.replace('\r\n', '\n')
    slot = spec['slot']
    x, y, z = place(spec['eye'], spec['target'])
    rows = ',\n'.join('    ' + ', '.join(map(str, cue)) for cue in cues)
    text = replace_once(text, 'kexSlaveActor @ramses;\n', f'''kexSlaveActor @ramses;
kexSlaveActor @subtitle;

const array<int> g_subtitleCues =
{{
{rows}
}};
''')
    text = replace_once(text, 'void EndRamsesEvent(kexSlaveActor @instigator)\n{\n', f'''void EndRamsesEvent(kexSlaveActor @instigator)
{{
    kexSlaveLevelScript::Halt({slot});

    if(!(subtitle is null))
    {{
        subtitle.Remove();
        @subtitle = null;
    }}

''')
    sound = '    kexSlaveEvents::PlaySound(g_npRamsesTalkEvents[currentRamsesTalkEvent].m_strSfx);\n'
    text = replace_once(text, sound, sound + f'''
    if(currentRamsesTalkEvent < {spec['count']})
    {{
        @subtitle = ObjectFactory().SpawnActor("Obj_Ramses_Body_Rest", {x:.1f}f, {y:.1f}f, {z:.1f}f, 0, instigator.GetSector());
        subtitle.GetScale() = {SCALE}f;
        subtitle.ChangeAnim("{SPRITE}");
        kexSlaveLevelScript::CallDelayed({slot}, instigator, 0.0f);
    }}

''')
    text = text.rstrip('\n') + f'''

//
// script {slot}
//

$script {slot}
{{
    int subtitleFrame = 0;

    for(uint i = 0; i < g_subtitleCues.length(); i += 4)
    {{
        if(g_subtitleCues[i] == int(currentRamsesTalkEvent) &&
           int(ramsesTalkFramePos) >= g_subtitleCues[i+1] &&
           int(ramsesTalkFramePos) < g_subtitleCues[i+2])
        {{
            subtitleFrame = g_subtitleCues[i+3];
        }}
    }}

    subtitle.SetFrameID(subtitleFrame);

    delay(1.0f / 60.0f);
    $restart;
}}
'''
    return text.replace('\n', newline)


def draw(lines, face):
    """Return the sheet and the sprite and animation definitions. Frame 0 is empty."""
    sheet = Image.new('RGBA', SHEET, (0, 0, 0, 0))
    pen = ImageDraw.Draw(sheet)
    sprites = [f'texture "sprites/{SPRITE}.png"\n', 'sprite 0 0 0 8 8\n']
    frames = [(0, -4, -4)]
    for i, text in enumerate(lines, 1):
        x, y = i % 2 * CELL_W, i // 2 * CELL_H
        box = face.getbbox(text)
        if box[2] - box[0] > CELL_W - 16 or y + CELL_H > SHEET[1]:
            raise SystemExit(f'subtitle does not fit: {text}')
        pen.text((x + CELL_W / 2, y + CELL_H / 2), text, font=face, anchor='mm',
                 fill=(255, 226, 150, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
        sprites.append(f'sprite {i} {x} {y} {CELL_W} {CELL_H}\n')
        frames.append((i, -CELL_W // 2, -CELL_H // 2))
    anim = ''.join(f'''    frame
    {{
        delay -1
        sprites
        {{
            {{ "{SPRITE}", {i}, {x}, {y}, 0 }}
        }}
    }}

''' for i, x, y in frames)
    return sheet, ''.join(sprites), f"{SPRITE.split('/')[1]}\n{{\n{anim}}}\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--game', required=True, type=Path, help='game folder')
    ap.add_argument('--fonts', required=True, type=Path, help='folder with the two font files')
    ap.add_argument('--out', type=Path, default=ROOT / 'dist')
    args = ap.parse_args()

    expected = json.loads((ROOT / 'docs/inputs.json').read_text(encoding='utf-8'))['ramses_scripts']
    with zipfile.ZipFile(args.game / 'PowerslaveEX.kpf') as z:
        source = {name: z.read(name) for name in expected}
        if f'sprites/{SPRITE}.png' in z.namelist():
            raise SystemExit('the sprite name is already used by the game')
    wrong = [n for n, data in source.items() if hashlib.sha256(data).hexdigest() != expected[n]]
    if wrong:
        raise SystemExit('unsupported input: ' + ', '.join(wrong))

    speeches = [parse_srt((ROOT / f'locales/zh-CN/ramses/{i:02d}.srt').read_text(encoding='utf-8'))
                for i in range(1, SPEECHES + 1)]
    lines = list(dict.fromkeys(text for cues in speeches for _, _, text in cues))
    sheet, sprites, anim = draw(lines, fonts.load_face(args.fonts / FONT, SIZE, WEIGHT))
    png = io.BytesIO()
    sheet.save(png, 'PNG')
    files = {f'sprites/{SPRITE}.png': png.getvalue(),
             f'sprites/{SPRITE}_sprite.txt': sprites.encode('ascii'),
             f'sprites/{SPRITE}_anim.txt': anim.encode('ascii')}
    for name, spec in MAPS.items():
        cues = [(k, round(start * STEPS), round(end * STEPS), lines.index(text) + 1)
                for k in range(spec['count'])
                for start, end, text in speeches[spec['first'] - 1 + k]]
        files[name] = patch(source[name].decode('cp1252'), spec, cues).encode('cp1252')

    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / PACKAGE
    build.write_kpf(target, files)
    with zipfile.ZipFile(target) as z:
        if any(z.read(n) != data for n, data in files.items()):
            raise SystemExit('package does not read back')
    print(f'{target}  {target.stat().st_size} bytes  sha256 {hashlib.sha256(target.read_bytes()).hexdigest()}')


if __name__ == '__main__':
    sys.exit(main())
