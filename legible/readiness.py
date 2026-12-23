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

import build as build_engine
import check_site
import legal_review
from common import BuildError, load_site_config, resolve_site_url
from reporting import Box, REPORT_BANNER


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
    grouped = {'identity': [], 'commercial': [], 'content': [], 'legal': [], 'optional': []}
    for finding in findings:
        file, message, _action = finding[:3]
        severity = check_site.prelaunch_severity(finding)
        item = {'file': file, 'message': message, 'action': _action, 'severity': severity}
        if severity == 'optional':
            grouped['optional'].append(item)
        elif file == 'src/data/site.json' and (
                'no real email or phone is configured' in message
                or 'contact_email' in message or 'phone_e164' in message):
            grouped['commercial'].append(item)
        elif file == 'src/data/site.json' and 'legal field(s)' in message:
            grouped['legal'].append(item)
        elif file == 'src/data/site.json':
            grouped['identity'].append(item)
        else:
            grouped['content'].append(item)
    return grouped


def _legal_actions(inventory):
    actions = [inventory['identity_notice']] if inventory.get('identity_notice') else []
    for page in inventory['pages']:
        review = page['review']
        if review in ('pending', 'not recorded', 'missing page') or review.startswith('invalid status:'):
            actions.append({
                'file': page['file'],
                'message': f"{page['label']}: legal applicability/content review is {review}.",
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


def create_readiness_report(root, out_dir=None, site_url_override=None, strict=False, minify=None):
    """Build once, then aggregate the existing checks into one readiness object.

    ``build(..., no_validate=True)`` performs generation and build-integrity checks. The generated-output
    validator is then run exactly once through ``check_site.run_checks_detailed`` so SEO/integrity and
    accessibility can be reported separately without invoking duplicate validators.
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
        'output_dir': str(out),
        'strict': bool(strict),
        'status': 'NOT READY',
        'build': {'status': 'NOT RUN', 'pages_generated': 0, 'warnings': [], 'errors': []},
        'validation': {'status': 'NOT RUN', 'errors': [], 'warnings': []},
        'seo': {'status': 'NOT RUN', 'errors': [], 'warnings': []},
        'accessibility': {'status': 'NOT RUN', 'errors': [], 'review_notes': [],
                          'scope': 'Automated stylesheet checks only; not a full WCAG conformance audit.'},
        'publication': {'status': 'NOT RUN', 'counts': {'blocking': 0, 'conditional': 0, 'optional': 0},
                        'findings': []},
        'identity': {'status': 'NOT RUN', 'findings': []},
        'commercial': {'status': 'NOT RUN', 'findings': []},
        'content': {'status': 'NOT RUN', 'findings': []},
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
    grouped = {'identity': [], 'commercial': [], 'content': [], 'legal': [], 'optional': []}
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
            site_url = resolve_site_url(load_site_config(root), site_url_override)
            validation = check_site.run_checks_detailed(out, site_url)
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
            report['content'] = {'status': group_status(grouped['content']), 'findings': grouped['content']}
            report['optional'] = grouped['optional']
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

def _starter_legal_section(box, legal_pages):
    """The starter report's legal block: drafts are no blocker for a local preview, published pages are listed."""
    box.section('LEGAL REVIEW')
    published = [page for page in legal_pages if page['published']]
    if published:
        box.row('Local preview', f'NO BLOCKER — {len(published)} legal page(s) published; review below')
    elif any(page['exists'] for page in legal_pages):
        box.row('Local preview', 'NO BLOCKER — legal pages remain unpublished drafts')
    else:
        box.row('Local preview', 'NO BLOCKER — no legal pages in src/pages/')
    box.row('Before deployment', 'OWNER REVIEW REQUIRED')
    advice = ('Before public deployment, decide which notices apply to the real domain, hosting, forms, '
              'analytics and deployed services. No legal identity or policy is invented.')
    if published:
        box.centered('LEGAL PAGES')
        for page in legal_pages:
            state = 'PUBLIC' if page['published'] else 'EXCLUDED' if page['exists'] else 'MISSING'
            box.lines([(page['label'], f'{state}; review={page["review"]}')])
        box.paragraph(advice)
    elif any(page['exists'] for page in legal_pages):
        box.paragraph('These draft pages are intentionally excluded from the local preview. ' + advice)
    else:
        box.paragraph(advice)


def format_readiness_report(report, exit_code=None, allow_not_ready=False):
    """Render readiness through the same width-aware frame as build/check reports."""
    output = io.StringIO()
    box = Box(stream=output)

    def section(title):
        box.section(title)

    def append_items(title, items, include_action=False):
        if not items:
            return
        section(title)
        for item in items:
            if isinstance(item, str):  # build errors and warnings are plain "file: message" strings
                item = {'file': 'build', 'message': item}
            file = item.get('file', 'project')
            message = item.get('message', '')
            box.lines([(file, message)])
            if include_action and item.get('action'):
                box.lines([('Action', item['action'])])

    if report.get('project', {}).get('mode') == 'starter':
        box.top()
        box.empty()
        box.centered(REPORT_BANNER)
        box.empty()
        domain_configured = report.get('project', {}).get('domain_configured', False)
        # The shipped base is the Legible website itself; after `legible start` the same starter mode previews the
        # owner's site, so nothing below may assume which site this is.
        shipped_base = report['project'].get('name') == 'Legible' and not domain_configured
        if shipped_base:
            box.section('LEGIBLE STARTER PROJECT')
            box.paragraph('This is the real Legible project website and documentation, not a fictional business template.')
        else:
            box.section('STARTER PROJECT')
        box.paragraph('It is configured for local preview.' + ('' if domain_configured
                                                                else ' No public domain has been assigned.'))
        box.row('Project', report['project']['name'])
        box.row('Mode', 'STARTER / LOCAL PREVIEW')
        public_domain_status = ('CONFIGURED — pages remain noindex in starter mode' if domain_configured
                                else 'PENDING — owner configuration')
        box.row('Public domain', public_domain_status)
        preview_origin = report.get('project', {}).get('site_url') or 'https://legible.invalid'
        origin_note = ('configured URL; starter mode remains noindex' if domain_configured
                       else 'reserved .invalid origin; not a publishable domain')
        box.row('Build origin', f'{preview_origin} ({origin_note})')
        box.row('Output Dir', report.get('output_dir', ''))

        section('BUILD & TECHNICAL')
        box.row('Build', f"{report['build']['status']} ({report['build']['pages_generated']} HTML pages)")
        box.row('Validation', report['validation']['status'])
        box.row('SEO / integrity', report['seo']['status'])
        box.row('Accessibility', report['accessibility']['status'])
        technical_ok = all(report.get(key, {}).get('status') == 'PASS'
                           for key in ('build', 'validation', 'seo', 'accessibility'))
        box.row('Technical result', 'PREVIEW READY' if technical_ok else 'ATTENTION REQUIRED')

        section('PUBLICATION')
        box.row('Release gate', 'LOCKED — domain and production mode required')
        box.paragraph('Before deployment: configure the real HTTPS site_url, change project_mode to "production", '
                      'review legal applicability and run the full prepublication audit.')

        legal_pages = report['legal'].get('pages', [])
        _starter_legal_section(box, legal_pages)

        optional_count = len(report.get('optional', []))
        if optional_count:
            box.row('Reusable references', f'{optional_count} unpublished source-only page(s); not build errors')

        append_items('BUILD ERRORS', report['build']['errors'])
        append_items('BUILD WARNINGS', [{'file': 'build', 'message': item} for item in report['build']['warnings']])
        append_items('TECHNICAL VALIDATION ERRORS', report['validation']['errors'])
        append_items('TECHNICAL VALIDATION WARNINGS', report['validation']['warnings'])
        append_items('SEO / SITE INTEGRITY ERRORS', report['seo']['errors'])
        append_items('ACCESSIBILITY ERRORS', report['accessibility']['errors'])
        append_items('ACCESSIBILITY VISUAL REVIEW NOTES', [{'file': 'css/site.css', 'message': item}
                                                            for item in report['accessibility']['review_notes']])
        # What the preview publishes that is not the owner's yet: base residue, provisional or wrong-size brand
        # files, sample copy. Shown in the preview so it is fixed while the site is built, not at publication.
        append_items('SITE CONTENT TASKS', report['content']['findings'], include_action=True)
        # Drafts that stay unpublished are not tasks of a local preview; anything the preview publishes is.
        draft_files = {page['file'] for page in legal_pages if not page['published']}
        append_items('LEGAL REVIEW TASKS', [item for item in report['legal'].get('findings', [])
                                            if item.get('file') not in draft_files], include_action=True)
        if exit_code is None:
            exit_code = readiness_exit_code(report)
        box.hr()
        box.paragraph(f'Exit code: {exit_code}')
        box.empty()
        box.centered('LEGIBLE PREVIEW READY — PUBLICATION PENDING' if technical_ok
                     else 'LEGIBLE PREVIEW NEEDS ATTENTION')
        box.empty()
        box.bottom()
        return output.getvalue()

    box.top()
    box.empty()
    box.centered(REPORT_BANNER)
    box.empty()
    box.section('LEGIBLE PROJECT READINESS')
    box.paragraph(f"Project: {report['project']['name']}")
    box.paragraph(f"Generated: {report['generated_at']}")
    box.paragraph(f"Overall status: {report['status']}")
    if report.get('output_dir'):
        box.row('Output Dir', report['output_dir'])

    section('BUILD & TECHNICAL')
    box.row('Build', f"{report['build']['status']} ({report['build']['pages_generated']} HTML pages)")
    box.row('Validation', report['validation']['status'])
    box.row('SEO / integrity', report['seo']['status'])
    box.row('Accessibility', report['accessibility']['status'])

    section('PUBLICATION & PROJECT CONTENT')
    box.row('Publication audit', report['publication']['status'])
    box.row('Identity', report['identity']['status'])
    box.row('Commercial', report['commercial']['status'])
    box.row('Public content', report['content']['status'])

    section('LEGAL REVIEW')
    box.row('Review status', report['legal']['status'])
    availability = str(report['legal']['identity_availability']).upper()
    box.row('Legal data', availability)
    box.paragraph('(Availability only; not a legal requirement assessment.)', indent=4)
    if report['legal']['pages']:
        box.centered('LEGAL PAGES')
        for page in report['legal']['pages']:
            publication = 'PUBLIC' if page['published'] else 'EXCLUDED' if page['exists'] else 'MISSING'
            box.lines([(page['label'], f'{publication}; review={page["review"]}')])
    counts = report['publication']['counts']
    box.row('Publication tasks', f"{counts['blocking']} blocking, {counts['conditional']} conditional, "
                                  f"{counts['optional']} optional")

    append_items('BUILD ERRORS', report['build']['errors'])
    append_items('BUILD WARNINGS', [{'file': 'build', 'message': item} for item in report['build']['warnings']])
    append_items('TECHNICAL VALIDATION ERRORS', report['validation']['errors'])
    append_items('TECHNICAL VALIDATION WARNINGS', report['validation']['warnings'])
    append_items('SEO / SITE INTEGRITY ERRORS', report['seo']['errors'])
    append_items('ACCESSIBILITY ERRORS', report['accessibility']['errors'])
    append_items('ACCESSIBILITY VISUAL REVIEW NOTES', [{'file': 'css/site.css', 'message': item}
                                                        for item in report['accessibility']['review_notes']])
    append_items('IDENTITY / CONFIGURATION TASKS', report['identity']['findings'], include_action=True)
    append_items('COMMERCIAL / CONVERSION TASKS', report['commercial']['findings'], include_action=True)
    append_items('PUBLIC CONTENT TASKS', report['content']['findings'], include_action=True)
    append_items('LEGAL REVIEW TASKS', report['legal']['findings'], include_action=True)
    append_items('OPTIONAL SOURCE-ONLY RESOURCES', report['optional'], include_action=True)
    if report['legal']['integrations']:
        append_items('DETECTED SOURCE INTEGRATIONS', [
            {'file': ', '.join(item['files']),
             'message': f"{item['label']} — confirm purpose, data flow, provider and disclosure."}
            for item in report['legal']['integrations']
        ])
    elif report['legal']['status'] != 'FAIL':
        section('SOURCE INTEGRATIONS')
        box.paragraph('No tracked source indicators detected. This does not prove that no server-side or runtime services exist.')
    if report['limitations']:
        section('LIMITATIONS')
        for item in report['limitations']:
            box.lines([('Scope', item)])
    if exit_code is None:
        exit_code = readiness_exit_code(report)
    if allow_not_ready and report['status'] == 'NOT READY' and exit_code == 0:
        section('LOCAL DEVELOPMENT NOTE')
        box.paragraph('Continuing because build and technical checks passed. Publication blockers remain; this is not approval to publish.')

    box.hr()
    box.paragraph(f'Exit code: {exit_code}')
    box.empty()
    box.centered('PUBLICATION NOT READY' if report['status'] == 'NOT READY'
                 else 'READY WITH REVIEW' if report['status'] == 'READY WITH REVIEW'
                 else 'PROJECT READY')
    box.empty()
    box.bottom()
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
