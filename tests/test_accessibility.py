"""Focused tests for Legible's single source of truth for colour accessibility."""
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / 'legible'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import accessibility  # noqa: E402
import fixtures  # noqa: E402


class TestColourMath(unittest.TestCase):
    def test_black_and_white_have_wcag_ratio_21(self):
        self.assertAlmostEqual(accessibility.contrast_ratio('#000000', '#FFFFFF'), 21.0, places=8)

    def test_alpha_hex_is_composited_over_the_real_surface(self):
        ratio = accessibility.contrast_ratio('#00000080', '#FFFFFF', '#FFFFFF')
        self.assertGreater(ratio, 3.9)
        self.assertLess(ratio, 4.1)

    def test_translucent_background_requires_a_backdrop(self):
        with self.assertRaisesRegex(ValueError, 'backdrop is required'):
            accessibility.contrast_ratio('#000000', '#FFFFFF0F')

    def test_rgb_and_rgba_syntax_are_supported(self):
        self.assertAlmostEqual(accessibility.contrast_ratio('rgb(0 0 0)', 'rgba(255,255,255,1)'), 21.0)

    def test_threshold_uses_unrounded_value(self):
        self.assertFalse(accessibility.meets_contrast(2.999, 3.0))
        self.assertTrue(accessibility.meets_contrast(3.0, 3.0))
        self.assertFalse(accessibility.meets_contrast(4.499, 4.5))
        self.assertTrue(accessibility.meets_contrast(4.5, 4.5))


class TestStylesheetFindings(unittest.TestCase):
    """What the pairs of tokens cannot see: colours outside `:root` and removed focus outlines."""

    def messages(self, css):
        return [message for _file, message, _action in accessibility.stylesheet_findings(css)]

    def assert_clean(self, *sheets):
        for css in sheets:
            with self.subTest(css=css):
                self.assertEqual(self.messages(css), [])

    def test_the_base_and_the_catalogue_have_none(self):
        sheets = [fixtures.STARTER_SRC / 'css' / 'site.css', *(REPO / 'legible' / 'resources').rglob('*.css')]
        self.assertGreater(len(sheets), 30)
        for path in sheets:
            with self.subTest(path=path.name):
                self.assertEqual(self.messages(path.read_text(encoding='utf-8')), [])

    def test_every_way_to_write_a_colour_is_found(self):
        for colour in ('#111827', '#fff', '#FFFFFF80', 'rgb(0 0 0 / .5)', 'rgba(0,0,0,.5)', 'hsl(0 0% 0%)', 'white',
                       'oklch(50% 0 0)', 'color-mix(in srgb, var(--text) 50%, transparent)', 'RebeccaPurple'):
            for rule in ('main p { color: %s }', 'a{border:1px solid %s;margin:0}', '.x { --own: %s }',
                         '@media (min-width: 768px) { .x { background: linear-gradient(%s, var(--bg)) } }'):
                with self.subTest(colour=colour, rule=rule):
                    found = self.messages(rule % colour)
                    self.assertEqual(len(found), 1)
                    self.assertIn(colour, found[0])

    def test_one_task_per_colour_with_every_place(self):
        found = self.messages(':root { --bg: #000 }\nmain p { color: #ABC }\n@media (min-width: 1px) {\n  .card,\n  .box'
                              ' {\n    margin: 0;\n    fill: #abc }\n}\n.nested { &:hover { color: red } }')
        self.assertEqual(len(found), 2)
        self.assertIn('#ABC in main p { color } (line 2), .card, .box { fill } (line 7);', found[0])
        self.assertIn('red in .nested &:hover { color } (line 9);', found[1])

    def test_what_is_not_a_colour_outside_root_is_left_alone(self):
        self.assert_clean(
            ':root { --bg: #000; color: white }', '#fade, #abc { color: var(--text) }', '/* p { color: #fff } */',
            '.x { color: currentColor; background: transparent; border-color: CanvasText }',
            '.x { background: url(data:image/svg+xml;fill=#fff) } .y { background: url("red.png#abc") }',
            '.x::before { content: "} p { color: #fff"; white-space: nowrap }', '.x { font-family: Tan, Snow }',
            '.x { background: var(--red) no-repeat }', '.x { mask: linear-gradient(#000, transparent) }',
            '@media print { body { color: #000; outline: 0 } }',
            '@property --x { syntax: "<color>"; inherits: true; initial-value: #fff }', '')

    def test_a_removed_outline_is_found_with_its_selector(self):
        for declaration in ('outline: none', 'outline:0', 'outline: 0 !important', 'outline: 0px solid var(--accent)',
                            'outline: none!important', 'outline-style: none', 'outline-width: 0', 'OUTLINE: NONE'):
            for css in (':focus-visible { %s }', '@media (min-width: 1px) { a:focus { margin: 0; %s } }',
                        'a:focus:not(:focus-visible), button { %s }'):
                with self.subTest(declaration=declaration, css=css):
                    found = self.messages(css % declaration)
                    self.assertEqual(len(found), 1)
                    self.assertTrue(found[0].startswith(accessibility.FOCUS_REMOVED))
                    self.assertIn('(line 1)', found[0])

    def test_a_visible_outline_or_a_rule_for_the_mouse_is_left_alone(self):
        self.assert_clean('a:focus { outline: 2px solid var(--accent); outline-offset: 0 }',
                          'a:focus { outline: 0.5rem solid var(--accent) }',
                          ':focus:not(:focus-visible) { outline: none }',
                          'a:focus:not(:focus-visible), b:focus:not(:focus-visible) { outline: 0 }')

    def test_unfinished_css_does_not_crash(self):
        for css in ('a { color: #fff', '} a { color: #fff }', 'a { color: #fff } /* open', 'color: #fff;', '{ color: #fff }'):
            with self.subTest(css=css):
                self.messages(css)


