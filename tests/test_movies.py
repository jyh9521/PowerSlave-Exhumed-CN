import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import install  # noqa: E402
import movies  # noqa: E402


class SubtitleTest(unittest.TestCase):
    def test_files_parse_and_are_readable(self):
        for name, length in (('intro', 131.2), ('goodend', 40), ('badend', 42.6)):
            cues = movies.parse_srt((ROOT / f'locales/zh-CN/movies/{name}.srt').read_text(encoding='utf-8'))
            self.assertEqual(movies.check(cues, length), [])

    def test_overlap_is_reported(self):
        self.assertTrue(movies.check([(0, 2, '一'), (1, 3, '二')], 9))


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.game, self.dist = Path(tmp.name) / 'game', Path(tmp.name) / 'dist'
        for folder in (self.game, self.dist):
            (folder / 'movies').mkdir(parents=True)
        self.live = self.game / 'movies/a.ogv'
        self.live.write_bytes(b'old')
        (self.dist / 'movies/a.ogv').write_bytes(b'new')
        self.expected = {'a.ogv': hashlib.sha256(b'old').hexdigest()}

    def test_twice_then_restore(self):
        for _ in range(2):
            install.install(self.game, self.dist, self.expected)
            self.assertEqual(self.live.read_bytes(), b'new')
        install.restore(self.game, self.expected)
        self.assertEqual(self.live.read_bytes(), b'old')
        self.assertFalse((self.game / 'movies/original').exists())

    def test_unknown_movie_is_left_alone(self):
        self.live.write_bytes(b'other')
        with self.assertRaises(SystemExit):
            install.install(self.game, self.dist, self.expected)
        self.assertEqual(self.live.read_bytes(), b'other')


if __name__ == '__main__':
    unittest.main()
