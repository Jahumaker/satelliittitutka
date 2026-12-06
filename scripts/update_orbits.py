"""Fetch once per group. Retry transient failures only after a six-hour cooldown.
Only Python standard library. Run from the repository root.
"""
import json, os, sys, urllib.request, urllib.error, re, html, csv, io, gzip, socket, ssl
from pathlib import Path
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
PAUSE = DATA / 'update-blocked.json'
TARGET = DATA / 'orbits.json'
GROUPS = ['active']
CHECK = DATA / 'source-check.json'
STATUS = DATA / 'update-status.json'
COOLDOWN = 6 * 3600
DIRECTORY = 'https://celestrak.org/NORAD/elements/jsonDir.php'

def fetch_text(opener, url):
    request = urllib.request.Request(url, headers={
        'User-Agent': 'NewsroomSatelliteRadar/1.1',
        'Accept': 'application/json, text/csv', 'Accept-Encoding': 'gzip'})
    with opener.open(request, timeout=60) as response:
        if response.status != 200:
            raise RuntimeError(f'HTTP {response.status}')
        body = response.read()
        if response.headers.get('Content-Encoding', '').lower() == 'gzip':
            body = gzip.decompress(body)
        return body.decode('utf-8-sig')

def write_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, separators=(',', ':')), encoding='utf-8')
    temp.replace(path)

def csv_rows(text):
    integers = {'NORAD_CAT_ID', 'EPHEMERIS_TYPE', 'ELEMENT_SET_NO', 'REV_AT_EPOCH'}
    numbers = {'MEAN_MOTION', 'ECCENTRICITY', 'INCLINATION', 'RA_OF_ASC_NODE',
               'ARG_OF_PERICENTER', 'MEAN_ANOMALY', 'BSTAR', 'MEAN_MOTION_DOT', 'MEAN_MOTION_DDOT'}
    rows = list(csv.DictReader(io.StringIO(text)))
    for row in rows:
        for key in integers | numbers:
            if key in row:
                row[key] = int(row[key]) if key in integers else float(row[key])
    return rows


def classify(omm, previous):
    identifier = int(omm['NORAD_CAT_ID'])
    name = omm['OBJECT_NAME'].upper()
    if identifier in (25544, 48274):
        return 'stations'
    if name.startswith('STARLINK'):
        return 'starlink'
    # Retain source-derived categories from the earlier six-group catalogue.
    # Unclassified entries are explicitly labelled "other active", not guessed.
    return previous.get(identifier, 'active')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def now():
    return datetime.now(timezone.utc).isoformat()

def transient_error(exc):
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code == 408 or 500 <= exc.code <= 599
    if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, ssl.SSLError):
        return False
    return isinstance(exc, (TimeoutError, socket.timeout, ConnectionError, urllib.error.URLError))

def record_status(**fields):
    previous = json.loads(STATUS.read_text()) if STATUS.exists() else {}
    previous.update(fields)
    write_json(STATUS, previous)

def http_details(exc):
    if not isinstance(exc, urllib.error.HTTPError):
        return {}
    # One response only: retain the provider's explanation, never retry or follow redirects.
    details = {'httpStatus': exc.code}
    details['responseHeaders'] = {
        key: exc.headers.get(key) for key in ('Content-Type', 'Retry-After', 'Location', 'Server')
        if exc.headers and exc.headers.get(key)
    }
    try:
        body = exc.read(16384).decode('utf-8', errors='replace')
        body = re.sub(r'<(script|style)\b[^>]*>.*?</\1>', '', body, flags=re.I | re.S)
        details['responseExplanation'] = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', body))).strip()[:6000]
    except Exception:
        details['responseExplanation'] = 'Could not read the error response body.'
    return details