class TestStylesheetAudit(unittest.TestCase):
    def setUp(self):
        self.css = (fixtures.STARTER_SRC / 'css' / 'site.css').read_text(encoding='utf-8')

    def test_base_stylesheet_passes_all_known_relationships(self):
        report = accessibility.audit_stylesheet(self.css, source='src/css/site.css')
        self.assertTrue(report.passed, accessibility.format_failures(report, 'src/css/site.css'))
        self.assertGreaterEqual(report.checked_pairs, 30)

    def test_whatsapp_pair_is_blocking_when_regressed_to_the_old_green(self):
        broken = self.css.replace('--whatsapp: #087A3B;', '--whatsapp: #25D366;')
        broken = broken.replace('--whatsapp-hover: #066B34;', '--whatsapp-hover: #1EBE5A;')
        report = accessibility.audit_stylesheet(broken)
        details = '\n'.join(item.render() if hasattr(item, 'render') else str(item) for item in report.errors)
        self.assertIn('WhatsApp floating button icon', details)
        self.assertIn('1.4.11', details)
        self.assertIn('1.98', details)

    def test_missing_semantic_token_is_not_treated_as_a_pass(self):
        broken = self.css.replace('--whatsapp-icon: #FFFFFF;', '--whatsapp-glyph: #FFFFFF;')
        report = accessibility.audit_stylesheet(broken)
        self.assertTrue(any('--whatsapp-icon' in str(item) for item in report.errors))

    def test_a_translucent_header_is_one_error_that_asks_for_an_opaque_colour(self):
        value = 'rgba(6, 10, 17, .9)'
        broken = re.sub(r'(--bg-header:)[^;]+;', rf'\1 {value};', self.css, count=1)
        report = accessibility.audit_stylesheet(broken)
        self.assertFalse(report.passed)
        self.assertEqual(len(report.errors), 1, report.errors)
        self.assertIn('--bg-header must be an opaque colour', report.errors[0])
        self.assertIn(value, report.errors[0])

    def test_translucent_overlay_relationships_are_counted(self):
        report = accessibility.audit_stylesheet(self.css)
        self.assertTrue(report.passed, accessibility.format_failures(report))
        self.assertTrue(any(rule.foreground == 'edge' and rule.background == 'overlay-1'
                            and rule.backdrop == 'bg' for rule in accessibility.CONTRAST_RULES))
        self.assertTrue(any(rule.foreground == 'accent' and rule.background == 'overlay-2'
                            and rule.backdrop == 'bg-header' for rule in accessibility.CONTRAST_RULES))

    def test_supported_body_gradient_is_audited_without_a_manual_review_note(self):
        report = accessibility.audit_stylesheet(self.css)
        self.assertTrue(report.passed, accessibility.format_failures(report))
        self.assertFalse(any('gradient' in note for note in report.review_notes))
        self.assertGreaterEqual(report.checked_pairs, 39)

    def test_body_gradient_stop_regression_is_blocking(self):
        broken = self.css.replace('--glow-1: #0D3742;', '--glow-1: #0F3D49;')
        report = accessibility.audit_stylesheet(broken)
        details = '\n'.join(item.render() if hasattr(item, 'render') else str(item) for item in report.errors)
        self.assertIn('Body radial-gradient background text', details)
        self.assertIn('--info-soft', details)
        self.assertIn('1.4.3', details)

    def test_unsupported_gradient_remains_a_manual_review_case(self):
        unsupported = self.css.replace(
            'radial-gradient(560px 360px at 6% 0, var(--glow-1), transparent)',
            'conic-gradient(var(--glow-1), transparent)',
        )
        report = accessibility.audit_stylesheet(unsupported)
        self.assertTrue(any('gradient outside the statically supported' in note
                            for note in report.review_notes))

    def test_extra_gradient_stops_are_not_mistaken_for_the_supported_contract(self):
        unsupported = self.css.replace(
            'var(--glow-1), transparent) 0 0 / 100% 520px no-repeat',
            'var(--glow-1), #FFFFFF, transparent) 0 0 / 100% 520px no-repeat',
        )
        report = accessibility.audit_stylesheet(unsupported)
        self.assertTrue(any('gradient outside the statically supported' in note
                            for note in report.review_notes))

    def test_gradient_declared_in_background_image_is_not_hidden_by_supported_shorthand(self):
        unsupported = self.css.replace(
            'body {\n  margin: 0;',
            'body {\n  background-image: linear-gradient(red, blue);\n  margin: 0;',
        )
        report = accessibility.audit_stylesheet(unsupported)
        self.assertTrue(any('background-image contains a gradient' in note
                            for note in report.review_notes))

    def test_duplicate_root_tokens_are_rejected(self):
        broken = self.css.replace('--bg: #0E131A;', '--bg: #0E131A;\n  --bg: #FFFFFF;')
        report = accessibility.audit_stylesheet(broken)
        self.assertTrue(any('declared more than once' in str(item) for item in report.errors))


if __name__ == '__main__':
    unittest.main()
