"""The looks: the complete home-page designs of the catalogue, their editions and the command that applies them."""
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'legible'))
import accessibility  # noqa: E402
import build  # noqa: E402
import check_site  # noqa: E402
import design  # noqa: E402
import layouts  # noqa: E402
import looks  # noqa: E402
import proposal  # noqa: E402

BASE_CSS = (REPO / 'tests' / 'starter-src' / 'css' / 'site.css').read_text(encoding='utf-8')
VOID = {'img', 'br', 'input', 'meta', 'link', 'hr', 'path', 'circle', 'rect', 'ellipse'}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.open, self.errors, self.ids, self.refs, self.headings, self.images = [], [], [], [], [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.ids += [attrs['id']] if 'id' in attrs else []
        self.refs += [attrs[key].lstrip('#') for key in ('aria-labelledby', 'href') if key in attrs]
        if re.fullmatch('h[1-6]', tag):
            self.headings.append(int(tag[1]))
        if tag == 'img':
            self.images.append(attrs)
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag not in VOID:
            self.errors.append(f'<{tag}/>')

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.open or self.open.pop() != tag:
            self.errors.append(f'</{tag}>')


def every_version():
    for look in looks.look_names():
        for language in ('en', 'es'):
            for material in ((), ('photo',)):
                for art in looks.read_look(look)['art'] or [None]:
                    for form in looks.read_look(look)['forms']:
                        yield look, language, material, art, form


class TestCatalogue(unittest.TestCase):
    def test_every_blueprint_has_a_look_with_three_editions(self):
        self.assertEqual(looks.look_names(), design.blueprint_names())
        for look in looks.look_names():
            self.assertEqual(len(looks.read_look(look)['editions']), 3, look)
        self.assertEqual(looks.validate_looks(), looks.look_names())

    def test_every_version_is_a_well_formed_complete_page(self):
        for look, language, material, art, form in every_version():
            with self.subTest(look=look, language=language, material=material, art=art, form=form):
                main = looks.render(look, language, material, art, form=form)
                page = _Page()
                page.feed(main)
                self.assertEqual((page.errors, page.open), ([], []))
                self.assertEqual(len(page.ids), len(set(page.ids)), 'ids are unique')
                self.assertEqual(set(page.refs) - set(page.ids), set(), 'labels and links point inside the page')
                self.assertEqual(page.headings.count(1), 1)
                self.assertTrue(all(b - a <= 1 for a, b in zip(page.headings, page.headings[1:])), page.headings)
                self.assertIn('hero', page.ids)
                self.assertIn('conversion', page.ids)
                self.assertEqual(bool(page.images), bool(material), 'without photographs there is no stand-in image')
                for image in page.images:
                    self.assertTrue(image.get('alt') and image.get('width') and image.get('height'))
                self.assertNotRegex(main, r'\[\[|\]\]|<!-- /?(photo|no-photo|art)')
                self.assertNotRegex(main, r'\sstyle=|<script|https?://')
                self.assertEqual(main.count('<!-- SAMPLE COPY'), main.count('<section'))

    def test_sample_figures_are_marked(self):
        """A price, a phone, an hour or a figure that is only a sample must be inside a data-sample element."""
        figures = re.compile(r'\b0[0:.,–]*0\b|900 000 000')
        for look, language, material, art, form in every_version():
            for line in looks.render(look, language, material, art, form=form).splitlines():
                text = re.sub(r'<svg.*?</svg>', '', line)
                if figures.search(re.sub(r'<[^>]+>', ' ', text)) and 'data-sample' not in text:
                    self.assertIn(look, ('hospitality', 'product-showcase', 'events', 'real-estate'), line)

    def test_every_sample_sentence_is_marked(self):
        """A paragraph, an answer or a title that the owner has to write carries data-sample, or is inside an element
        that does. Section headings, questions and the labels of a form are copy that can stay as it is."""
        labels = {'{{site_name}}', 'Estimate', 'Work to do', 'Materials', 'Labour', 'Tax', 'Total', 'Approved by', '€',
                  'Engagement letter', 'The client', 'Call and tell us', 'We answer the phone',
                  'Before', 'With the product', 'What it does not do'}

        class Unmarked(HTMLParser):
            def __init__(self):
                super().__init__()
                self.open, self.found = [], set()

            def handle_starttag(self, tag, attrs):
                if tag not in VOID:
                    self.open.append((tag, 'data-sample' in dict(attrs)))

            def handle_endtag(self, tag):
                if tag not in VOID:
                    self.open.pop()

            def handle_data(self, data):
                tags = {tag for tag, _ in self.open}
                if data.strip() and not any(marked for _, marked in self.open) and not tags & {'a', 'svg'} \
                        and tags & {'p', 'dd', 'h1', 'h3'}:
                    self.found.add(data.strip())

        for look, language, material, art, form in every_version():
            if language == 'en':
                page = Unmarked()
                page.feed(looks.render(look, language, material, art, form=form))
                self.assertEqual(page.found - labels, set(), look)

    def test_links_follow_the_ground_they_sit_on(self):
        """A rule that changes the ground of a text says the colour of its links and focus outline (`--link`)."""
        for path in sorted((design.CATALOGUE / 'looks').rglob('*.css')):
            if path.name not in ('look.css', 'frame.css') and not path.name.startswith('form-'):
                continue
            for selectors, declared in accessibility._css_rules(path.read_text(encoding='utf-8')):
                selector = ', '.join(selectors)
                if re.search(r'button|nav-link|\.ho-go|\.dark-band|^main:not\(\.look\)', selector):
                    continue    # a control, or a ground whose links have a rule in frame.css
                with self.subTest(file=f'{path.parent.name}/{path.name}', selector=selector):
                    if 'color' in declared and 'background' in declared:
                        ground = re.search(r'--(deep|pop)\)', declared['background'])
                        self.assertEqual(declared.get('--link'), f'var(--on-{ground.group(1)})' if ground
                                         else declared.get('--link') or 'missing')
                    self.assertNotRegex(selector, r'\.(?!look\b|ls-)[\w-]+ (p|dd) a$', 'the ground sets --link instead')

    def test_the_four_subjects_have_a_colour_of_their_own(self):
        rules = looks.read_look('education')['rules']
        for edition in looks.read_look('education')['editions']:
            values = dict(looks.read_edition('education', edition)[0])
            tints = [values[f'--tint-{letter}'] for letter in 'abcd']
            self.assertEqual(len({*tints, values['--bg'], values['--surface-2']}), 6, edition)
        for letter in 'abcd':
            self.assertIn(f'.look .ed-{letter} {{ color: var(--text); background: var(--tint-{letter});', rules)

    def test_a_phone_and_an_email_go_on_lines_of_their_own(self):
        for look in looks.look_names():
            data = looks.read_look(look)
            for classes in re.findall(r'<\w+ class="([^"]+)" data-sample data-fill="contact"', data['template']):
                self.assertIn(f'.{classes.split()[-1]} a {{ display: block; }}', data['rules'], look)

    def test_the_ticket_is_one_column_on_a_phone(self):
        rules = looks.read_look('events')['rules']
        self.assertIn('@media (min-width: 600px) { .lk .ev-ticket dl { grid-template-columns: repeat(3', rules)
        self.assertEqual(rules.count('.ev-ticket dl {'), 2)

    def test_every_edition_passes_the_contrast_audit(self):
        for look in looks.look_names():
            for edition, form in ((e, f) for e in looks.read_look(look)['editions'] for f in looks.read_look(look)['forms']):
                with self.subTest(look=look, edition=edition, form=form):
                    css = looks.look_css(BASE_CSS, look, edition, form=form)
                    report = accessibility.audit_stylesheet(css)
                    self.assertTrue(report.passed, accessibility.format_failures(report))
                    self.assertEqual(looks.current_look(css), (look, edition))
                    self.assertNotIn('has no .dark-band', ' '.join(report.review_notes))
                    used = set(re.findall(r'var\((--[\w-]+)\)', css))
                    declared = set(re.findall(r'(--[\w-]+)\s*:', css))
                    self.assertEqual(used - declared, set())

    def test_a_long_phone_never_forces_its_line(self):
        for look, name in (('professional', 'pr-tel'), ('real-estate', 're-tel')):
            rule = re.search(rf'\.lk \.{name} {{([^}}]*)}}', looks.read_look(look)['rules']).group(1)
            self.assertNotIn('nowrap', rule)
            self.assertIn('min(9.8vw,', rule)

    def test_every_edition_can_wear_any_brand_colour(self):
        brands = ('#0057B8', '#00843D', '#D52B1E', '#FF6A13', '#FFD100', '#E4007C', '#6B1F2E', '#00B2A9', '#111111', '#808080')
        for look in looks.look_names():
            for edition in looks.read_look(look)['editions']:
                own = dict(looks.read_edition(look, edition)[0])
                for brand in brands:
                    with self.subTest(look=look, edition=edition, brand=brand):
                        report = accessibility.audit_stylesheet(looks.look_css(BASE_CSS, look, edition, brand=brand))
                        self.assertTrue(report.passed, accessibility.format_failures(report))
                        worn = dict(looks.edition_tokens(look, edition, brand))
                        self.assertEqual(list(worn), list(own))
                        # The grounds that a look paints itself, which the general audit does not know.
                        for text, ground in (('--on-pop', '--pop'), ('--on-deep', '--deep')):
                            self.assertGreaterEqual(accessibility.contrast_ratio(worn[text], worn[ground]), 4.5)
                        # A look whose main ground is the pop never sets it on the deep ground.
                        if not looks.read_look(look)['main_pop'] and accessibility.contrast_ratio(own['--pop'], own['--deep']) >= 4.6:
                            self.assertGreaterEqual(accessibility.contrast_ratio(worn['--pop'], worn['--deep']), 4.5)

    def test_a_brand_colour_is_exact_where_it_can_be_read(self):
        blue = dict(looks.edition_tokens('hospitality', 'oxblood', '#0057B8'))
        self.assertEqual((blue['--accent'], blue['--deep']), ('#0057B8', '#0057B8'))
        yellow = dict(looks.edition_tokens('local-service', 'blueprint', '#FFD100'))
        self.assertEqual(yellow['--pop'], '#FFD100')
        self.assertEqual(dict(looks.edition_tokens('local-service', 'blueprint', '#0057B8'))['--pop'], '#FFC629')
        self.assertEqual(dict(looks.edition_tokens('portfolio', 'paper', '#0057B8'))['--pop'], '#0057B8')

    def test_the_rules_only_use_tokens_and_system_fonts(self):
        for path in (design.CATALOGUE / 'looks').rglob('*.css'):
            css = path.read_text(encoding='utf-8')
            self.assertNotRegex(css, r'@import|url\(|@font-face', path.name)
            if path.name in ('look.css', 'frame.css') or path.name.startswith('form-'):
                self.assertNotRegex(css, r'#[0-9A-Fa-f]{3,8}\b(?![^{]*\{)', path.name)

    def test_no_theme_hides_the_button_of_its_band(self):
        for slug in design.names('themes'):
            decls, rules, _ = design.read_theme(slug)
            report = accessibility.audit_stylesheet(design.themed_css(BASE_CSS, slug, decls, rules))
            self.assertNotIn('the button is invisible', ' '.join(report.review_notes), slug)

    def test_all_sample_text_has_a_spanish_version(self):
        words = design.sample_words('es')
        sources = [design.read_composition(slug)[0] for slug in design.names('compositions')]
        sources += [design.read_hero(slug)[0] for slug in design.names('heroes')]
        for source in sources:
            source = re.sub(r'<!--.*?-->', '', source, flags=re.S)
            for text in re.findall(r'>([^<>]*[A-Za-z][^<>]*)<', source) + re.findall(r'(?:alt|aria-label)="([^"]+)"', source):
                if re.sub(r'\{\{\w+\}\}', '', text).strip():
                    self.assertIn(text.strip(), words)


class TestCommand(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        shutil.copytree(REPO / 'tests' / 'starter-src', self.root / 'src')
        self.page = self.root / 'src' / 'pages' / 'index.html'
        self.css = self.root / 'src' / 'css' / 'site.css'

    def run_design(self, *args):
        return subprocess.run([sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py'), '--root', str(self.root),
                               *args], capture_output=True, text=True)

    def build_quietly(self):
        with contextlib.redirect_stdout(io.StringIO()):
            build.build(self.root, no_validate=True)

    def test_written_content_is_never_replaced_without_asking(self):
        before = self.page.read_bytes(), self.css.read_bytes()
        refused = self.run_design('look', 'clinic')
        self.assertEqual(refused.returncode, 1)
        self.assertIn('--replace', refused.stderr)
        self.assertEqual(before, (self.page.read_bytes(), self.css.read_bytes()))

    def test_the_menu_look_offers_the_way_before_the_dishes(self):
        text = looks.render('hospitality', 'es')
        self.assertLess(text.index('class="ho-go"'), text.index('class="ho-menu"'))

    def test_a_name_with_a_long_word_is_marked_so_that_its_letters_are_smaller(self):
        self.assertNotIn('long-name', looks.main_tag('portfolio', name='Marta Vidal'))
        self.assertNotIn('long-name', looks.main_tag('portfolio', name='Ana-María Gil-Ruiz'))
        self.assertIn('class="look look-portfolio long-name"', looks.main_tag('portfolio', name='Arquitectura Vidal'))
        self.assertIn(' long-name"', looks.main_tag('events', name='Feria del Queso de Hervás'))
        self.assertIn(' long-name longest-name"', looks.main_tag(
            'events', name='Asesoría Fiscal, Laboral y Contable Martínez de la Fuente'))
        css = self.css.read_text(encoding='utf-8')
        for look, form in (('portfolio', 'cover'), ('portfolio', 'cards'), ('events', None), ('hospitality', 'spread')):
            with self.subTest(look=look, form=form):
                self.assertIn('.long-name ', looks.look_css(css, look, looks.read_look(look)['editions'][0], form=form))

    def test_a_long_email_is_marked_so_that_it_stays_on_one_line(self):
        self.assertNotIn('long-mail', looks.main_tag('portfolio', email='hola@vidal.example'))
        self.assertIn(' long-name long-mail"', looks.main_tag('portfolio', name='Arquitectura Vidal',
                                                              email='estudio@arquitecturavidal.example'))
        site = self.root / 'src' / 'data' / 'site.json'
        config = json.loads(site.read_text(encoding='utf-8'))
        site.write_text(json.dumps({**config, 'contact_email': 'estudio@arquitecturavidal.example'}), encoding='utf-8')
        for look in ('portfolio', 'education', 'saas'):
            with self.subTest(look=look):
                done = self.run_design('look', look, '--replace')
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertRegex(self.page.read_text(encoding='utf-8'), '<main [^>]*long-mail')
                self.assertIn('.long-mail ', self.css.read_text(encoding='utf-8'))

    def test_a_phone_with_its_prefix_is_marked_so_that_it_leaves_the_heading_its_room(self):
        self.assertNotIn('long-phone', looks.main_tag('local-service', phone='918 88 00 11'))
        site = self.root / 'src' / 'data' / 'site.json'
        config = json.loads(site.read_text(encoding='utf-8'))
        site.write_text(json.dumps({**config, 'phone_e164': '+34918880011', 'phone_display': '+34 918 88 00 11'}),
                        encoding='utf-8')
        done = self.run_design('look', 'local-service', '--replace')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(self.page.read_text(encoding='utf-8'), '<main [^>]*long-phone')
        self.assertIn('.long-phone .ls-plate b', self.css.read_text(encoding='utf-8'))
        site.write_text(json.dumps({**config, 'phone_e164': '+34918880011', 'phone_display': '918 88 00 11'}),
                        encoding='utf-8')
        self.assertEqual(self.run_design('look', 'local-service').returncode, 0)
        self.assertNotIn('long-phone', self.page.read_text(encoding='utf-8'))

    def test_the_photograph_of_a_home_goes_beside_the_text_and_not_over_it(self):
        """Over the text it pushed the button of the cover out of the first screen."""
        css = looks.read_look('real-estate')['rules']
        wide = css[css.index('@media (min-width: 960px)'):]
        self.assertRegex(wide, r'\.re-photo \{ grid-column: 2; grid-row: 1;')

    def test_a_look_keeps_the_head_and_a_second_edition_keeps_the_content(self):
        head = self.page.read_text(encoding='utf-8').split('<main')[0]
        done = self.run_design('look', 'clinic', '--edition', 'sage', '--replace')
        self.assertEqual(done.returncode, 0, done.stderr)
        text = self.page.read_text(encoding='utf-8')
        self.assertTrue(text.startswith(head))
        self.assertIn('<main id="main" class="look look-clinic">', text)
        self.page.write_text(text.replace('Book your first visit', 'Come and see us'), encoding='utf-8')
        again = self.run_design('look', 'clinic', '--edition', 'azure')
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn('Come and see us', self.page.read_text(encoding='utf-8'))
        css = self.css.read_text(encoding='utf-8')
        self.assertEqual(looks.current_look(css), ('clinic', 'azure'))
        self.assertEqual(css.count(design.THEME_OPEN), 1)
        site = json.loads((self.root / 'src' / 'data' / 'site.json').read_text(encoding='utf-8'))
        self.assertEqual(site['theme_color'], '#FFFFFF')

    def test_a_theme_does_not_strip_a_look_by_accident(self):
        self.run_design('look', 'events', '--replace')
        refused = self.run_design('theme', 'orchard')
        self.assertEqual(refused.returncode, 1)
        self.assertIn('--replace-look', refused.stderr)
        self.assertEqual(self.run_design('theme', 'orchard', '--replace-look').returncode, 0)

    def test_the_look_speaks_the_language_of_the_site_and_replaces_the_header_layout(self):
        path = self.root / 'src' / 'data' / 'site.json'
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding='utf-8')), language='es')), encoding='utf-8')
        design.apply_header(self.root, 'centered')
        looks.apply_look(self.root, 'hospitality', replace=True)
        self.assertIn('Cuándo abrimos', self.page.read_text(encoding='utf-8'))
        self.assertEqual(layouts.header_layout(self.css.read_text(encoding='utf-8')), 'bar')
        design.add_composition(self.root, 'faq', 'src/pages/index.html', after='concept')
        self.assertIn('Preguntas frecuentes', self.page.read_text(encoding='utf-8'))

    def set_site(self, **values):
        path = self.root / 'src' / 'data' / 'site.json'
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding='utf-8')), **values)), encoding='utf-8')

    def test_what_the_site_knows_is_written_with_its_links(self):
        self.set_site(phone_e164='+34961234567', phone_display='961 234 567', contact_email='hola@fixture-site.dev',
                      street_address='Calle Mayor, 3', language='es', opening_hours_closed=True,
                      opening_hours=[{'days': ['Mo', 'Tu'], 'opens': '08:00', 'closes': '14:30'},
                                     {'days': ['Mo'], 'opens': '17:00', 'closes': '00:30'}])
        for look in looks.look_names():
            with self.subTest(look=look):
                looks.apply_look(self.root, look, replace=True)
                text = self.page.read_text(encoding='utf-8')
                self.assertNotIn('900 000 000', text)
                self.assertNotIn('data-fill', text)
                if look not in ('hospitality', 'events'):
                    self.assertIn('<a href="tel:+{{phone_digits}}">', text)
        looks.apply_look(self.root, 'hospitality', replace=True)
        text = self.page.read_text(encoding='utf-8')
        self.assertIn('>{{street_address}}</h2>', text)
        self.assertIn('<ul class="ho-week">{{opening_week}}</ul>', text)

    def test_the_day_sign_follows_the_opening_hours(self):
        self.set_site(language='es', opening_hours_closed=True,
                      opening_hours=[{'days': ['Mo', 'Tu'], 'opens': '08:00', 'closes': '14:30'},
                                     {'days': ['Mo'], 'opens': '17:00', 'closes': '00:30'}])
        looks.apply_look(self.root, 'hospitality', replace=True)
        source = self.page.read_text(encoding='utf-8')
        home = self.root / 'dist' / 'index.html'
        self.build_quietly()
        self.assertIn('<li><b>L</b><span>8:00 – 14:30<br>17:00 – 0:30</span></li>', home.read_text(encoding='utf-8'))
        self.assertIn('<li class="ho-shut"><b>D</b><span>Cerrado</span></li>', home.read_text(encoding='utf-8'))
        self.set_site(opening_hours=[{'days': ['Su'], 'opens': '09:15', 'closes': '13:00'}])
        self.build_quietly()
        self.assertIn('<li><b>D</b><span>9:15 – 13:00</span></li>', home.read_text(encoding='utf-8'))
        self.assertNotIn('14:30', home.read_text(encoding='utf-8'))
        self.assertEqual(self.page.read_text(encoding='utf-8'), source)

    def test_a_day_without_hours_blocks_until_the_owner_says_it_is_closed(self):
        self.set_site(opening_hours=[{'days': ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'], 'opens': '08:00', 'closes': '14:30'}])
        looks.apply_look(self.root, 'hospitality', replace=True)
        self.build_quietly()
        found = [f for f in check_site.prelaunch_findings(self.root, self.root / 'dist') if 'day sign' in f[1]]
        self.assertEqual(len(found), 1)
        self.assertIn('(Sunday)', found[0][1])
        self.assertEqual(check_site.prelaunch_severity(found[0]), 'blocking')
        self.set_site(opening_hours_closed=True)
        self.assertFalse([f for f in check_site.prelaunch_findings(self.root, self.root / 'dist') if 'day sign' in f[1]])

    def test_a_site_with_its_own_opening_week_text_keeps_it(self):
        self.set_site(opening_week='Every day', opening_hours=[{'days': ['Mo'], 'opens': '08:00', 'closes': '14:30'}])
        self.page.write_text(self.page.read_text(encoding='utf-8').replace('</main>', '<p>{{opening_week}}</p></main>'),
                             encoding='utf-8')
        self.build_quietly()
        self.assertIn('<p>Every day</p>', (self.root / 'dist' / 'index.html').read_text(encoding='utf-8'))

    def test_the_address_and_the_phone_are_markers_and_not_fixed_text(self):
        self.set_site(phone_e164='+34961234567', phone_display='961 234 567', street_address='Calle Mayor, 3')
        for look in looks.look_names():
            with self.subTest(look=look):
                looks.apply_look(self.root, look, replace=True)
                text = self.page.read_text(encoding='utf-8')
                self.assertNotIn('961 234 567', text)
                self.assertNotIn('Calle Mayor', text)

    def test_a_fact_that_arrives_later_is_filled_without_touching_the_text(self):
        self.set_site(phone_e164='')
        looks.apply_look(self.root, 'local-service', replace=True)
        text = self.page.read_text(encoding='utf-8')
        self.assertIn('data-fill="phone">900 000 000', text)
        self.page.write_text(text.replace('First service', 'Leaks'), encoding='utf-8')
        self.set_site(phone_e164='+34961234567')
        self.assertFalse(looks.apply_look(self.root, 'local-service')[2])
        text = self.page.read_text(encoding='utf-8')
        self.assertIn('Leaks', text)
        self.assertNotIn('900 000 000', text)

    def test_a_second_form_reorders_the_page_and_is_kept_by_another_edition(self):
        for look in looks.look_names():
            data = looks.read_look(look)
            self.assertEqual(len(data['forms']), 2, look)
            first, second = (re.findall(r'<section\b[^>]*\bid="([^"]+)"', looks.render(look, form=form))
                             for form in data['forms'])
            self.assertEqual(sorted(first), sorted(second))
            self.assertNotEqual(first, second)
        looks.apply_look(self.root, 'clinic', 'sage', replace=True, form='reception')
        looks.apply_look(self.root, 'clinic', 'azure')
        self.assertIn('look-clinic form-reception"', self.page.read_text(encoding='utf-8'))
        self.assertIn('.cl-care { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 2fr)',
                      self.css.read_text(encoding='utf-8'))
        self.assertEqual(self.run_design('look', 'clinic', '--form', 'nope').returncode, 1)

    def test_the_drawing_suits_the_schema_type(self):
        self.assertEqual(looks.art_for('hospitality', 'CafeOrCoffeeShop'), 'cup')
        self.assertEqual(looks.art_for('local-service', ['LocalBusiness', 'Electrician']), 'electricity')
        self.assertIsNone(looks.art_for('hospitality', 'Restaurant'))
        for look in looks.look_names():
            data = looks.read_look(look)
            self.assertLessEqual(set(data['types'].values()), set(data['art']), look)

    def test_a_stand_in_photograph_blocks_publication(self):
        looks.apply_look(self.root, 'hospitality', replace=True, material=('photo',))
        text = self.page.read_text(encoding='utf-8')
        self.assertEqual(text.count('<img'), len(re.findall(r'<img[^>]* data-sample>', text)))
        bare = re.sub(r'\s*<!-- SAMPLE COPY.*?-->| data-sample| data-fill="\w+"', '', text)
        self.page.write_text(bare, encoding='utf-8')
        found = [item[1] for item in check_site._prelaunch_pages(self.root) if item[0].endswith('pages/index.html')]
        self.assertTrue(any('stand-in photograph' in message for message in found), found)

    def test_the_change_of_theme_color_is_said(self):
        self.set_site(theme_color='#F7F1DF')
        done = self.run_design('look', 'clinic', '--replace')
        self.assertIn('theme_color: #F7F1DF → #FFFFFF', done.stdout)

    def test_a_brand_colour_is_kept_until_it_is_taken_off(self):
        self.run_design('look', 'clinic', '--edition', 'sage', '--replace')
        plain = self.css.read_bytes()
        done = self.run_design('look', 'clinic', '--edition', 'sage', '--brand', '#ff6a13')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r'brand colour #FF6A13: links and buttons use #[0-9A-F]{6}, because')
        self.assertEqual(self.run_design('look', 'clinic', '--edition', 'azure').returncode, 0)
        css = self.css.read_text(encoding='utf-8')
        self.assertEqual((looks.current_look(css), looks.current_brand(css)), (('clinic', 'azure'), '#FF6A13'))
        self.assertEqual(css.count('/* brand: '), 1)
        self.assertEqual(self.run_design('look', 'clinic', '--edition', 'sage', '--brand', 'none').returncode, 0)
        self.assertEqual(self.css.read_bytes(), plain)

    def test_a_brand_colour_that_is_not_seen_as_it_is_is_said(self):
        self.assertIn('is kept for the grounds', self.run_design('look', 'clinic', '--brand', '#FFD100', '--replace').stdout)
        self.assertIn('no ground for the exact', self.run_design('look', 'hospitality', '--brand', '#FFD100', '--replace').stdout)

    def test_a_colour_that_cannot_be_a_brand_is_refused(self):
        before = self.page.read_bytes(), self.css.read_bytes()
        for value in ('blue', '#12345', '#12345678', '#FFFDF5'):
            refused = self.run_design('look', 'clinic', '--brand', value, '--replace')
            self.assertEqual(refused.returncode, 1, value)
            self.assertEqual(before, (self.page.read_bytes(), self.css.read_bytes()))

    def test_unknown_names_are_refused(self):
        for args in (('look', 'nope'), ('look', 'clinic', '--edition', 'nope'), ('look', 'clinic', '--art', 'nope')):
            self.assertEqual(self.run_design(*args, '--replace').returncode, 1, args)

    def test_a_look_is_not_the_generic_look_and_its_sections_have_shapes(self):
        looks.apply_look(self.root, 'saas', 'lime', replace=True)
        layout = layouts.site_layout(self.root)
        self.assertEqual(layout['pages']['index.html']['hero'], 'look-saas')
        self.assertIn('table', [s['shape'] for s in layout['pages']['index.html']['sections']])
        self.assertFalse([n for n in layouts.design_review(layout) if 'default header' in n['note']])

    def test_prelaunch_blocks_while_a_sample_value_is_marked(self):
        looks.apply_look(self.root, 'local-service', replace=True)
        text = re.sub(r'\s*<!-- SAMPLE COPY.*?-->', '', self.page.read_text(encoding='utf-8'))
        self.page.write_text(text, encoding='utf-8')
        found = [item for item in check_site._prelaunch_pages(self.root) if item[0].endswith('index.html')]
        self.assertTrue(any('data-sample' in item[1] for item in found), found)
        text = re.sub(r' data-sample| data-fill="\w+"', '', text)
        self.page.write_text(text, encoding='utf-8')
        found = [item[1] for item in check_site._prelaunch_pages(self.root) if item[0].endswith('pages/index.html')]
        self.assertEqual(len(found), 1, found)
        self.assertIn('900 000 000', found[0])
        self.page.write_text(text.replace('900 000 000', '961 234 567'), encoding='utf-8')
        self.assertFalse([item for item in check_site._prelaunch_pages(self.root)
                          if item[0].endswith('pages/index.html')])

    def dish_findings(self, text):
        self.page.write_text(text, encoding='utf-8')
        return [item for item in check_site._prelaunch_pages(self.root)
                if item[0].endswith('pages/index.html') and 'sample price' in item[1]]

    def test_every_dish_at_the_sample_price_blocks_once_its_mark_is_gone(self):
        for form in looks.read_look('hospitality')['forms']:
            with self.subTest(form=form):
                looks.apply_look(self.root, 'hospitality', form=form, replace=True)
                text = self.page.read_text(encoding='utf-8')
                self.assertEqual(self.dish_findings(text), [])  # data-sample reports them already
                found = self.dish_findings(text.replace(' data-sample', ''))
                self.assertEqual(len(found), 1, found)
                self.assertTrue(found[0][1].startswith(f'{text.count("0,00 €")} dish(es)'), found)
                self.assertEqual(check_site.prelaunch_severity(found[0]), 'blocking')

    def test_only_a_dish_at_zero_without_its_mark_is_a_sample_price(self):
        dish = '<li{}><p class="ho-dish"><span>Tostada</span><span{}>{}</span></p><p>Con tomate.</p></li>'
        for item, mark, price, expected in (('', '', '0,00 €', 1), ('', '', '0,00&nbsp;€', 1), ('', '', '0,00€', 1),
                                            ('', ' data-sample', '0,00 €', 0), (' data-sample', '', '0,00 €', 0),
                                            ('', '', '10,00 €', 0), ('', '', '2,50 €', 0)):
            with self.subTest(item=item, mark=mark, price=price):
                self.assertEqual(len(self.dish_findings(f'<ul>{dish.format(item, mark, price)}</ul>')), expected)
        for text in ('<td>0,00 €</td>', f'<!-- {dish.format("", "", "0,00 €")} -->',
                     dish.format('', '', '3,00 €') + '<p>Envío: 0,00 €</p>'):
            with self.subTest(text=text):
                self.assertEqual(self.dish_findings(text), [])

    def test_a_sample_sentence_left_behind_blocks_after_the_comments_are_gone(self):
        self.set_site(language='es')
        for look, sentence in (('product-showcase', 'Qué haces, con qué material y dónde lo haces.'),
                               ('professional', 'Los documentos que preparáis y los trámites que hacéis por el cliente.')):
            looks.apply_look(self.root, look, replace=True)
            text = re.sub(r'\s*<!-- SAMPLE COPY.*?-->', '', self.page.read_text(encoding='utf-8'))
            # Everything else is written: only the element with the forgotten sentence keeps its mark.
            text = re.sub(r' data-sample(?: data-fill="\w+")?(?!>' + re.escape(sentence) + ')', '', text)
            self.page.write_text(text.replace('900 000 000', '961 234 567'), encoding='utf-8')
            found = [item[1] for item in check_site._prelaunch_pages(self.root) if item[0].endswith('pages/index.html')]
            self.assertEqual(len(found), 1, found)
            self.assertIn(sentence, found[0])


class TestProposals(unittest.TestCase):
    def test_the_options_start_from_the_look_and_end_with_pieces(self):
        result = proposal.build_look_options('hospitality', material=('photo',), seed='Bar Colón')
        a, b, c = result['options']
        self.assertEqual(a['look']['name'], 'hospitality')
        self.assertNotEqual(a['look']['edition'], b['look']['edition'])
        self.assertIsNone(c.get('look'))
        plan = design.build_design_plan('hospitality', config={'site_name': 'Bar Colón'}, material=('photo',))
        self.assertEqual(plan['look']['edition'], a['look']['edition'], 'option A is the plan')
        self.assertIn('--has photo', plan['look']['command'])
        self.assertIsNone(design.build_design_plan('hospitality', 'orchard')['look'], "an owner's theme is kept")

    def test_businesses_of_one_kind_start_from_different_editions(self):
        names = ('Bar Colón', 'La Taberna', 'Casa Lola', 'El Rincón', 'Bar Pepe', 'Café Central', 'La Bodeguita', 'Bar Sol')
        self.assertEqual(len({looks.edition_order('hospitality', name)[0] for name in names}), 3)
        self.assertEqual(looks.edition_order('hospitality', 'Bar Sol'), looks.edition_order('hospitality', 'Bar Sol'))

    def test_previews_of_the_looks_are_static_and_in_the_language_of_the_site(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copytree(REPO / 'tests' / 'starter-src', root / 'src')
            path = root / 'src' / 'data' / 'site.json'
            path.write_text(json.dumps(dict(json.loads(path.read_text(encoding='utf-8')), language='es')), encoding='utf-8')
            for blueprint in looks.look_names():
                result = proposal.build_look_options(blueprint, material=('photo',), seed='Uno')
                index = proposal.write_previews(root, result, 'Uno')
                for label in 'abc':
                    page = (index.parent / label / 'index.html').read_text(encoding='utf-8')
                    self.assertNotRegex(page, r'<script|\{\{|src="/|href="/|og-image')
                    self.assertNotIn('Replace', page)
                self.assertIn(f'look-{blueprint}', (index.parent / 'a' / 'index.html').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
