#!/usr/bin/env python3
"""Unified project-readiness report built from Legible's existing checks.

This module orchestrates the current build, generated-output validator, prepublication audit and
legal inventory. It does not duplicate their rules or certify legal compliance, SEO performance or
full accessibility conformance.
"""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import io
import json
import re
import os
import sys
from pathlib import Path

import accessibility
import build as build_engine
import check_site
import legal_review
import page_load
from common import (BuildError, environment_settings, get_git_commit_message, get_git_info, hide_credentials,
                    load_site_config, resolve_site_url)
from reporting import KO, OK, Report, REPORT_BANNER, WARN


def _status(failed=False, needs_review=False):
    if failed:
        return 'FAIL'
    if needs_review:
        return 'REVIEW'
    return 'PASS'


def _as_items(items):
    return [{'file': str(file), 'message': str(message)} for file, message, *_rest in items]


def _pending_legal_outputs(root, inventory):
    """In `starter`, the built page of each legal page published with `legal_review: pending`, mapped to its
    source file. AGENTS.md lets the local preview publish those drafts so the owner can read them in place:
    their `[CONFIRM: ...]` notes and SAMPLE COPY comment are legal review tasks there, not failures."""
    if not inventory or load_site_config(root).get('project_mode') != 'starter':
        return {}
    return {f"{page['slug']}/index.html": page['file'] for page in inventory['pages']
            if page.get('exists') and page.get('published') and page.get('review') == 'pending'}


def _is_pending_legal_finding(finding, pending):
    """A prelaunch finding about the SAMPLE COPY comment or the visible [CONFIRM of pending legal pages only."""
    file, message = finding[0], finding[1]
    if file in pending.values() and 'SAMPLE COPY' in message:
        return True
    named = re.findall(r'[\w./-]+/index\.html', message) if '[CONFIRM' in message else []
    return bool(named) and all(name in pending for name in named)


def _prelaunch_groups(findings):
    grouped = {'identity': [], 'commercial': [], 'content': [], 'legal': [], 'accessibility': [], 'optional': []}
    for finding in findings:
        file, message, _action = finding[:3]
        severity = check_site.prelaunch_severity(finding)
        item = {'file': file, 'message': message, 'action': _action, 'severity': severity}
        if severity == 'optional':
            grouped['optional'].append(item)
        elif message.startswith(accessibility.PREFIXES):
            grouped['accessibility'].append(item)
        elif message.startswith(page_load.PREFIXES):
            grouped['content'].append(item)
        elif file == 'src/data/site.json' and (
                'no real email or phone is configured' in message
                or 'contact_email' in message or 'phone_e164' in message or 'whatsapp_e164' in message):
            grouped['commercial'].append(item)
        elif file == 'src/data/site.json' and 'legal field(s)' in message:
            grouped['legal'].append(item)
        elif file in ('src/data/site.json', 'wrangler.toml'):
            grouped['identity'].append(item)
        else:
            grouped['content'].append(item)
    return grouped


def _authorised_scripts(root):
    """The owner's own scripts, from `site_code` in site.json: counted in the report, never hidden."""
    scripts, _problems = page_load.authorised_scripts(load_site_config(root))
    return [{'file': file, 'reason': reason} for file, reason in scripts.items()]


