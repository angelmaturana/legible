#!/usr/bin/env python3
"""legible/compact_images.py: a recorded PNG is copied as it is; any other is optimised by the build."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
os.environ.pop('SITE_URL', None)
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / 'legible'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import compact_images  # noqa: E402
import fixtures  # noqa: E402
import images  # noqa: E402


class TestCompactImages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = fixtures.make_clean_project(Path(tmp.name))
        self.static = self.root / 'src' / 'static'
        self.png = fixtures.write_bytes(self.root, 'src/static/images/card.png', self.loose_png(40))

    @staticmethod
    def loose_png(size):
        """A valid PNG that can be made smaller: its pixels are stored without compression."""
        import struct
        import zlib
        data = fixtures.png_header(size, size)
        pixels = zlib.compress((b'\0' + b'\0' * size * 4) * size, 0)
        chunk = b'IDAT' + pixels
        start, end = data.index(b'IDAT') - 4, data.index(b'IEND') - 4
        return data[:start] + struct.pack('>I', len(pixels)) + chunk + struct.pack('>I', zlib.crc32(chunk)) + data[end:]

    def build(self):
        """The image results of a build, by path."""
        diagnostics = build.BuildDiagnostics()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(build.build(self.root, diagnostics=diagnostics))
        return {item.path: item for item in diagnostics.image_report.results}

    def dist(self):
        return {p.relative_to(self.root / 'dist'): p.read_bytes() for p in (self.root / 'dist').rglob('*.png')}

    def test_the_published_images_are_the_same_with_and_without_the_record(self):
        self.assertEqual(self.build()['images/card.png'].status, 'optimized')
        before = self.dist()
        done = compact_images.compact(self.root)
        self.assertIn(self.png, [path for path, _before, _after in done])
        self.assertEqual(self.build()['images/card.png'].method, 'already-recorded')
        self.assertEqual(self.dist(), before)
        self.assertEqual(self.png.read_bytes(), before[Path('images/card.png')])

    def test_a_recorded_image_is_not_worked_out_again(self):
        compact_images.compact(self.root)
        with mock.patch.object(images, 'optimize_bytes', wraps=images.optimize_bytes) as optimise:
            self.build()
        self.assertNotIn('.png', [call.args[1] for call in optimise.call_args_list])
        self.assertEqual(compact_images.compact(self.root), [])

    def test_a_new_or_changed_image_is_optimised_as_always(self):
        compact_images.compact(self.root)
        self.png.write_bytes(self.loose_png(41))
        self.assertEqual(compact_images.pending(self.root), [self.png])
        self.assertEqual(self.build()['images/card.png'].status, 'optimized')

    def test_an_image_that_is_gone_leaves_the_record(self):
        compact_images.compact(self.root)
        self.png.unlink()
        compact_images.compact(self.root)
        self.assertNotIn('images/card.png', json.loads((self.root / compact_images.RECORD).read_text(encoding='utf-8')))

    def test_an_unreadable_record_only_costs_time(self):
        for text in ('', '[]', '{"a": ["b"]}', '{'):
            with self.subTest(text=text):
                fixtures.write(self.root, 'src/data/compact-images.json', text)
                self.assertEqual(compact_images.load_record(self.root), frozenset())
                self.assertEqual(self.build()['images/card.png'].status, 'optimized')

    def test_an_image_that_is_not_valid_is_named(self):
        self.png.write_bytes(b'not a png')
        with self.assertRaisesRegex(images.ImageOptimizationError, r'card\.png: '):
            compact_images._compact(self.png)

    def test_the_extension_in_capitals_counts(self):
        upper = self.png.rename(self.png.with_name('CARD.PNG'))
        self.assertIn(upper, compact_images.pending(self.root))


if __name__ == '__main__':
    unittest.main()
