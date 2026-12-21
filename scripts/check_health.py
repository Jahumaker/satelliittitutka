"""Small deterministic health report. Never contacts CelesTrak or runs orbital math."""
import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TARGETS = (59103, 68762)
ROOT = Path(__file__).resolve().parent.parent


def timestamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)  # CelesTrak EPOCH is UTC.
    return result


def make_manifest(root=ROOT):
    data = json.loads((root / 'data/orbits.json').read_text())
    source = json.loads((root / 'data/update-status.json').read_text())
    targets = {}
    for item in data['satellites']:
        omm = item['omm']
        identifier = int(omm['NORAD_CAT_ID'])
        if identifier in TARGETS:
            targets[str(identifier)] = {'name': omm['OBJECT_NAME'], 'epoch': omm['EPOCH']}
    return {'schema_version': 1, 'build_run_id': os.environ.get('GITHUB_RUN_ID'),
            'built_at': datetime.now(timezone.utc).isoformat(),
            'data_downloaded_at': data['generatedAt'], 'satellite_count': len(data['satellites']),
            'source_checked_at': source.get('checkedAt'), 'source_status': source.get('status'),
            'source_error': source.get('error'), 'targets': targets}


def assess(manifest, now=None, expected_run=None, latest=None):
    now = now or datetime.now(timezone.utc)
    issues = []
    report = {'schema_version': 1, 'checked_at': now.isoformat(),
              'scope': 'Published data and GitHub update pipeline; not browser execution or CAS hardware.',
              'issues': issues}

    def issue(code, detail, severity='error'):
        issues.append({'code': code, 'severity': severity, 'detail': detail})

    def age(value, label, warning, maximum):
        try:
            hours = (now - timestamp(value)).total_seconds() / 3600
            if hours < -0.1:
                raise ValueError('timestamp is in the future')
            if hours > maximum:
                issue(label, f'{hours:.1f} hours old (limit {maximum}).')
            elif hours > warning:
                issue(label, f'{hours:.1f} hours old (target {warning}).', 'warning')
            return round(hours, 2)
        except (ValueError, TypeError, AttributeError):
            issue(label, 'Missing or invalid UTC timestamp.')
            return None

    if manifest.get('schema_version') != 1:
        issue('manifest_schema', 'Unknown publication manifest schema.')
    report['publication_run_id'] = manifest.get('build_run_id')
    if not manifest.get('build_run_id'):
        issue('publication_id', 'Publication run identifier missing.')
    if expected_run and str(manifest.get('build_run_id')) != str(expected_run):
        issue('publication_mismatch', 'Public manifest is not from the expected update run.')
    for field, warning, maximum in [('data_downloaded_at', 8, 24), ('source_checked_at', 8, 24)]:
        report[field] = manifest.get(field)
        report[field + '_age_hours'] = age(manifest.get(field), field, warning, maximum)
    count = manifest.get('satellite_count')
    report['satellite_count'] = count
    if not isinstance(count, int) or count <= 0:
        issue('catalogue_empty', 'Published catalogue has no valid satellite count.')
    report['source_status'] = manifest.get('source_status')
    if manifest.get('source_status') not in ('updated', 'unchanged'):
        issue('source_error', str(manifest.get('source_error') or manifest.get('source_status') or 'Unknown source state.')[:300])
    report['targets'] = {}
    for identifier in TARGETS:
        item = manifest.get('targets', {}).get(str(identifier))
        if not isinstance(item, dict):
            issue('target_missing', str(identifier))
        else:
            report['targets'][str(identifier)] = {**item, 'epoch_age_hours': age(item.get('epoch'), 'target_epoch_' + str(identifier), 24, 48)}
    if latest:
        report['latest_update'] = latest
        if latest.get('status') == 'completed':
            if latest.get('conclusion') != 'success':
                issue('update_run_failed', 'Latest update/publication run did not succeed. See latest_update.url.')
            elif str(latest.get('id')) != str(manifest.get('build_run_id')):
                issue('publication_behind', 'Public manifest does not match latest successful update run.')
    report['status'] = 'error' if any(i['severity'] == 'error' for i in issues) else ('warning' if issues else 'ok')
    return report


def read_public(url):
    # Only the small manifest from our own Pages site. One request, no source fetch or retries.
    request = urllib.request.Request(url, headers={'Cache-Control': 'no-cache', 'User-Agent': 'SatelliteRadarHealth/1.0'})
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError('Publication manifest exceeds size limit')
        return json.loads(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-manifest', action='store_true')
    parser.add_argument('--public-url', default='https://jahumaker.github.io/satelliittitutka/data/health-manifest.json')
    parser.add_argument('--expected-run')
    parser.add_argument('--latest-run')
    parser.add_argument('--report', default='data/health.json')
    args = parser.parse_args()
    if args.build_manifest:
        (ROOT / 'data/health-manifest.json').write_text(json.dumps(make_manifest(), separators=(',', ':')) + '\n')
        return 0
    latest = json.loads(Path(args.latest_run).read_text()) if args.latest_run else None
    try:
        report = assess(read_public(args.public_url + '?health=' + str(os.environ.get('GITHUB_RUN_ID', 'manual'))),
                        expected_run=args.expected_run, latest=latest)
    except Exception as exc:
        report = {'schema_version': 1, 'checked_at': datetime.now(timezone.utc).isoformat(), 'status': 'error',
                  'issues': [{'code': 'public_check_failed', 'severity': 'error', 'detail': str(exc)[:300]}]}
    path = Path(args.report)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a') as out:
            out.write('## Satellite radar health: ' + report['status'] + '\n\n```json\n' + json.dumps(report, ensure_ascii=False, indent=2) + '\n```\n')
    return 0 if report['status'] == 'ok' else 1


if __name__ == '__main__':
    sys.exit(main())