def _legal_actions(inventory):
    actions = [inventory['identity_notice']] if inventory.get('identity_notice') else []
    to_review = {}  # a page that holds several legal texts is one task
    for page in inventory['pages']:
        review = page['review']
        if review in ('pending', 'not recorded', 'missing page') or review.startswith('invalid status:'):
            to_review.setdefault((page['file'], review), []).append(page['label'])
    for (file, review), labels in to_review.items():
        actions.append({
            'file': file,
            'message': f"{', '.join(labels)}: legal applicability/content review is {review}.",
            'action': 'Complete and review the page if applicable, or record legal_review: not-applicable and keep it unpublished.',
        })
    unnamed = [channel['label'] for channel in inventory.get('channels', []) if not channel['named_in_privacy_policy']]
    if unnamed:
        actions.append({
            'file': 'privacy policy',
            'message': 'The site sends visitors to channels run by third parties that the privacy policy does not '
                       f'name: {", ".join(unnamed)}.',
            'action': 'Say in the privacy policy what data a person shares by using each one and that the '
                      "provider's own terms apply (the drafts have a section for it), or remove the channel.",
        })
    if inventory['integrations']:
        reviewed = all(any(page['review'] in ('owner-reviewed', 'professional-reviewed')
                           for page in inventory['pages'] if page.get('kind') == kind)
                       for kind in ('privacy-policy', 'cookie-policy'))
        if not reviewed:
            providers = ', '.join(item['label'] for item in inventory['integrations'])
            actions.append({
                'file': 'source integration inventory',
                'message': f'Detected source indicators need to be reconciled with privacy/cookie disclosures: {providers}.',
                'action': 'Verify actual deployed behaviour and provider-side practices; update applicable legal pages before marking their review complete.',
            })
    return actions