def main():
    DATA.mkdir(exist_ok=True)
    resume = os.environ.get('RESUME_SOURCE', 'false').lower() == 'true'
    if PAUSE.exists():
        pause = json.loads(PAUSE.read_text())
        # Never automatically reinterpret legacy or provider-policy blocks.
        if pause.get('kind') == 'transient':
            if datetime.now(timezone.utc) < datetime.fromisoformat(pause['retryNotBefore']):
                print('Transient source cooldown active; no request.', file=sys.stderr)
                return 1
        elif not resume:
            print('Source requests paused. Inspect data/update-blocked.json before manual resume.', file=sys.stderr)
            return 1
    # Do not request the source again less than two hours after a successful fetch.
    previous = {}
    old = {}
    if TARGET.exists():
        old = json.loads(TARGET.read_text())
        previous = {int(item['omm']['NORAD_CAT_ID']): item['group'] for item in old['satellites']}
        elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(old['generatedAt'].replace('Z', '+00:00'))).total_seconds()
        if elapsed < 7200 and old.get('groups') == GROUPS:
            print('Previous data is less than two hours old; no source request.')
            return 0
    opener = urllib.request.build_opener(NoRedirect)
    satellites, seen, counts = [], set(), {}
    url = DIRECTORY
    attempted = now()
    try:
        # The directory is the provider-recommended way to detect new GP data.
        # Persist check times so repeated manual runs cannot poll it within an hour.
        if CHECK.exists():
            last = json.loads(CHECK.read_text())
            elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(last.get('attemptedAt', last.get('checkedAt')))).total_seconds()
            if elapsed < 3600:
                print('Directory checked less than one hour ago; no source request.')
                return 0
        attempted = now()
        write_json(CHECK, {'attemptedAt': attempted})
        record_status(lastAttemptAt=attempted, status='checking')
        listing = json.loads(fetch_text(opener, DIRECTORY))
        entries = [row for row in listing if row.get('FILE_NAME') == 'gp-data.csv']
        if len(entries) != 1:
            raise ValueError('Expected one gp-data.csv directory entry')
        source_updated = datetime.strptime(entries[0]['FILE_MTIME'], '%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=timezone.utc)
        write_json(CHECK, {'attemptedAt': attempted, 'checkedAt': now()})
        if old.get('sourceUpdatedAt') and source_updated <= datetime.fromisoformat(old['sourceUpdatedAt']):
            print('Provider GP data unchanged; no catalogue download. Keeping original data timestamp.')
            PAUSE.unlink(missing_ok=True)
            record_status(checkedAt=now(), status='unchanged', downloadedAt=old['generatedAt'], error=None, retryNotBefore=None)
            return 0
        for group in GROUPS:
            url = f'https://celestrak.org/NORAD/elements/gp.php?GROUP={group}&FORMAT=csv'
            rows = csv_rows(fetch_text(opener, url))
            if not isinstance(rows, list) or not rows:
                raise ValueError('Expected a nonempty OMM array')
            for omm in rows:
                required = ['OBJECT_NAME', 'NORAD_CAT_ID', 'EPOCH', 'MEAN_MOTION', 'ECCENTRICITY', 'INCLINATION', 'RA_OF_ASC_NODE', 'ARG_OF_PERICENTER', 'MEAN_ANOMALY', 'BSTAR']
                if not all(k in omm for k in required):
                    raise ValueError('Missing required OMM fields')
                identifier = int(omm['NORAD_CAT_ID'])
                name = omm['OBJECT_NAME']
                if ' DEB' in name or ' R/B' in name or identifier in seen:
                    continue
                seen.add(identifier)
                category = classify(omm, previous)
                satellites.append({'group': category, 'omm': omm})
                counts[category] = counts.get(category, 0) + 1
        result = {'generatedAt': now(), 'source': 'CelesTrak GP / CSV', 'sourceUpdatedAt': source_updated.isoformat(), 'groups': GROUPS, 'counts': counts, 'satellites': satellites}
        temp = TARGET.with_suffix('.tmp')
        temp.write_text(json.dumps(result, separators=(',', ':')), encoding='utf-8')
        temp.replace(TARGET)
        PAUSE.unlink(missing_ok=True)
        record_status(checkedAt=now(), status='updated', downloadedAt=result['generatedAt'], error=None, retryNotBefore=None)
        print(f'Updated {len(satellites)} satellites: {counts}')
        return 0
    except Exception as exc:
        transient = transient_error(exc)
        retry_at = (datetime.now(timezone.utc) + timedelta(seconds=COOLDOWN)).isoformat() if transient else None
        error = {'blockedAt': now(), 'kind': 'transient' if transient else 'blocked', 'retryNotBefore': retry_at, 'url': url, 'error': str(exc), 'action': 'Retry on a later scheduled run after six hours; no immediate retries.' if transient else 'Investigate before manually resuming. No automatic source retries.'}
        error.update(http_details(exc))
        write_json(PAUSE, error)
        record_status(lastAttemptAt=attempted, status='transient_error' if transient else 'blocked', error=str(exc), retryNotBefore=retry_at)
        print(json.dumps(error), file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
