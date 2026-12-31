import io
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import title  # noqa: E402


class TitleTest(unittest.TestCase):
    def test_only_the_logo_area_changes(self):
        rng = np.random.default_rng(1)
        before = rng.integers(20, 60, (1080, 1920, 3), dtype=np.uint8)
        png = io.BytesIO()
        Image.fromarray(before).save(png, 'PNG')
        after = np.asarray(Image.open(io.BytesIO(title.build(png.getvalue()))))
        self.assertEqual(after.shape, before.shape)
        changed = (after != before).any(-1)
        self.assertTrue(changed[60:350, 530:1390].mean() > .5)
        changed[45:365, 480:1445] = False
        self.assertFalse(changed.any())


if __name__ == '__main__':
    unittest.main()