def create_readiness_report(root, out_dir=None, site_url_override=None, strict=False, minify=None,
                            switches=None):
    """Build once, then aggregate the existing checks into one readiness object.

    ``build(..., no_validate=True)`` performs generation and build-integrity checks. The generated-output
    validator is then run exactly once through ``check_site.run_checks_detailed`` so SEO/integrity and
    accessibility can be reported separately without invoking duplicate validators.

    ``switches`` says where ``minify`` and ``strict`` come from (see ``common.environment_settings``).
    """
    root = Path(root).resolve()
    out = Path(out_dir or root / 'dist')
    if not out.is_absolute():
        out = (root / out).resolve()

    report = {
        'schema_version': 1,
        '_build_report_output': '',  # Internal text captured from this run's real source build.
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'project': {'name': 'Unknown project', 'site_url': None, 'mode': 'production',
                    'domain_configured': False},
        'source': dict(zip(('branch', 'commit'), get_git_info(root)), message=get_git_commit_message(root)),
        'environment': environment_settings(root, site_url_override, switches or {
            'CSS_MINIFY': (bool(minify), 'default' if minify is None else 'command line'),
            'CHECK_STRICT': (bool(strict), 'command line' if strict else 'default')}),
        'output_dir': str(out),
        'strict': bool(strict),
        'status': 'NOT READY',
        'build': {'status': 'NOT RUN', 'pages_generated': 0, 'total_bytes': 0, 'minified': bool(minify),
                  'sizes': {}, 'images': {}, 'warnings': [], 'errors': []},
        'validation': {'status': 'NOT RUN', 'errors': [], 'warnings': []},
        'seo': {'status': 'NOT RUN', 'errors': [], 'warnings': []},
        'accessibility': {'status': 'NOT RUN', 'errors': [], 'review_notes': [], 'findings': [],
                          'scope': 'Automated stylesheet checks only; not a full WCAG conformance audit.'},
        'publication': {'status': 'NOT RUN', 'counts': {'blocking': 0, 'conditional': 0, 'optional': 0},
                        'findings': []},
        'identity': {'status': 'NOT RUN', 'findings': []},
        'commercial': {'status': 'NOT RUN', 'findings': []},
        'content': {'status': 'NOT RUN', 'findings': [], 'authorised_scripts': []},
        'legal': {'status': 'NOT RUN', 'identity_availability': 'unknown', 'pages': [],
                  'integrations': [], 'findings': [], 'limitations': []},
        'optional': [],
        'limitations': [
            'READY is a project-readiness result, not a legal compliance certificate or SEO ranking guarantee.',
            'Legal source scanning cannot prove the absence of server-side processing, cookies or third-party services.',
            'Automated accessibility checks do not replace manual testing with assistive technology and real content.',
            'The owner remains responsible for confirming factual accuracy, conversion routes and applicable legal duties.',
        ],
    }

    try:
        config = load_site_config(root)
        report['project']['name'] = str(config.get('site_name') or 'Unnamed project')
        report['project']['mode'] = config.get('project_mode', 'production')
        report['project']['domain_configured'] = bool(
            site_url_override or os.environ.get('SITE_URL') or config.get('site_url'))
        report['project']['site_url'] = resolve_site_url(config, site_url_override)
    except (BuildError, OSError, ValueError) as exc:
        report['build']['status'] = 'FAIL'
        report['build']['errors'].append(str(exc))

    build_output = io.StringIO()
    build_error_output = io.StringIO()
    build_diagnostics = build_engine.BuildDiagnostics()
    if report['build']['status'] != 'FAIL':
        try:
            with redirect_stdout(build_output), redirect_stderr(build_error_output):
                build_ok = build_engine.build(
                    root,
                    out_dir=out,
                    minify=minify,
                    no_validate=True,
                    strict=False,
                    site_url_override=site_url_override,
                    diagnostics=build_diagnostics,
                )
            captured = build_output.getvalue() + '\n' + build_error_output.getvalue()
            report['_build_report_output'] = captured
            report['build']['warnings'] = [f'{file}: {message}' for file, message in build_diagnostics.warnings]
            report['build']['errors'] = [f'{file}: {message}' for file, message in build_diagnostics.errors]
            report['build']['pages_generated'] = build_diagnostics.generated
            report['build']['total_bytes'] = build_diagnostics.total_bytes
            report['build']['sizes'] = {name: {'before': before, 'after': after}
                                        for name, (before, after) in build_diagnostics.sizes.items()}
            report['build']['images'] = build_engine.image_counts(build_diagnostics.image_report)
            if build_ok:
                report['build']['status'] = 'PASS'
            else:
                report['build']['status'] = 'FAIL'
                if not report['build']['errors']:
                    report['build']['errors'] = ['Build did not complete successfully.']
        except (BuildError, OSError, ValueError, RuntimeError) as exc:
            report['_build_report_output'] = build_output.getvalue() + '\n' + build_error_output.getvalue()
            report['build']['status'] = 'FAIL'
            # Exceptions are already structured values here; never parse the terminal presentation
            # to recover an error message.
            report['build']['errors'] = [str(exc)]

    findings = []
    grouped = {'identity': [], 'commercial': [], 'content': [], 'legal': [], 'accessibility': [], 'optional': []}
    legal_inventory_data = None
    try:
        legal_inventory_data = legal_review.legal_inventory(root)
        report['legal']['status'] = 'PASS'
        report['legal']['identity_availability'] = legal_inventory_data['legal_data_level']
        report['legal']['pages'] = legal_inventory_data['pages']
        report['legal']['integrations'] = legal_inventory_data['integrations']
        report['legal']['limitations'] = legal_inventory_data['limitations']
        report['legal']['findings'] = _legal_actions(legal_inventory_data)
        if report['legal']['findings']:
            report['legal']['status'] = 'REVIEW'
    except (OSError, ValueError) as exc:
        report['legal']['status'] = 'FAIL'
        report['legal']['findings'] = [{'file': 'legal inventory', 'message': str(exc),
                                        'action': 'Fix the legal-review input and rerun the report.'}]

    if report['build']['status'] == 'PASS':
        try:
            config = load_site_config(root)
            site_url = resolve_site_url(config, site_url_override)
            validation = check_site.run_checks_detailed(out, site_url, config.get('min_words_by_path'))
            pending_legal = _pending_legal_outputs(root, legal_inventory_data)
            confirm_notes = sorted({file for file, message in validation['warnings']
                                    if file in pending_legal and '[CONFIRM' in message})
            if confirm_notes:
                for key in ('warnings', 'seo_warnings'):
                    validation[key] = [item for item in validation[key]
                                       if not (item[0] in confirm_notes and '[CONFIRM' in item[1])]
                report['legal']['findings'].extend(
                    {'file': pending_legal[file],
                     'message': 'the preview publishes it with [CONFIRM: ...] notes still in the text.',
                     'action': 'Resolve each note with the owner and delete the SAMPLE COPY comment before '
                               'production; in the local preview they are review tasks, not failures.'}
                    for file in confirm_notes)
                report['legal']['status'] = 'REVIEW'
            errors = validation['errors']
            warnings = validation['warnings']
            report['validation']['errors'] = _as_items(errors)
            report['validation']['warnings'] = _as_items(warnings)
            validation_failed = bool(errors or (strict and warnings))
            report['validation']['status'] = _status(validation_failed, bool(warnings) and not strict)

            report['seo']['errors'] = _as_items(validation['seo_errors'])
            report['seo']['warnings'] = _as_items(validation['seo_warnings'])
            report['seo']['status'] = _status(
                bool(validation['seo_errors']) or (strict and bool(validation['seo_warnings'])),
                bool(validation['seo_warnings']) and not strict,
            )

            report['accessibility']['errors'] = _as_items(validation['accessibility_errors'])
            report['accessibility']['review_notes'] = list(validation['accessibility_review_notes'])
            report['accessibility']['status'] = _status(
                bool(validation['accessibility_errors']),
                bool(validation['accessibility_review_notes']),
            )

            findings = check_site.prelaunch_findings(root, out, site_url_override)
            # The drafts the preview publishes for the owner to read are legal tasks, not site content tasks.
            findings = [finding for finding in findings if not _is_pending_legal_finding(finding, pending_legal)]
            prelaunch = check_site.prelaunch_summary(findings)
            report['publication']['status'] = prelaunch['status']
            report['publication']['counts'] = prelaunch['counts']
            report['publication']['findings'] = [
                {'file': item[0], 'message': item[1], 'action': item[2],
                 'severity': check_site.prelaunch_severity(item)}
                for item in findings
            ]
            grouped = _prelaunch_groups(findings)

            def group_status(items):
                return _status(
                    any(item['severity'] == 'blocking' for item in items),
                    any(item['severity'] == 'conditional' for item in items),
                )

            report['identity'] = {'status': group_status(grouped['identity']), 'findings': grouped['identity']}
            report['commercial'] = {'status': group_status(grouped['commercial']), 'findings': grouped['commercial']}
            report['content'].update(status=group_status(grouped['content']), findings=grouped['content'],
                                     authorised_scripts=_authorised_scripts(root))
            report['optional'] = grouped['optional']
            report['accessibility']['findings'] = grouped['accessibility']
            if grouped['accessibility'] and report['accessibility']['status'] == 'PASS':
                report['accessibility']['status'] = 'REVIEW'
            # Legal source placeholders/identity tasks from prelaunch are presented with the legal inventory.
            if grouped['legal']:
                report['legal']['findings'].extend(grouped['legal'])
                if report['legal']['status'] == 'PASS':
                    report['legal']['status'] = 'REVIEW'
        except (BuildError, OSError, ValueError, RuntimeError) as exc:
            report['validation']['status'] = 'FAIL'
            report['validation']['errors'] = [{'file': 'readiness validation', 'message': str(exc)}]
            report['seo']['status'] = 'FAIL'
            report['seo']['errors'] = [{'file': 'readiness validation', 'message': str(exc)}]
            report['publication']['status'] = 'NOT RUN'
            report['content']['status'] = 'NOT RUN'
            report['identity']['status'] = 'NOT RUN'
            report['commercial']['status'] = 'NOT RUN'
    else:
        report['validation']['status'] = 'NOT RUN'
        report['seo']['status'] = 'NOT RUN'
        report['accessibility']['status'] = 'NOT RUN'
        report['publication']['status'] = 'NOT RUN'
        report['content']['status'] = 'NOT RUN'
        report['identity']['status'] = 'NOT RUN'
        report['commercial']['status'] = 'NOT RUN'
        report['publication']['findings'] = []

    build_review = bool(report['build']['warnings'])
    validation_warnings = bool(report['validation']['warnings'])
    strict_warning_failure = bool(strict and (build_review or validation_warnings))
    blocking = (
        report['build']['status'] == 'FAIL'
        or report['validation']['status'] == 'FAIL'
        or report['publication']['status'] == 'NOT READY'
        or report['legal']['status'] == 'FAIL'
        or strict_warning_failure
    )
    review = (
        report['build']['status'] == 'PASS' and build_review
        or report['validation']['status'] == 'REVIEW'
        or report['seo']['status'] == 'REVIEW'
        or report['accessibility']['status'] == 'REVIEW'
        or report['publication']['status'] == 'READY WITH REVIEW'
        or report['legal']['status'] == 'REVIEW'
    )
    report['status'] = 'NOT READY' if blocking else ('READY WITH REVIEW' if review else 'READY')
    return report



