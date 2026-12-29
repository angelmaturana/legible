#!/usr/bin/env python3
"""Regression guards for the AI-operated project intake catalogue and its non-engine scope."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tests'))
import fixtures  # noqa: E402


class TestProjectIntakeGuide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guide = (ROOT / 'docs' / 'PROJECT_INTAKE.md').read_text(encoding='utf-8')
        cls.agents = (ROOT / 'AGENTS.md').read_text(encoding='utf-8')

    def test_exactly_23_numbered_project_types_are_documented(self):
        ids = [int(value) for value in re.findall(r'^\|\s*(\d+)\s*\|\s*\*\*', self.guide, flags=re.M)]
        self.assertEqual(ids, list(range(1, 24)))

    def test_type_activity_goal_and_functional_scope_are_separate(self):
        for phrase in ('Project type:', 'Activity or sector:', 'Audience and scope:', 'Goal and conversion:',
                       'Functional requirements and actual support'):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.guide)

    def test_unsupported_features_must_be_disclosed_with_alternatives(self):
        for phrase in ('Not supported natively', 'External service/link only',
                       'warn the owner', 'never represent mock-ups as functioning software'):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase.lower(), self.guide.lower())

    def test_two_rounds_and_eight_initial_question_ceiling_are_explicit(self):
        self.assertIn('Two-round interview (maximum eight initial questions)', self.guide)
        self.assertIn('additional questions only when a missing fact is essential', self.guide)

    def test_intake_does_not_create_parallel_configuration(self):
        self.assertIn('Do **not** add a parallel `profile.json`', self.guide)
        self.assertIn('does not add a new `legible start` executable', self.guide)
        self.assertIn('project type (the guide defines 23)', self.agents)

    @unittest.skipUnless(fixtures.src_is_the_shipped_base(), 'an adapted site has its own README')
    def test_the_readme_gives_the_number_of_project_types(self):
        self.assertIn('23 project types', (ROOT / 'README.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
