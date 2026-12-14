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
import sys
from pathlib import Path

import build as build_engine
import check_site
import legal_review
from common import BuildError, load_site_config, resolve_site_url


def _status(failed=False, needs_review=False):
    if failed:
        return 'FAIL'
    if needs_review:
        return 'REVIEW'
    return 'PASS'


def _as_items(items):
    return [{'file': str(file), 'message': str(message)} for file, message, *_rest in items]


def _extract_build_warnings(output):
    """Extract warning rows from the existing human-readable build report."""
    warnings = []
    in_warnings = False
    for line in output.splitlines():
        if 'Warnings' in line and ('⚠' in line or 'Warnings (' in line):
            in_warnings = True
            continue
        if in_warnings and '╠' in line:
            break
        if in_warnings and '║' in line:
            value = line.split('║', 1)[1].rsplit('║', 1)[0].strip()
            if value and not value.startswith(('Branch', 'Commit', 'Status')):
                warnings.append(value)
    return warnings


def _build_failure_details(output, error=None):
    lines = [line.strip(' ║') for line in output.splitlines()
             if line.strip() and ('✗' in line or 'error' in line.lower() or 'failed' in line.lower())]
    if error:
        lines.insert(0, str(error))
    return list(dict.fromkeys(lines))[:12]


def _prelaunch_groups(findings):
    grouped = {'identity': [], 'commercial': [], 'content': [], 'legal': [], 'optional': []}
    for finding in findings:
        file, message, _action = finding[:3]
        severity = check_site._prelaunch_severity(finding)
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
    actions = []
    for page in inventory['pages']:
        review = page['review']
        if review in ('pending', 'not recorded', 'missing page') or review.startswith('invalid status:'):
            actions.append({
                'file': page['file'],
                'message': f"{page['label']}: legal applicability/content review is {review}.",
                'action': 'Complete and review the page if applicable, or record legal_review: not-applicable and keep it unpublished.',
            })
    if inventory['integrations']:
        privacy_cookie = {page['slug']: page for page in inventory['pages']
                          if page['slug'] in ('privacy-policy', 'cookie-policy')}
        reviewed = all(privacy_cookie.get(slug, {}).get('review') in ('owner-reviewed', 'professional-reviewed')
                       for slug in ('privacy-policy', 'cookie-policy'))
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
        'project': {'name': 'Unknown project', 'site_url': None},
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
        report['project']['site_url'] = resolve_site_url(config, site_url_override)
    except (BuildError, OSError, ValueError) as exc:
        report['build']['status'] = 'FAIL'
        report['build']['errors'].append(str(exc))

    build_output = io.StringIO()
    build_error_output = io.StringIO()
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
                )
            captured = build_output.getvalue() + '\n' + build_error_output.getvalue()
            report['_build_report_output'] = captured
            if build_ok:
                report['build']['status'] = 'PASS'
                report['build']['pages_generated'] = len(list(out.rglob('*.html'))) if out.is_dir() else 0
                report['build']['warnings'] = _extract_build_warnings(captured)
            else:
                report['build']['status'] = 'FAIL'
                report['build']['errors'] = _build_failure_details(captured) or ['Build did not complete successfully.']
        except (BuildError, OSError, ValueError, RuntimeError) as exc:
            report['_build_report_output'] = build_output.getvalue() + '\n' + build_error_output.getvalue()
            report['build']['status'] = 'FAIL'
            report['build']['errors'] = _build_failure_details(
                report['_build_report_output'], error=exc)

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
            prelaunch = check_site.prelaunch_summary(findings)
            report['publication']['status'] = prelaunch['status']
            report['publication']['counts'] = prelaunch['counts']
            report['publication']['findings'] = [
                {'file': item[0], 'message': item[1], 'action': item[2],
                 'severity': check_site._prelaunch_severity(item)}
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

def format_readiness_report(report, exit_code=None, allow_not_ready=False):
    """Render the unified report in a readable terminal format."""
    lines = [
        'LEGIBLE PROJECT READINESS',
        f"Project: {report['project']['name']}",
        f"Generated: {report['generated_at']}",
        f"Overall status: {report['status']}",
        '',
        'BUILD & TECHNICAL',
        f"  Build: {report['build']['status']} ({report['build']['pages_generated']} HTML pages)",
        f"  Generated-output validation: {report['validation']['status']}",
        f"  SEO and site integrity: {report['seo']['status']}",
        f"  Accessibility: {report['accessibility']['status']}",
        '',
        'PUBLICATION & PROJECT CONTENT',
        f"  Publication audit: {report['publication']['status']}",
        f"  Identity/configuration: {report['identity']['status']}",
        f"  Commercial conversion: {report['commercial']['status']}",
        f"  Public content: {report['content']['status']}",
        '',
        'LEGAL REVIEW',
        f"  Review status: {report['legal']['status']}",
        f"  Legal information availability: {str(report['legal']['identity_availability']).upper()} "
        '(availability only; not a legal requirement assessment)',
    ]
    for page in report['legal']['pages']:
        publication = 'PUBLIC' if page['published'] else 'EXCLUDED' if page['exists'] else 'MISSING'
        lines.append(f"  - {page['label']}: {publication}; review={page['review']}")
    counts = report['publication']['counts']
    lines.append(f"  Publication tasks: {counts['blocking']} blocking, {counts['conditional']} conditional, "
                 f"{counts['optional']} optional")

    def append_items(title, items, include_action=False):
        if not items:
            return
        lines.extend(['', title])
        for item in items:
            file = item.get('file', 'project')
            message = item.get('message', '')
            lines.append(f'  - {file}: {message}')
            if include_action and item.get('action'):
                lines.append(f"      → {item['action']}")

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
        lines.extend(['', 'SOURCE INTEGRATIONS',
                      '  No tracked source indicators detected. This does not prove that no server-side or runtime services exist.'])
    if report['limitations']:
        lines.extend(['', 'LIMITATIONS'] + [f'  - {item}' for item in report['limitations']])
    if exit_code is None:
        exit_code = readiness_exit_code(report)
    if allow_not_ready and report['status'] == 'NOT READY' and exit_code == 0:
        lines.extend(['', 'LOCAL DEVELOPMENT NOTE',
                      '  Continuing because build and technical checks passed. Publication blockers remain; this is not approval to publish.'])
    lines.extend(['', f'Exit code: {exit_code}'])
    return '\n'.join(lines) + '\n'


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