def readiness_exit_code(report, allow_not_ready=False):
    """Return the CLI exit code, optionally tolerating publication blockers for local development.

    ``allow_not_ready`` never masks a failed build, generated-output validator, SEO check, accessibility
    contrast check, legal inventory, or a warning promoted to failure by strict mode. It only lets a local
    development workflow continue when the remaining NOT READY state comes from publication tasks such as
    uncustomised identity, sample content or conversion details.
    """
    if report.get('status') != 'NOT READY':
        return 0
    if not allow_not_ready:
        return 1

    hard_failure = (
        report.get('build', {}).get('status') != 'PASS'
        or report.get('validation', {}).get('status') == 'FAIL'
        or report.get('seo', {}).get('status') == 'FAIL'
        or report.get('accessibility', {}).get('status') == 'FAIL'
        or report.get('legal', {}).get('status') == 'FAIL'
    )
    strict_warning_failure = bool(report.get('strict')) and bool(
        report.get('build', {}).get('warnings') or report.get('validation', {}).get('warnings'))
    return 1 if hard_failure or strict_warning_failure else 0


def _summary_section(report, data, starter):
    project = data['project']
    if starter:
        shipped_base = project.get('name') == 'Legible' and not project.get('domain_configured')
        report.section('LEGIBLE STARTER PROJECT' if shipped_base else 'STARTER PROJECT')
        # The shipped base is the Legible website itself; after `legible start` the same starter mode previews
        # the owner's site, so nothing else may assume which site this is.
        if shipped_base:
            report.row('About', 'This is the real Legible project website and documentation, not a fictional business '
                                'template.')
    else:
        report.section('LEGIBLE PROJECT READINESS')
        report.row('Overall status', data['status'], _mark(data['status']))
    report.row('Project', project['name'])
    report.row('Mode', 'STARTER / LOCAL PREVIEW' if starter else 'PRODUCTION')
    if starter:
        report.row('Public domain', 'CONFIGURED — pages remain noindex in starter mode' if project['domain_configured']
                   else 'PENDING — owner configuration')
    report.row('Site URL', hide_credentials(project.get('site_url') or '(not set)')
               + (' (reserved origin, not a publishable domain)' if starter and not project['domain_configured'] else ''))
    source = data['source']
    report.row('Commit', source['commit'] + (f" on {source['branch']}" if source['branch'] != 'unknown' else '')
               + (f": {source['message']}" if source['message'] != 'unknown' else ''))
    report.row('Generated', data['generated_at'])
    report.row('Output folder', data['output_dir'])
    if data['build']['status'] == 'PASS':
        report.row('Output', f"{data['build']['pages_generated']} HTML pages, "
                             f"{data['build']['total_bytes']:,} bytes with every file")
    scripts = len(data['content']['authorised_scripts'])
    if scripts:
        report.row('Site code', f"{scripts} script{'s' if scripts > 1 else ''} authorised in src/data/site.json")


