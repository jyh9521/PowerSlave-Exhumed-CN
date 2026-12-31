"""The file operations of the installer, on a small invented game. Needs tools/build_installer.py --engine and FFmpeg."""
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import build_installer as B  # noqa: E402

ENGINE = B.WORK / 'engine.exe'
NO_GAME, READY, INSTALLED, PARTIAL, OTHER, UNSUPPORTED = range(10, 16)
NAMES = ('intro', 'goodend', 'badend')
KEPT = 'movies/original/'


def picture(size, colour):
    data = io.BytesIO()
    Image.new('RGBA', size, colour).save(data, 'PNG')
    return data.getvalue()


def entries():
    text = ('one two three four five six seven\n' * 9).encode()
    out = {'localization/loc_english.txt': text, 'gfx/title_backdrop.png': picture((8, 8), 'red')}
    out |= {f'scripts/map/{m}_script.txt': text for m in ('TOMB', 'TOMBEND')}
    return out | {f'fonts/{f}.png': picture((8, 8), 'white') for f in ('bigfont', 'smallfont')}


def parts(number):
    """An invented translation; the number makes the versions different."""
    old, new = entries(), f'第{number}版'.encode()
    out = {f'{n}.delta': B.delta(d, d[:90] + new + d[120:]) for n, d in old.items() if n.endswith('.txt')}
    out['gfx/title_backdrop.png'] = picture((8, 8), (0, 0, number, 255))
    out['sprites/misc/ramses_subtitle.png'] = picture((4, 4), 'blue')
    for f in ('bigfont', 'smallfont'):
        out |= {f'fonts/{f}.png': picture((16, 16), (number, 0, 0, 0)), f'fonts/{f}.kfont': new, f'fonts/{f}.latin': b'1 2 3\n0 0 4 4 2 2 8 8'}
    for m in NAMES:
        out |= {f'movies/{m}.png': picture((1280, 96), (255, 255, 90 * number, 255)), f'movies/{m}.txt': b'2 5'}
    return out


def files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}


