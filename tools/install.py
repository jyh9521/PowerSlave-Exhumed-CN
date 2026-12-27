"""Copy the built files into the game folder, or put the original movies back."""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ('PowerslaveCN.kpf', 'PowerslaveCN-Ramses.kpf')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def install(game, dist, expected):
    done = []
    for package in PACKAGES:
        if (dist / package).exists():
            (game / 'mods').mkdir(exist_ok=True)
            shutil.copyfile(dist / package, game / 'mods' / package)
            done.append(f'mods/{package}')
    for name, original in expected.items():
        built, live, kept = dist / 'movies' / name, game / 'movies' / name, game / 'movies' / 'original' / name
        if not built.exists():
            continue
        if digest(live) == original:
            kept.parent.mkdir(exist_ok=True)
            shutil.copyfile(live, kept)
        if not kept.exists() or digest(kept) != original:
            raise SystemExit(f'{live} is not the original and has no backup, nothing was replaced')
        shutil.copyfile(built, live)
        done.append(f'movies/{name}')
    return done


def restore(game, expected):
    done = []
    for package in PACKAGES:
        if (game / 'mods' / package).exists():
            (game / 'mods' / package).unlink()
            done.append(f'mods/{package}')
    for name, original in expected.items():
        kept = game / 'movies' / 'original' / name
        if kept.exists() and digest(kept) == original:
            shutil.copyfile(kept, game / 'movies' / name)
            kept.unlink()
            done.append(f'movies/{name}')
    folder = game / 'movies' / 'original'
    if folder.exists() and not any(folder.iterdir()):
        folder.rmdir()
    return done


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--game', required=True, type=Path, help='game folder')
    ap.add_argument('--dist', type=Path, default=ROOT / 'dist')
    ap.add_argument('--restore', action='store_true', help='remove the translation')
    args = ap.parse_args()
    if not (args.game / 'PowerslaveEX.kpf').exists():
        raise SystemExit('PowerslaveEX.kpf not found, check the game folder')
    expected = json.loads((ROOT / 'docs/inputs.json').read_text(encoding='utf-8'))['movies']
    done = restore(args.game, expected) if args.restore else install(args.game, args.dist, expected)
    print('\n'.join(done) or 'nothing to do')


if __name__ == '__main__':
    sys.exit(main())