def _mark(status):
    """Column 0 for a status of the report. NOT RUN has none: the failure that stopped the checks is the KO."""
    return {'PASS': OK, 'READY': OK, 'FAIL': KO, 'NOT READY': KO, 'NOT RUN': ''}.get(status, WARN)


def _checks_section(report, data, starter):
    counts = data['publication']['counts']
    tasks = ', '.join(f'{counts[name]} {name}' for name in ('blocking', 'conditional', 'optional'))
    build = data['build']
    report.section('CHECKS')
    if build['status'] == 'PASS' and build['warnings']:  # strict mode makes them block the publication
        report.check('Build', f"PASS, {len(build['warnings'])} warning(s)", KO if data['strict'] else WARN)
    else:
        report.check('Build', build['status'], _mark(build['status']))
    checks = [('Validation', 'validation'), ('SEO / integrity', 'seo'), ('Accessibility', 'accessibility')]
    if not starter:
        checks += [('Identity', 'identity'), ('Commercial', 'commercial'), ('Public content', 'content'),
                   ('Legal review', 'legal')]
    for label, key in checks:
        report.check(label, data[key]['status'], _mark(data[key]['status']))
    if starter:
        report.check('Publication', 'LOCKED — domain and production mode required', WARN)
    else:
        status = data['publication']['status']
        report.check('Publication audit', f'{status} (tasks: {tasks})', _mark(status))


