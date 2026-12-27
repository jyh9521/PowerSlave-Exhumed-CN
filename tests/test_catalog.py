import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import catalog  # noqa: E402
import fonts  # noqa: E402

LOC = 'a_1 = "One"   \r\nb_2 = "Two ${0}\\nlines"\r\n\r\nb_2 <ps4 ps5> = "Pad"\r\n'


def table(**targets):
    src = catalog.parse_loc(LOC)
    ids = {'a': 'a_1', 'b': 'b_2', 'p': 'b_2 <ps4 ps5>'}
    return {ids[k]: dict(id=ids[k], role='other', source_sha256=catalog.sha(src[ids[k]]), target=v)
            for k, v in targets.items()}


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.src = catalog.parse_loc(LOC)

    def test_round_trip_is_exact(self):
        same = {k: {'target': v} for k, v in self.src.items()}
        self.assertEqual(catalog.translate_loc(LOC, same), LOC)

    def test_good_table(self):
        t = table(a='一', b='二${0}\\n行', p='手柄')
        self.assertEqual(catalog.check(self.src, t), [])
        self.assertIn('a_1 = "一"   \r\n', catalog.translate_loc(LOC, t))

    def test_problems_are_found(self):
        cases = {'missing': table(a='一', b='二${0}\\n行'),
                 'placeholders': table(a='一', b='二\\n行', p='手柄'),
                 'line breaks': table(a='一', b='二${0}行', p='手柄'),
                 'quote': table(a='一"', b='二${0}\\n行', p='手柄'),
                 'full stop': table(a='保存成功。', b='二${0}\\n行', p='手柄'),
                 'dash': table(a='一——', b='二${0}\\n行', p='手柄')}
        for word, t in cases.items():
            with self.subTest(word):
                self.assertIn(word, '\n'.join(catalog.check(self.src, t)))

    def test_changed_source(self):
        t = table(a='一', b='二${0}\\n行', p='手柄')
        t['a_1']['source_sha256'] = '0' * 64
        self.assertIn('source text changed', catalog.check(self.src, t)[0])

    def test_full_stop_rule(self):
        self.assertEqual(catalog.sentence_problems('保存完成，请继续。'), [])
        self.assertEqual(catalog.sentence_problems('保存完成，请继续。按键返回。'), ['按键返回。'])

    def test_kfont(self):
        text = 'texture "x"\nscale 0.5\nunicode\npadwidth 2.0\n\nmapchar\n{\n  65 0 1 22 14 -2 // A\n}\n'
        self.assertEqual(fonts.parse_kfont(text), (0.5, 2.0, {65: (0, 1, 22, 14, -2)}))


if __name__ == '__main__':
    unittest.main()
