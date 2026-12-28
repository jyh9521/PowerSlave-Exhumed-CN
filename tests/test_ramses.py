import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import ramses  # noqa: E402
from movies import check, parse_srt  # noqa: E402

LENGTHS = (116.4, 19.4, 37, 33.2, 30.2, 26.7, 29.1, 25.7, 19.5, 27.2, 28.7, 28.5, 48.9, 44.6)
SCRIPT = '''kexSlaveActor @ramses;
void EndRamsesEvent(kexSlaveActor @instigator)
{
}
$script 6
{
    kexSlaveEvents::PlaySound(g_npRamsesTalkEvents[currentRamsesTalkEvent].m_strSfx);
}
'''


class RamsesTest(unittest.TestCase):
    def test_subtitles_fit_the_speeches(self):
        for i, length in enumerate(LENGTHS, 1):
            cues = parse_srt((ROOT / f'locales/zh-CN/ramses/{i:02d}.srt').read_text(encoding='utf-8'))
            self.assertEqual(check(cues, length), [], i)

    def test_patch_keeps_line_endings_and_braces(self):
        spec = ramses.MAPS['scripts/map/TOMB_script.txt']
        out = ramses.patch(SCRIPT.replace('\n', '\r\n'), spec, [(0, 129, 258, 1)])
        self.assertEqual(out.count('\n'), out.count('\r\n'))
        self.assertEqual(out.count('{'), out.count('}'))
        self.assertIn('$script 9', out)
        self.assertIn('    0, 129, 258, 1\r\n', out)

    def test_unknown_script_is_refused(self):
        with self.assertRaises(SystemExit):
            ramses.patch('', ramses.MAPS['scripts/map/TOMB_script.txt'], [])

    def test_position_is_ahead_and_below(self):
        x, y, z = ramses.place((0, 0, 0), (0, 100, 0), ahead=80, below=50, view=64)
        self.assertEqual((round(x), round(y), round(z)), (0, 80, 14))


if __name__ == '__main__':
    unittest.main()