def _environment_section(report, settings):
    report.section('ENVIRONMENT VARIABLES (VALUE IN USE AND ITS SOURCE)')
    for item in settings:
        report.check(item['name'], f"{item['value']} ({item['source']}"
                     + (f"; {item['note']}" if item['note'] else '') + ')', item['status'])


def _legal_section(report, data, starter):
    legal = data['legal']
    pages = legal['pages']
    report.section('LEGAL PAGES')
    if starter:
        published = len({page['file'] for page in pages if page['published']})
        report.check('Local preview', 'NO BLOCKER — ' + (
            f'{published} legal page(s) published; review below' if published
            else 'legal pages remain unpublished drafts' if any(page['exists'] for page in pages)
            else 'no legal pages in src/pages/'), OK)
        report.row('Before deployment', 'OWNER REVIEW REQUIRED')
    for page in pages:
        state = 'PUBLIC' if page['published'] else 'EXCLUDED' if page['exists'] else 'MISSING'
        report.check(page['label'], f"{state}, review: {page['review']}", legal_review.page_status(page))
    if starter:
        report.row('To decide', 'Before public deployment, decide which notices apply to the real domain, hosting, '
                                'forms, analytics and deployed services. No legal identity or policy is invented.')
        return
    report.row('Owner data', f"{str(legal['identity_availability']).upper()} (how much is filled in, not whether it "
                             'is legally enough)')
    if legal['integrations']:
        report.section('DETECTED SOURCE INTEGRATIONS')
        report.tasks(((', '.join(item['files']), item['label'], 'confirm purpose, data flow, provider and disclosure.')
                      for item in legal['integrations']), WARN)
    elif legal['status'] != 'FAIL':
        report.row('Integrations', 'none detected in the source; services on the server cannot be seen from here')


def _findings_sections(report, data, starter):
    """Everything there is to fix, only the groups that have something."""
    by_severity = {'blocking': KO, 'conditional': WARN, 'optional': ''}

    def section(title, items, status=WARN):
        if items:
            report.section(f'{title} ({len(items)})')
            report.tasks((item.get('file', 'project'), item.get('message', ''), item.get('action', ''),
                          by_severity.get(item.get('severity'), status)) for item in items)

    def as_items(messages, file=''):
        return [{'file': file, 'message': message} for message in messages]

    warning = KO if data['strict'] else WARN
    section('BUILD ERRORS', as_items(data['build']['errors']), KO)
    section('BUILD WARNINGS', as_items(data['build']['warnings']), warning)
    section('TECHNICAL VALIDATION ERRORS', data['validation']['errors'], KO)
    section('TECHNICAL VALIDATION WARNINGS', data['validation']['warnings'], warning)
    section('SEO / SITE INTEGRITY ERRORS', data['seo']['errors'], KO)
    section('ACCESSIBILITY ERRORS', data['accessibility']['errors'], KO)
    section('ACCESSIBILITY VISUAL REVIEW NOTES', as_items(data['accessibility']['review_notes'], 'css/site.css'))
    section('ACCESSIBILITY TASKS', data['accessibility']['findings'])
    legal_tasks = data['legal']['findings']
    if starter:
        # What the preview publishes that is not the owner's yet: base residue, provisional or wrong-size brand
        # files, sample copy. Shown in the preview so it is fixed while the site is built, not at publication.
        section('SITE CONTENT TASKS', data['content']['findings'])
        # Drafts that stay unpublished are not tasks of a local preview; anything the preview publishes is.
        draft_files = {page['file'] for page in data['legal']['pages'] if not page['published']}
        section('LEGAL REVIEW TASKS', [item for item in legal_tasks if item.get('file') not in draft_files])
        return
    section('IDENTITY / CONFIGURATION TASKS', data['identity']['findings'])
    section('COMMERCIAL / CONVERSION TASKS', data['commercial']['findings'])
    section('PUBLIC CONTENT TASKS', data['content']['findings'])
    section('LEGAL REVIEW TASKS', legal_tasks, KO if data['legal']['status'] == 'FAIL' else WARN)
    section('OPTIONAL SOURCE-ONLY RESOURCES', data['optional'])


