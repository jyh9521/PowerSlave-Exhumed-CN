"""Burn the Chinese subtitles into the intro and ending movies."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

import fonts

ROOT = Path(__file__).resolve().parent.parent
FONT, WEIGHT, SIZE = 'NotoSerifSC-VF.ttf', 700, 48
WIDTH, HEIGHT, STRIP = 1280, 1080, 96  # the pages end above the bottom strip
MOVIES = ('intro', 'goodend', 'badend')
STAMP = re.compile(r'(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)')


def parse_srt(text):
    cues = []
    for block in re.split(r'\n\s*\n', text.strip()):
        lines = block.strip().split('\n')
        match = STAMP.fullmatch(lines[1].strip())
        if not match or len(lines) != 3:
            raise ValueError(f'bad subtitle block: {block!r}')
        n = [int(v) for v in match.groups()]
        start, end = (n[i] * 3600 + n[i + 1] * 60 + n[i + 2] + n[i + 3] / 1000 for i in (0, 4))
        cues.append((start, end, lines[2].strip()))
    return cues


def check(cues, duration):
    problems, last = [], 0
    for start, end, text in cues:
        if start < last or end <= start or end > duration:
            problems.append(f'bad timing: {text}')
        if len(text) > 25 or len(text) / (end - start) > 9:
            problems.append(f'too long to read: {text}')
        last = end
    return problems


def strip(text, face):
    image = Image.new('RGBA', (WIDTH, STRIP), (0, 0, 0, 0))
    box = face.getbbox(text)
    if box[2] - box[0] > WIDTH - 40:
        raise SystemExit(f'subtitle is too wide: {text}')
    ImageDraw.Draw(image).text((WIDTH / 2, STRIP / 2), text, font=face, anchor='mm',
                               fill=(240, 226, 196, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
    return image


def probe(path):
    run = subprocess.run(['ffprobe', '-v', 'error', '-of', 'json', '-show_entries',
                          'format=duration:stream=codec_name,width,height,r_frame_rate', str(path)],
                         check=True, capture_output=True, text=True)
    return json.loads(run.stdout)


def build(source, cues, face, target):
    with tempfile.TemporaryDirectory() as tmp:
        tmp, lines, last = Path(tmp), ['ffconcat version 1.0'], 0
        Image.new('RGBA', (WIDTH, STRIP), (0, 0, 0, 0)).save(tmp / 'blank.png')
        for i, (start, end, text) in enumerate(cues):
            strip(text, face).save(tmp / f'{i}.png')
            if start > last:
                lines += ['file blank.png', f'duration {start - last:.3f}']
            lines += [f'file {i}.png', f'duration {end - start:.3f}']
            last = end
        lines += ['file blank.png', 'duration 1', 'file blank.png']
        (tmp / 'list.txt').write_text('\n'.join(lines), encoding='ascii')
        command = ['ffmpeg', '-v', 'error', '-y', '-i', str(source), '-f', 'concat', '-i', str(tmp / 'list.txt'),
                   '-filter_complex', f'[0:v][1:v]overlay=0:{HEIGHT - STRIP}[v]', '-map', '[v]', '-map', '0:a',
                   '-pix_fmt', 'yuv420p', '-c:v', 'libtheora', '-q:v', '8', '-g', '64', '-c:a', 'copy', str(target)]
        subprocess.run(command, check=True)
    before, after = probe(source), probe(target)
    if before['streams'] != after['streams']:
        raise SystemExit(f'{target.name}: streams differ from the original')
    if abs(float(before['format']['duration']) - float(after['format']['duration'])) > 0.1:
        raise SystemExit(f'{target.name}: length differs from the original')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--game', required=True, type=Path, help='game folder with the original movies')
    ap.add_argument('--fonts', required=True, type=Path, help='folder with the two font files')
    ap.add_argument('--out', type=Path, default=ROOT / 'dist' / 'movies')
    args = ap.parse_args()

    expected = json.loads((ROOT / 'docs/inputs.json').read_text(encoding='utf-8'))
    args.out.mkdir(parents=True, exist_ok=True)
    face = fonts.load_face(args.fonts / FONT, SIZE, WEIGHT)

    def one(name):
        file = f'{name}-en.ogv'
        source = args.game / 'movies' / 'original' / file  # present once the subtitles are installed
        if not source.exists():
            source = args.game / 'movies' / file
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected['movies'][file]:
            raise SystemExit(f'unsupported input: {source}')
        cues = parse_srt((ROOT / f'locales/zh-CN/movies/{name}.srt').read_text(encoding='utf-8'))
        problems = check(cues, float(probe(source)['format']['duration']))
        if problems:
            raise SystemExit('\n'.join(problems))
        build(source, cues, face, args.out / file)
        return args.out / file

    with ThreadPoolExecutor(len(MOVIES)) as pool:
        for path in pool.map(one, MOVIES):
            print(f'{path}  {path.stat().st_size} bytes')


if __name__ == '__main__':
    sys.exit(main())
