"""Structured build diagnostics used by readiness and other pipeline orchestrators."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'legible'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import fixtures  # noqa: E402


class TestBuildDiagnostics(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        fixtures.make_clean_project(self.root)

    def test_build_keeps_boolean_api_and_populates_structured_diagnostics(self):
        diagnostics = build.BuildDiagnostics()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = build.build(
                self.root,
                out_dir=self.root / 'dist',
                minify=True,
                no_validate=True,
                diagnostics=diagnostics,
            )

        self.assertIs(result, True)
        self.assertIs(diagnostics.success, True)
        self.assertEqual(diagnostics.errors, [])
        self.assertEqual(diagnostics.warnings, [])
        self.assertGreater(diagnostics.generated, 0)
        self.assertGreater(diagnostics.total_bytes, 0)
        self.assertEqual(diagnostics.output_dir, str(self.root / 'dist'))
        self.assertIs(diagnostics.minify, True)
        self.assertIsNotNone(diagnostics.image_report)
        self.assertIn('BUILD REPORT', output.getvalue())

    def test_diagnostics_are_reset_when_reused(self):
        diagnostics = build.BuildDiagnostics(
            success=False,
            errors=[('old', 'old error')],
            warnings=[('old', 'old warning')],
            generated=99,
            total_bytes=99,
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertTrue(build.build(
                self.root, out_dir=self.root / 'dist', no_validate=True, diagnostics=diagnostics
            ))
        self.assertIs(diagnostics.success, True)
        self.assertEqual(diagnostics.errors, [])
        self.assertEqual(diagnostics.warnings, [])
        self.assertNotEqual(diagnostics.generated, 99)
        self.assertNotEqual(diagnostics.total_bytes, 99)

    def test_invalid_diagnostics_type_is_rejected(self):
        with self.assertRaises(TypeError):
            build.build(self.root, no_validate=True, diagnostics={})


if __name__ == '__main__':
    unittest.main()
