#!/usr/bin/env python3
"""Lossless, standard-library-only image optimiser tests.

    python3 -B -m unittest tests.test_images
"""
import ast
import struct
import sys
import tempfile
import random
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'legible'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import images  # noqa: E402
import fixtures  # noqa: E402
import build  # noqa: E402


def png_chunk(kind, payload):
    return (struct.pack('>I', len(payload)) + kind + payload
            + struct.pack('>I', zlib.crc32(kind + payload) & 0xFFFFFFFF))


def make_png(width=64, height=32, *, color_type=6, bit_depth=8, interlace=0, compress_level=1):
    """Create a valid, deliberately unoptimised PNG with repeated scanline patterns."""
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
    pass_rows = []
    for _x, _y, _dx, _dy, pw, ph in images._pass_geometry(width, height, interlace):
        row_bytes = (pw * channels * bit_depth + 7) // 8
        # A regular pattern makes filter selection useful while keeping the pixel data deterministic.
        pixel = bytes((0x20 + (i * 3) % 31 for i in range(row_bytes)))
        row = (pixel * ((row_bytes + len(pixel) - 1) // len(pixel)))[:row_bytes]
        for _ in range(ph):
            pass_rows.append(b'\x00' + row)  # filter None: often much less efficient than a delta filter
    raw = b''.join(pass_rows)
    ihdr = struct.pack('>IIBBBBB', width, height, bit_depth, color_type, 0, 0, interlace)
    compressor = zlib.compressobj(compress_level)
    idat = compressor.compress(raw) + compressor.flush()
    palette = png_chunk(b'PLTE', bytes(range(48))) if color_type == 3 else b''
    return (images.PNG_SIGNATURE + png_chunk(b'IHDR', ihdr) + palette
            + png_chunk(b'tEXt', b'Comment\x00keep metadata')
            + png_chunk(b'IDAT', idat) + png_chunk(b'IEND', b''))


def png_decoded_scanlines(data):
    chunks, _trailing = images._png_chunks(data)
    ihdr = chunks[0][1]
    width, height, depth, colour, _compression, _filter, interlace = struct.unpack('>IIBBBBB', ihdr)
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colour]
    raw = zlib.decompress(b''.join(p for k, p, _r in chunks if k == b'IDAT'))
    result = []
    pos = 0
    bpp = max(1, (channels * depth + 7) // 8)
    for _x, _y, _dx, _dy, pw, ph in images._pass_geometry(width, height, interlace):
        row_bytes = (pw * channels * depth + 7) // 8
        previous = b''
        for _ in range(ph):
            filter_type = raw[pos]
            filtered = raw[pos + 1:pos + 1 + row_bytes]
            row = bytes(images._unfilter_row(filtered, previous, bpp, filter_type))
            result.append(row)
            previous = row
            pos += row_bytes + 1
    return result


def make_png_with_compressed_metadata():
    chunks, _trailing = images._png_chunks(make_png())
    profile = (b'ICC profile tag data and colour characteristics\x00' * 1000)
    ztext = (b'copyright and author metadata repeated safely\x00' * 900)
    itext = (b'Internationalised title metadata repeated safely\x00' * 900)
    metadata = (
        png_chunk(b'iCCP', b'legible-profile\x00\x00' + zlib.compress(profile, 1))
        + png_chunk(b'zTXt', b'Comment\x00\x00' + zlib.compress(ztext, 1))
        + png_chunk(b'iTXt', b'Title\x00\x01\x00en\x00Translated title\x00' + zlib.compress(itext, 1))
    )
    output = bytearray(images.PNG_SIGNATURE)
    for kind, _payload, raw in chunks:
        if kind == b'IDAT':
            output.extend(metadata)
        output.extend(raw)
    return bytes(output), profile, ztext, itext


def make_pretty_svg():
    return (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">\n'
        b'  <!-- Copyright: preserve this notice. -->\n'
        b'  <g>\n'
        b'    <path d="M0 0 L20 20" fill="#123456" />\n'
        b'  </g>\n'
        b'  <text x="1" y="10">Hello <tspan>Legible</tspan> !</text>\n'
        b'  <title> Brand   title </title>\n'
        b'</svg>\n'
    )


def jpeg_segment(marker, payload):
    return b'\xff' + bytes((marker,)) + struct.pack('>H', len(payload) + 2) + payload


def make_jpeg_with_duplicate_tables():
    dqt_table = b'\x00' + bytes([1]) * 64
    dht_table = b'\x00' + bytes([1]) + bytes(15) + b'\x00'
    sof_payload = bytes((8,)) + struct.pack('>HHB', 16, 16, 1) + b'\x01\x11\x00'
    sos_payload = b'\x01\x01\x00\x00\x3f\x00'
    return (b'\xff\xd8' + jpeg_segment(0xDB, dqt_table) + jpeg_segment(0xDB, dqt_table)
            + jpeg_segment(0xC4, dht_table) + jpeg_segment(0xC4, dht_table)
            + jpeg_segment(0xC0, sof_payload) + jpeg_segment(0xDA, sos_payload)
            + b'\x12\x34\xff\x00\x56\xff\xd9' + b'padding')


def make_webp_with_trailing_data():
    image_chunk = b'VP8L' + struct.pack('<I', 5) + b'\x2f\x00\x00\x00\x00' + b'\x00'
    exif_data = b'Exif\x00\x00metadata'
    exif_chunk = b'EXIF' + struct.pack('<I', len(exif_data)) + exif_data + (b'\x00' if len(exif_data) & 1 else b'')
    body = b'WEBP' + image_chunk + exif_chunk
    return b'RIFF' + struct.pack('<I', len(body)) + body + b'trailing-padding'


class TestPngOptimisation(unittest.TestCase):
    def test_png_filters_and_deflate_reduce_size_without_changing_decoded_rows(self):
        original = make_png()
        optimised, fmt, method = images.optimize_bytes(original, '.png')
        self.assertEqual(fmt, 'png')
        self.assertIn(method, ('png-filter-and-deflate', 'already-compact'))
        self.assertLess(len(optimised), len(original))
        self.assertEqual(png_decoded_scanlines(optimised), png_decoded_scanlines(original))
        chunks, trailing = images._png_chunks(optimised)
        self.assertEqual(trailing, b'')
        self.assertIn((b'tEXt', b'Comment\x00keep metadata'), [(k, p) for k, p, _r in chunks])

    def test_adam7_interlaced_png_is_recompressed_without_pixel_changes(self):
        original = make_png(33, 25, interlace=1)
        optimised, _fmt, _method = images.optimize_bytes(original, '.png')
        self.assertEqual(png_decoded_scanlines(optimised), png_decoded_scanlines(original))

    def test_grayscale_indexed_rgb_and_sixteen_bit_pngs_are_supported(self):
        cases = ((0, 8), (2, 8), (3, 4), (4, 8), (6, 16))
        for colour, depth in cases:
            with self.subTest(colour=colour, depth=depth):
                original = make_png(17, 9, color_type=colour, bit_depth=depth)
                optimised, fmt, _method = images.optimize_bytes(original, '.png')
                self.assertEqual(fmt, 'png')
                self.assertEqual(png_decoded_scanlines(optimised), png_decoded_scanlines(original))

    def test_compressed_icc_and_text_metadata_are_recompressed_losslessly(self):
        original, profile, ztext, itext = make_png_with_compressed_metadata()
        optimised, fmt, method = images.optimize_bytes(original, '.png')
        self.assertEqual(fmt, 'png')
        self.assertLess(len(optimised), len(original))
        self.assertIn('metadata', method)
        chunks, trailing = images._png_chunks(optimised)
        self.assertEqual(trailing, b'')
        payloads = {kind: payload for kind, payload, _raw in chunks}
        iccp = payloads[b'iCCP']
        profile_start = iccp.index(b'\x00') + 2
        self.assertEqual(zlib.decompress(iccp[profile_start:]), profile)
        ztxt = payloads[b'zTXt']
        ztext_start = ztxt.index(b'\x00') + 2
        self.assertEqual(zlib.decompress(ztxt[ztext_start:]), ztext)
        itxt = payloads[b'iTXt']
        language_end = itxt.index(b'\x00', itxt.index(b'\x00') + 3)
        translated_end = itxt.index(b'\x00', language_end + 1)
        self.assertEqual(zlib.decompress(itxt[translated_end + 1:]), itext)
        self.assertEqual(png_decoded_scanlines(optimised), png_decoded_scanlines(original))

    def test_invalid_crc_is_not_rewritten(self):
        original = bytearray(make_png())
        original[-5] ^= 0x01
        report = images.ImageReport()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'bad.png'
            target = Path(tmp) / 'out.png'
            source.write_bytes(original)
            images.optimize_static_file(source, target, report, 'bad.png')
            self.assertEqual(target.read_bytes(), bytes(original))
            self.assertEqual(report.skipped, 1)
            self.assertIn('invalid CRC', report.results[0].detail)

    def test_png_growth_never_replaces_the_original(self):
        original = make_png(2, 2)
        result, _fmt, _method = images.optimize_bytes(original, '.png')
        self.assertLessEqual(len(result), len(original))

    def test_format_mismatch_is_not_converted(self):
        original = make_png()
        with self.assertRaises(images.ImageOptimizationError):
            images.optimize_bytes(original, '.jpg')

    @unittest.skipIf(not hasattr(__import__('os'), 'chmod'), 'file permissions are unavailable')
    def test_atomic_output_is_readable_by_a_static_web_server(self):
        import os
        import stat
        original = make_png()
        report = images.ImageReport()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'source.png'
            target = Path(tmp) / 'dist' / 'image.png'
            source.write_bytes(original)
            images.optimize_static_file(source, target, report, 'image.png')
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)


def reference_predictor(left, up, corner, filter_type):
    """The predictors of the PNG specification, one byte at a time: independent of legible/images.py."""
    if filter_type == 4:
        estimate = left + up - corner
        return min((left, up, corner), key=lambda value: abs(estimate - value))  # min() keeps the first on a tie
    return (0, left, up, (left + up) // 2)[filter_type]


def reference_filter(row, previous, bpp, filter_type):
    previous = previous or bytes(len(row))
    return bytes((value - reference_predictor(row[i - bpp] if i >= bpp else 0, previous[i],
                                              previous[i - bpp] if i >= bpp else 0, filter_type)) & 0xFF
                 for i, value in enumerate(row))


def reference_best_filter(row, previous, bpp):
    encoded = [reference_filter(row, previous, bpp, kind) for kind in range(5)]
    return min(enumerate(encoded), key=lambda item: (sum(min(v, 256 - v) for v in item[1]), item[0]))


def sample_rows():
    """Rows of noise, of extreme values and of a gradient, with every pixel size and odd and even lengths."""
    source = random.Random(7)
    for bpp in (1, 2, 3, 4, 6, 8):
        for length in (1, bpp, bpp + 1, 5 * bpp, 61, 64):
            for pick in (lambda i: source.randrange(256), lambda i: source.choice((0, 1, 127, 128, 254, 255)),
                         lambda i: (i * 5 + source.randrange(3)) & 0xFF):
                yield bpp, bytes(map(pick, range(length))), bytes(map(pick, range(length)))


class TestPngFilters(unittest.TestCase):
    def test_every_filter_matches_the_specification_and_can_be_undone(self):
        for bpp, row, above in sample_rows():
            for previous in (b'', above):
                for kind in range(5):
                    with self.subTest(bpp=bpp, length=len(row), first=not previous, filter=kind):
                        encoded = images._filter_candidate(row, previous, bpp, kind)
                        self.assertEqual(encoded, reference_filter(row, previous, bpp, kind))
                        self.assertEqual(bytes(images._unfilter_row(encoded, previous, bpp, kind)), row)

    def test_paeth_matches_the_specification_for_every_pair_of_distances(self):
        values = (0, 1, 2, 63, 64, 126, 127, 128, 129, 192, 254, 255)
        triples = [(a, b, c) for a in values for b in values for c in values]
        row = b''.join(bytes((a, 9)) for a, _b, _c in triples)
        above = b''.join(bytes((c, b)) for _a, b, c in triples)
        self.assertEqual(images._filter_candidate(row, above, 1, 4), reference_filter(row, above, 1, 4))

    def test_the_chosen_filter_is_the_one_with_the_lowest_score(self):
        for bpp, row, previous in sample_rows():
            for source_type in range(5):
                source = reference_filter(row, previous, bpp, source_type)
                self.assertEqual(images._best_filter(row, previous, bpp, source_type, source),
                                 reference_best_filter(row, previous, bpp))

    def test_an_unknown_filter_is_rejected(self):
        with self.assertRaises(images.ImageOptimizationError):
            images._unfilter_row(b'abc', b'', 1, 5)


class TestPngWork(unittest.TestCase):
    """How much work a PNG takes, counted in calls and not in seconds."""

    def compressions(self, data):
        with mock.patch.object(images.zlib, 'compressobj', wraps=zlib.compressobj) as compressor:
            result, _method = images.optimize_png(data)
        return result, compressor.call_count

    def test_a_compact_png_is_compressed_once_per_strategy_and_stays_the_same(self):
        compact, first = self.compressions(make_png())
        again, second = self.compressions(compact)
        self.assertEqual(again, compact)
        self.assertEqual((first, second), (8, 4))

    def test_a_strategy_stops_when_it_is_no_shorter_than_the_best(self):
        data = random.Random(3).randbytes(20 * images.DEFLATE_STEP)
        fed = []
        create = zlib.compressobj

        class Compressor:
            def __init__(self, **options):
                self.real = create(**options)

            def compress(self, part):
                fed.append(len(part))
                return self.real.compress(part)

            def flush(self, mode):
                return self.real.flush(mode)

        best = b'x' * (2 * images.DEFLATE_STEP)
        with mock.patch.object(images.zlib, 'compressobj', Compressor):
            self.assertIs(images._smallest_deflate(data, best), best)
        self.assertLess(sum(fed), len(data))

    def test_compressing_in_steps_gives_the_same_stream(self):
        data = bytes(i * i >> 7 & 0xFF for i in range(3 * images.DEFLATE_STEP + 11))
        whole = zlib.compressobj(9, zlib.DEFLATED, 15, 9)
        expected = whole.compress(data) + whole.flush()
        self.assertEqual(images._deflate_if_shorter(data, zlib.Z_DEFAULT_STRATEGY, data), expected)


class TestPngCache(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / 'cache'

    def entries(self):
        return sorted(path for path in self.folder.iterdir() if path.name != '.gitignore')

    def optimise(self, data):
        """The answer of a new build that uses the same folder, and whether it processed the image."""
        with mock.patch.object(images, 'optimize_png', wraps=images.optimize_png) as work:
            answer = images.PngCache(self.folder).optimize(data)
        return answer, work.call_count

    def test_an_unchanged_png_is_processed_once(self):
        original = make_png()
        compact = images.optimize_png(original)
        self.assertEqual(self.optimise(original), (compact, 1))
        self.assertEqual(self.optimise(original), (compact, 0))
        self.assertEqual(self.optimise(make_png(65)), (images.optimize_png(make_png(65)), 1))

    def test_a_compact_png_is_remembered_without_a_copy(self):
        compact, _method = images.optimize_png(make_png())
        self.assertEqual(self.optimise(compact), ((compact, 'already-compact'), 1))
        self.assertEqual(self.optimise(compact), ((compact, 'already-compact'), 0))
        self.assertLess(self.entries()[0].stat().st_size, 100)

    def test_a_damaged_entry_is_ignored_and_replaced(self):
        original = make_png()
        expected, _calls = self.optimise(original)
        entry = self.entries()[0]
        good = entry.read_bytes()
        for damaged in (b'', good[:-1], good[:-1] + bytes((good[-1] ^ 1,)), b'x' + good, b'\n\n'):
            with self.subTest(size=len(damaged)):
                entry.write_bytes(damaged)
                self.assertEqual(self.optimise(original), (expected, 1))
                self.assertEqual(entry.read_bytes(), good)

    def test_another_engine_or_zlib_does_not_reuse_the_result(self):
        original = make_png()
        self.optimise(original)
        with mock.patch.object(images.zlib, 'ZLIB_RUNTIME_VERSION', 'other'):
            self.assertEqual(self.optimise(original)[1], 1)

    def test_a_folder_that_cannot_be_written_does_not_stop_the_build(self):
        self.folder.write_text('a file, not a folder', encoding='utf-8')
        cache = images.PngCache(self.folder)
        self.assertEqual(cache.optimize(make_png()), images.optimize_png(make_png()))
        cache.prune()

    def test_prune_deletes_only_unused_entries(self):
        self.optimise(make_png())
        note = self.folder / 'note.txt'
        note.write_text('mine', encoding='utf-8')
        cache = images.PngCache(self.folder)
        cache.optimize(make_png(65))
        cache.prune()
        self.assertEqual(self.optimise(make_png(65))[1], 0)
        self.assertEqual(self.optimise(make_png())[1], 1)
        self.assertTrue(note.exists())

    def test_two_builds_process_each_png_once_and_publish_the_same(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            fixtures.make_project(project)
            photo = project / 'src/static/images/photo.png'
            photo.parent.mkdir(parents=True, exist_ok=True)
            photo.write_bytes(make_png())
            published, calls = [], []
            for _build in range(2):
                with mock.patch.object(images, 'optimize_png', wraps=images.optimize_png) as work:
                    build._prepare_output(project, project / 'dist', True)
                published.append((project / 'dist/images/photo.png').read_bytes())
                calls.append(work.call_count)
            self.assertGreaterEqual(calls[0], 1)
            self.assertEqual(calls[1], 0)
            self.assertEqual(*published)
            self.assertEqual(photo.read_bytes(), make_png())
            self.assertFalse(list((project / 'dist').rglob('*legible-cache*')))
            self.assertEqual((project / '.legible-cache/.gitignore').read_text(encoding='utf-8'), '*\n')


class TestSvgOptimisation(unittest.TestCase):
    def test_svg_formatting_is_compacted_without_changing_content(self):
        original = make_pretty_svg()
        optimised, fmt, method = images.optimize_bytes(original, '.svg')
        self.assertEqual(fmt, 'svg')
        self.assertEqual(method, 'svg-xml-whitespace-compaction')
        self.assertLess(len(optimised), len(original))
        self.assertIn(b'<!-- Copyright: preserve this notice. -->', optimised)
        self.assertIn(b'd="M0 0 L20 20"', optimised)
        self.assertIn(b'<text x="1" y="10">Hello <tspan>Legible</tspan> !</text>', optimised)
        self.assertIn(b'<title> Brand   title </title>', optimised)
        import xml.etree.ElementTree as ET
        before = ET.fromstring(original)
        after = ET.fromstring(optimised)
        self.assertEqual(before.find('{http://www.w3.org/2000/svg}text').text,
                         after.find('{http://www.w3.org/2000/svg}text').text)

    def test_svg_comments_and_attribute_values_are_preserved(self):
        original = make_pretty_svg()
        optimised, _fmt, _method = images.optimize_bytes(original, '.svg')
        self.assertIn(b'viewBox="0 0 20 20"', optimised)
        self.assertIn(b'fill="#123456"', optimised)
        self.assertIn(b'Copyright: preserve this notice', optimised)

    def test_xml_space_preserve_keeps_whitespace_inherited_from_ancestors(self):
        original = (b'<svg xmlns="http://www.w3.org/2000/svg"><g xml:space="preserve">\n'
                    b'  <path d="M0 0"/>\n</g></svg>')
        optimised, _fmt, _method = images.optimize_bytes(original, '.svg')
        self.assertIn(b'<g xml:space="preserve">\n  <path', optimised)

    def test_svg_with_doctype_or_entities_is_not_rewritten(self):
        unsafe = (b'<!DOCTYPE svg [<!ENTITY x "danger">]>'
                  b'<svg xmlns="http://www.w3.org/2000/svg"><text>&x;</text></svg>')
        with self.assertRaises(images.ImageOptimizationError):
            images.optimize_bytes(unsafe, '.svg')

    def test_malformed_svg_is_copied_unchanged_and_reported(self):
        original = b'<svg><path d="broken"></svg'
        report = images.ImageReport()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'broken.svg'
            target = Path(tmp) / 'out.svg'
            source.write_bytes(original)
            images.optimize_static_file(source, target, report, 'broken.svg')
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(report.skipped, 1)



class TestJpegOptimisation(unittest.TestCase):
    def test_duplicate_quantisation_and_huffman_tables_are_removed_losslessly(self):
        original = make_jpeg_with_duplicate_tables()
        optimised, fmt, method = images.optimize_bytes(original, '.jpg')
        self.assertEqual(fmt, 'jpeg')
        self.assertLess(len(optimised), len(original))
        self.assertIn('table-deduplication', method)
        self.assertEqual(optimised[-2:], b'\xff\xd9')
        self.assertNotIn(b'padding', optimised)

    def test_jpg_and_jpeg_extensions_are_both_accepted(self):
        original = fixtures.jpeg_header(1200, 630)
        for suffix in ('.jpg', '.jpeg'):
            with self.subTest(suffix=suffix):
                result, fmt, _method = images.optimize_bytes(original, suffix)
                self.assertEqual(fmt, 'jpeg')
                self.assertEqual(result, original)

    def test_malformed_jpeg_is_skipped_not_destroyed(self):
        original = b'\xff\xd8\xff\xc0\x00\x02broken'
        report = images.ImageReport()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'bad.jpg'
            target = Path(tmp) / 'out.jpg'
            source.write_bytes(original)
            images.optimize_static_file(source, target, report, 'bad.jpg')
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(report.skipped, 1)


class TestWebpOptimisation(unittest.TestCase):
    def test_riff_trailing_bytes_are_removed_without_touching_chunks(self):
        original = make_webp_with_trailing_data()
        optimised, fmt, method = images.optimize_bytes(original, '.webp')
        self.assertEqual(fmt, 'webp')
        self.assertLess(len(optimised), len(original))
        self.assertEqual(method, 'webp-riff-tail-cleanup')
        self.assertEqual(struct.unpack_from('<I', optimised, 4)[0], len(optimised) - 8)
        self.assertEqual(optimised[12:], original[12:-len(b'trailing-padding')])

    def test_well_formed_webp_is_preserved_if_no_safe_reduction_exists(self):
        original = make_webp_with_trailing_data()
        original = original[:-len(b'trailing-padding')]
        result, fmt, _method = images.optimize_bytes(original, '.webp')
        self.assertEqual(fmt, 'webp')
        self.assertEqual(result, original)


class TestStaticTreeAndBuildIntegration(unittest.TestCase):
    def test_standalone_cli_requires_an_explicit_output_directory(self):
        """Never let a no-argument run replace dist/ with a static-only mirror."""
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / 'dist').mkdir()
            sentinel = project / 'dist' / 'index.html'
            sentinel.write_text('built site', encoding='utf-8')
            result = subprocess.run(
                [sys.executable, str(ROOT / 'legible' / 'images.py'), '--source', str(fixtures.STARTER_SRC / 'static')],
                cwd=project, capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('--out', result.stderr)
            self.assertEqual(sentinel.read_text(encoding='utf-8'), 'built site')

    def test_tree_is_recursive_keeps_names_and_does_not_modify_sources(self):
        original_png = make_png()
        original_jpeg = fixtures.jpeg_header(32, 16)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'src'
            target = Path(tmp) / 'out'
            (source / 'nested').mkdir(parents=True)
            (source / 'nested' / 'image.png').write_bytes(original_png)
            (source / 'nested' / 'photo.jpeg').write_bytes(original_jpeg)
            (source / 'favicon.ico').write_bytes(b'ico')
            (source / 'nested' / 'logo.svg').write_bytes(make_pretty_svg())
            report = images.optimize_tree(source, target)
            self.assertEqual(report.files, 3)
            self.assertEqual((source / 'nested' / 'image.png').read_bytes(), original_png)
            self.assertEqual((source / 'nested' / 'photo.jpeg').read_bytes(), original_jpeg)
            self.assertTrue((target / 'favicon.ico').exists())
            self.assertLess(len((target / 'nested' / 'logo.svg').read_bytes()), len(make_pretty_svg()))
            self.assertEqual((source / 'nested' / 'logo.svg').read_bytes(), make_pretty_svg())
            self.assertLessEqual(len((target / 'nested' / 'image.png').read_bytes()), len(original_png))
            self.assertEqual((target / 'nested' / 'photo.jpeg').read_bytes(), original_jpeg)

    def test_tree_replaces_old_output_without_leaving_stale_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'src'
            target = Path(tmp) / 'out'
            source.mkdir()
            target.mkdir()
            (source / 'current.txt').write_text('current', encoding='utf-8')
            (target / 'stale.txt').write_text('stale', encoding='utf-8')
            images.optimize_tree(source, target)
            self.assertTrue((target / 'current.txt').is_file())
            self.assertFalse((target / 'stale.txt').exists())

    def test_tree_failure_keeps_previous_output_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'src'
            target = Path(tmp) / 'out'
            source.mkdir()
            target.mkdir()
            (source / 'a-current.txt').write_text('current', encoding='utf-8')
            (target / 'previous.txt').write_text('previous', encoding='utf-8')
            link = source / 'z-link'
            try:
                link.symlink_to(source / 'a-current.txt')
            except OSError:
                self.skipTest('symbolic links are unavailable')
            with self.assertRaises(images.ImageOptimizationError):
                images.optimize_tree(source, target)
            self.assertEqual((target / 'previous.txt').read_text(encoding='utf-8'), 'previous')
            self.assertFalse((target / 'a-current.txt').exists())

    def test_build_rejects_symbolic_links_inside_static_assets(self):
        from fixtures import make_project
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'project'
            make_project(project)
            external = Path(tmp) / 'outside.png'
            external.write_bytes(make_png())
            link = project / 'src' / 'static' / 'images' / 'linked.png'
            try:
                link.symlink_to(external)
            except OSError:
                self.skipTest('symbolic links are unavailable')
            with self.assertRaisesRegex(build.BuildError, r'src/static contains a symbolic link'):
                build._prepare_output(project, project / 'dist', True)
            self.assertFalse((project / 'dist' / 'images' / 'linked.png').exists())

    def test_build_optimises_only_dist_and_reports_the_result(self):
        from fixtures import make_project
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            make_project(project)
            image = project / 'src/static/images/nested/photo.png'
            image.parent.mkdir(parents=True)
            original = make_png()
            image.write_bytes(original)
            logo = project / 'src/static/images/logo.svg'
            logo.write_bytes(make_pretty_svg())
            out = project / 'dist'
            with tempfile.TemporaryDirectory() as capture:
                # Build's report is captured by the normal engine path.
                import contextlib
                import io
                stream = io.StringIO()
                with contextlib.redirect_stdout(stream):
                    ok = build.build(project, out_dir=out, no_validate=True)
                self.assertTrue(ok, stream.getvalue())
                self.assertLess(len((out / 'images/nested/photo.png').read_bytes()), len(original))
                self.assertEqual(image.read_bytes(), original)
                self.assertLess(len((out / 'images/logo.svg').read_bytes()), len(make_pretty_svg()))
                self.assertEqual(logo.read_bytes(), make_pretty_svg())
                self.assertRegex(stream.getvalue(), r'Image files +\d of 2 made smaller without losing quality')


class TestNoThirdPartyImageDependencies(unittest.TestCase):
    def test_optimizer_imports_only_python_standard_library_modules(self):
        tree = ast.parse((ROOT / 'legible' / 'images.py').read_text(encoding='utf-8'))
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split('.')[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split('.')[0])
        self.assertFalse(imports & {'PIL', 'Pillow', 'cv2', 'numpy', 'imageio', 'pyvips'})
        self.assertIn('zlib', imports)


if __name__ == '__main__':
    unittest.main()