def _notes_section(report, data, starter, continuing):
    report.section('NOTES')
    if starter:
        optional = len(data['optional'])
        if optional:
            report.row('Reusable references', f'{optional} unpublished page(s) kept in the source; not build errors')
        report.row('Before deployment', 'Configure the real HTTPS site_url, change project_mode to "production", '
                                        'review legal applicability and run the full prepublication audit.')
        return
    if continuing:
        report.row('Local development', 'Continuing because build and technical checks passed. Publication '
                                        'blockers remain; this is not approval to publish.')
    report.rows('Scope', data['limitations'])


def format_readiness_report(data, exit_code=None, allow_not_ready=False):
    """Render readiness as text: summary, checks, sizes, environment, legal pages, tasks and the result."""
    output = io.StringIO()
    report = Report(stream=output)
    starter = data['project']['mode'] == 'starter'
    if exit_code is None:
        exit_code = readiness_exit_code(data)

    report.logo()
    report.title(REPORT_BANNER)
    _summary_section(report, data, starter)
    _checks_section(report, data, starter)
    if data['build']['sizes']:
        sizes = {name: (size['before'], size['after']) for name, size in data['build']['sizes'].items()}
        build_engine.report_sizes(report, sizes, data['build']['minified'], data['build']['images'])
    _environment_section(report, data['environment'])
    _legal_section(report, data, starter)
    _findings_sections(report, data, starter)
    _notes_section(report, data, starter, allow_not_ready and data['status'] == 'NOT READY' and exit_code == 0)

    if starter:
        # The accessibility tasks of the stylesheet are for the owner to review: like the content tasks, they do not
        # make the preview fail.
        technical_ok = all(data[key]['status'] == 'PASS' for key in ('build', 'validation', 'seo')) and (
            data['accessibility']['status'] != 'FAIL' and not data['accessibility']['review_notes'])
        status = WARN if technical_ok else KO
        result = ('LEGIBLE PREVIEW READY — PUBLICATION PENDING' if technical_ok
                  else 'LEGIBLE PREVIEW NEEDS ATTENTION')
    else:
        result = {'NOT READY': 'PUBLICATION NOT READY', 'READY': 'PROJECT READY'}.get(data['status'], data['status'])
        status = _mark(data['status'])
    report.result(f'{result} (exit code {exit_code})', status)
    return output.getvalue()


def print_readiness_report(report, output_format='text', exit_code=None, allow_not_ready=False,
                           include_build_report=False):
    if output_format == 'json':
        # Captured terminal output is an internal presentation detail, not part of
        # the machine-readable readiness schema.
        public_report = {key: value for key, value in report.items() if not key.startswith('_')}
        print(json.dumps(public_report, ensure_ascii=False, indent=2))
    else:
        if include_build_report:
            build_output = str(report.get('_build_report_output', '') or '')
            if build_output:
                sys.stdout.write(build_output)
                if not build_output.endswith('\n'):
                    sys.stdout.write('\n')
                sys.stdout.write('\n')
        print(format_readiness_report(report, exit_code=exit_code, allow_not_ready=allow_not_ready), end='')