@unittest.skipUnless(ENGINE.exists() and shutil.which('ffmpeg'), 'the engine is not built')
class InstallerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name)
        game = cls.base / '原版 game'
        (game / 'movies').mkdir(parents=True)
        (game / 'mods').mkdir()
        (game / 'mods/other.kpf').write_bytes(b'not ours')
        with zipfile.ZipFile(game / 'PowerslaveEX.kpf', 'w') as z:
            for name, data in (entries() | {'unrelated': b'x' * 5000}).items():
                z.writestr(name, data)
        for i, name in enumerate(NAMES):
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'testsrc=1280x1080:r=30:d=0.{2 + i}', '-f', 'lavfi', '-i', f'sine=d=0.{2 + i}',
                            '-pix_fmt', 'yuv420p', '-c:v', 'libtheora', '-c:a', 'libvorbis', str(game / f'movies/{name}-en.ogv')], check=True)
        cls.game, cls.original = game, files(game)
        expected = {'kpf_entries': {n: B.digest(d) for n, d in entries().items()}, 'ramses_scripts': {},
                    'movies': {f'{n}-en.ogv': B.digest(cls.original[f'movies/{n}-en.ogv']) for n in NAMES}}
        cls.package, cls.result = {}, {}
        for number in (1, 2):
            archive, made = cls.base / f'{number}.zip', cls.base / f'made{number}'
            B.write_parts(parts(number), f'0.{number}', expected, {}, archive)
            subprocess.run([str(ENGINE), 'make', str(game), str(archive), str(made)], check=True)
            cls.result[number] = files(made)
            B.write_parts(parts(number), f'0.{number}', expected, {n: B.digest(d) for n, d in files(made).items()}, archive)
            cls.package[number] = archive

    def copy(self, name='copy'):
        target = Path(tempfile.mkdtemp(dir=self.base)) / name
        shutil.copytree(self.game, target)
        return target

    def run_engine(self, game, action, number, stop=0):
        r = subprocess.run([str(ENGINE), action, str(game), str(self.package[number]), str(stop)], capture_output=True)
        return r.returncode, r.stdout.decode('utf-8').strip()

    def expect(self, game, action, number, code):
        got = self.run_engine(game, action, number)
        self.assertEqual(got[0], code, (action, got))
        return got[1]

    def is_version(self, game, number):
        backup = {KEPT + f'{n}-en.ogv': self.original[f'movies/{n}-en.ogv'] for n in NAMES}
        self.assertEqual(files(game), self.original | self.result[number] | backup)

    def is_original(self, game):
        self.assertEqual(files(game), self.original)
        self.assertFalse((game / 'movies/original').exists())

    def test_install_twice_update_remove(self):
        g = self.copy('游戏 copy')
        self.expect(g, 'inspect', 1, READY)
        self.expect(g, 'install', 1, 0)
        self.is_version(g, 1)
        self.expect(g, 'inspect', 1, INSTALLED)
        before = {p: p.stat().st_mtime_ns for p in g.rglob('*') if p.is_file()}
        self.expect(g, 'install', 1, 0)
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in g.rglob('*') if p.is_file()})
        self.expect(g, 'inspect', 2, OTHER)
        self.expect(g, 'install', 2, 0)
        self.is_version(g, 2)
        self.expect(g, 'uninstall', 2, 0)
        self.is_original(g)
        self.expect(g, 'uninstall', 2, 0)
        self.is_original(g)

    def test_the_subtitle_is_in_the_picture_and_the_sound_is_kept(self):
        g = self.copy()
        self.expect(g, 'install', 1, 0)

        def read(path, *what):
            return subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), *what, '-'], capture_output=True, check=True).stdout
        sound = ('-map', '0:a', '-c', 'copy', '-f', 'md5')
        for n in NAMES:
            old, new = g / KEPT / f'{n}-en.ogv', g / f'movies/{n}-en.ogv'
            self.assertEqual(read(old, *sound), read(new, *sound))
            a, b = (read(p, '-vf', 'crop=1280:80:0:1000', '-pix_fmt', 'gray', '-f', 'rawvideo') for p in (old, new))
            self.assertEqual(len(a), len(b))
            size, bright = 1280 * 80, []
            for i in range(0, len(b), size):
                bright.append(sum(b[i:i + size]) / size > 235)
            self.assertEqual([i for i, v in enumerate(bright) if v], [2, 3, 4])

    def test_steam_put_originals_back(self):
        g = self.copy()
        self.expect(g, 'install', 1, 0)
        (g / 'movies/intro-en.ogv').write_bytes(self.original['movies/intro-en.ogv'])
        self.expect(g, 'inspect', 1, PARTIAL)
        self.expect(g, 'install', 1, 0)
        self.is_version(g, 1)
        (g / 'mods/PowerslaveCN.kpf').unlink()
        self.expect(g, 'install', 1, 0)
        self.is_version(g, 1)

    def test_wrong_files_are_refused(self):
        self.expect(self.base, 'inspect', 1, NO_GAME)
        self.expect(self.base, 'install', 1, 1)
        for name in ('movies/goodend-en.ogv', 'PowerslaveEX.kpf'):
            for data in (b'something else', self.original[name].replace(b'one two', b'one 2wo').replace(b'theora', b'tHeora')):
                g = self.copy()
                (g / name).write_bytes(data)
                before = files(g)
                self.expect(g, 'inspect', 1, UNSUPPORTED)
                self.expect(g, 'install', 1, 1)
                self.assertEqual(files(g), before)

    def test_missing_or_broken_backup(self):
        for number, broken in ((1, True), (2, False)):
            g = self.copy()
            self.expect(g, 'install', 1, 0)
            kept = g / KEPT / 'intro-en.ogv'
            kept.write_bytes(b'broken') if broken else kept.unlink()
            before = files(g)
            self.expect(g, 'install', 2, 1)
            self.assertEqual(files(g), before)
            self.assertIn('intro-en.ogv', self.expect(g, 'uninstall', 1, 1))
            now = files(g)
            self.assertEqual(now['movies/intro-en.ogv'], self.result[1]['movies/intro-en.ogv'])
            self.assertEqual(now['movies/badend-en.ogv'], self.original['movies/badend-en.ogv'])
            self.assertNotIn('mods/PowerslaveCN.kpf', now)

    def test_file_in_use(self):
        g = self.copy()
        with open(g / 'movies/badend-en.ogv', 'rb'):  # may be read, but not replaced
            self.expect(g, 'install', 1, 1)
        self.expect(g, 'install', 1, 0)
        self.is_version(g, 1)

    def test_damaged_installer(self):
        g = self.copy()
        data = bytearray(self.package[1].read_bytes())
        at = data.index('第1版'.encode())
        data[at] ^= 1
        bad = self.base / 'bad.zip'
        bad.write_bytes(data)
        r = subprocess.run([str(ENGINE), 'install', str(g), str(bad)], capture_output=True)
        self.assertIn(r.returncode, (1, 3))
        self.is_original(g)

    def test_interruption_everywhere(self):
        """The process ends before the n-th change to the disk; installing and removing must both work from there."""
        plans = {'install': [('install', 2)], 'update': [('install', 1), ('install', 2)], 'remove': [('install', 2), ('uninstall', 2)]}

        def cut(plan, stop):
            for action in ('install', 'uninstall'):
                g = self.copy()
                for a, n in plan[:-1]:
                    self.expect(g, a, n, 0)
                code, text = self.run_engine(g, *plan[-1], stop)
                if code != 99:
                    self.assertEqual(code, 0, text)
                    return False
                self.expect(g, action, 2, 0)
                self.is_version(g, 2) if action == 'install' else self.is_original(g)
            return True
        for name, plan in plans.items():
            with self.subTest(name), ThreadPoolExecutor(4) as pool:
                hit = list(pool.map(lambda n: cut(plan, n), range(1, 25)))
                self.assertGreater(sum(hit), 7)
                self.assertFalse(hit[-1], 'not all places were covered')


if __name__ == '__main__':
    unittest.main()
