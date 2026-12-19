#!/usr/bin/env python3
"""The primary action is chosen with the owner from each blueprint's options, the plan says whether its route
exists, omitted sections are listed with their reason, and each blueprint names its main-entity template."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / 'legible'))
sys.path.insert(0, str(HERE))
import design  # noqa: E402
import fixtures  # noqa: E402


class ActionOptions(unittest.TestCase):

    def test_every_option_of_every_blueprint_gives_a_plan(self):
        for slug in design.blueprint_names():
            blueprint = design.read_blueprint(slug)
            for option in blueprint['action_options']:
                with self.subTest(blueprint=slug, action=option['kind']):
                    plan = design.build_design_plan(slug, action=option['kind'])
                    self.assertEqual(plan['primary_action']['kind'], option['kind'])
                    self.assertEqual(plan['primary_action']['label'], option['label'])
                    self.assertEqual(plan['primary_action']['selection'], 'owner-confirmed')
                    self.assertIn(option['kind'], design.format_design_plan(plan))

    def test_without_an_action_the_default_is_labelled_as_such(self):
        plan = design.build_design_plan('hospitality')
        self.assertEqual(plan['primary_action']['selection'], 'blueprint-default')
        self.assertEqual(plan['primary_action']['kind'], 'booking')

    def test_a_venue_without_bookings_visits(self):
        plan = design.build_design_plan('hospitality', action='visit', config={'street_address': ''})
        self.assertEqual(plan['primary_action']['route_configured'], [])
        self.assertIn('No route yet', design.format_design_plan(plan))
        plan = design.build_design_plan('hospitality', action='visit', config={'street_address': 'Calle Real 1'})
        self.assertEqual(plan['primary_action']['route_configured'], ['street_address'])
        self.assertIn('Route configured: street_address', design.format_design_plan(plan))

    def test_an_action_the_blueprint_does_not_offer_is_refused(self):
        with self.assertRaises(design.Problem):
            design.build_design_plan('saas', action='visit')

    def test_options_cover_every_blueprint_and_the_default_is_one_of_them(self):
        for slug in design.blueprint_names():
            with self.subTest(blueprint=slug):
                blueprint = design.read_blueprint(slug)
                kinds = [option['kind'] for option in blueprint['action_options']]
                self.assertGreaterEqual(len(kinds), 2, 'a blueprint offers more than one real action')
                self.assertIn(blueprint['primary_action']['kind'], kinds)


class Omissions(unittest.TestCase):

    def test_omitted_sections_are_listed_with_their_reason(self):
        plan = design.build_design_plan('hospitality', omit=design.parse_omissions(['gallery=no photos yet']))
        text = design.format_design_plan(plan)
        self.assertIn('Omitted sections:', text)
        self.assertIn('- gallery (gallery): no photos yet', text)
        self.assertNotIn('COMPOSITION — gallery', text)

    def test_bad_omissions_are_refused(self):
        for items in (['gallery'], ['gallery='], ['nowhere=reason'], ['hero=reason']):
            with self.subTest(items=items), self.assertRaises(design.Problem):
                design.build_design_plan('hospitality', omit=design.parse_omissions(items))


class EntityTemplates(unittest.TestCase):

    def test_every_blueprint_names_a_template_and_types(self):
        for slug in design.blueprint_names():
            with self.subTest(blueprint=slug):
                entity = design.build_design_plan(slug)['entity']
                self.assertIn(entity['template'], design.entity_template_names())
                self.assertTrue(entity['types'])

    def test_the_plan_leaves_the_type_to_the_activity(self):
        """The first type of the list is not a default: without --type the command asks for the right one."""
        plan = design.build_design_plan('hospitality')
        self.assertNotIn('--type Restaurant', plan['entity']['command'])
        self.assertIn('<the type that matches the activity>', plan['entity']['command'])
        plan = design.build_design_plan('hospitality', schema_type='BarOrPub')
        self.assertTrue(plan['entity']['command'].endswith('--type BarOrPub'))
        with self.assertRaises(design.Problem):
            design.build_design_plan('hospitality', schema_type='bar; rm')

    def test_the_plan_prints_the_id_that_omit_takes(self):
        text = design.format_design_plan(design.build_design_plan('hospitality'))
        self.assertIn('07. guest-feedback (testimonials) [conditional]', text)
        design.build_design_plan('hospitality', omit={'guest-feedback': 'no reviews yet'})

    def test_the_local_business_template_offers_food_and_payment_keys(self):
        nodes = json.loads((design.ENTITY_TEMPLATES / 'local-business.json').read_text(encoding='utf-8'))
        for key in ('servesCuisine', 'paymentAccepted', 'priceRange'):
            self.assertEqual(nodes[0][key], '')

    def test_the_software_template_offers_an_empty_offers_key(self):
        nodes = json.loads((design.ENTITY_TEMPLATES / 'software.json').read_text(encoding='utf-8'))
        self.assertEqual(nodes[0]['offers'], '')

    def test_templates_state_no_fact_only_markers(self):
        for name in design.entity_template_names():
            with self.subTest(template=name):
                nodes = json.loads((design.ENTITY_TEMPLATES / f'{name}.json').read_text(encoding='utf-8'))
                self.assertEqual(nodes[0]['@id'], '{{site_url}}/#business')
                for key, value in nodes[0].items():
                    if key not in ('@type', '@id'):
                        self.assertTrue(value == '' or '{{' in value, f'{key}: {value!r} is a fixed fact')

    def test_the_command_writes_the_template_with_the_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixtures.copy_starter(Path(tmp) / 'site')
            design.write_entity(root, 'local-business', 'Dentist')
            nodes = json.loads((root / 'src/data/entity.json').read_text(encoding='utf-8'))
        self.assertEqual(nodes[0]['@type'], 'Dentist')
        self.assertEqual(nodes[0]['address'], '{{postal_address}}')
        for bad in (('nowhere', None), ('organization', 'not a type')):
            with self.subTest(bad=bad), self.assertRaises(design.Problem):
                design.write_entity(Path(tmp), *bad)


if __name__ == '__main__':
    unittest.main()
