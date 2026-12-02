"""AirNow current reporting-area AQI snapshots (post-September-2026 service).

The API returns reporting-area values, NOT point-monitor data for sampled coordinates.
Keys only live in AIRNOW_API_KEY environment variable, never in saved snapshots/HTML.
"""
from __future__ import annotations

import json
import os
from html import escape
from urllib.parse import urlencode
from urllib.request import Request, urlopen

AIRNOW_CURRENT = 'https://www.airnowapi.org/aq/observation/current/ziplatlong/'


def _safe_error(error: BaseException, key: str) -> str:
    message = f'{type(error).__name__}: {error}'
    return message.replace(key, '[REDACTED]')[:180] if key else message[:180]


def get_current_response(lat: float, lon: float, key: str) -> list[dict]:
    if not (31.0 <= lat <= 43.0 and -126.0 <= lon <= -113.0):
        raise ValueError('Sampling location outside supported California envelope')
    url = AIRNOW_CURRENT + '?' + urlencode({
        'latitude': f'{lat:.5f}', 'longitude': f'{lon:.5f}', 'distance': '25',
        'format': 'application/json', 'API_KEY': key})
    req = Request(url, headers={'User-Agent': 'EmberScope/0.6 (academic air quality snapshots)',
                                'Accept': 'application/json'})
    with urlopen(req, timeout=16) as response:
        raw = response.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError('AirNow response exceeds snapshot safety limit')
    obj = json.loads(raw.decode('utf-8-sig'))
    if isinstance(obj, dict):
        if obj.get('WebServiceError') or obj.get('error'):
            raise ValueError('AirNow returned a service error')
        # Do not silently assume an undocumented response structure.
        raise ValueError('Unexpected AirNow response object (expected list)')
    if not isinstance(obj, list):
        raise ValueError('Unexpected AirNow response type')
    return obj[:12]


def parse_observations(records: list) -> list[dict]:
    result = []
    for item in records:
        if not isinstance(item, dict):
            continue
        param = item.get('parameterName') or item.get('ParameterName') or item.get('parameter')
        value = item.get('nowcastAQI')
        if value is None:
            value = item.get('AQI', item.get('aqi'))
        try:
            aqi = int(round(float(value)))
        except (ValueError, TypeError):
            continue
        if aqi < 0 or aqi > 1000 or not param:
            continue
        category = item.get('aqiCategoryName') or item.get('categoryName') or item.get('Category') or ''
        if isinstance(category, dict):
            category = category.get('Name') or category.get('name') or ''
        date = item.get('dateObserved') or item.get('DateObserved') or item.get('observationDate') or ''
        hour = item.get('hourObserved') or item.get('HourObserved') or item.get('observationHour')
        reporting = item.get('reportingArea') or item.get('ReportingArea') or ''
        record = {'pollutant': str(param)[:24], 'aqi': aqi, 'category': str(category)[:60],
                  'date': str(date)[:40], 'reporting_area': str(reporting)[:100]}
        if hour is not None:
            record['hour'] = str(hour)[:15]
        result.append(record)
    return result


def airnow_feed(points: dict[str, tuple[float, float]]) -> dict:
    key = os.getenv('AIRNOW_API_KEY', '').strip()
    if not key:
        return {'status': 'needs_key',
                'detail': 'Register at docs.airnowapi.org; set AIRNOW_API_KEY in PowerShell before collection.',
                'features': [], 'values': {}}
    samples = {}
    errors = []
    for site, (lat, lon) in list(points.items())[:6]:
        try:
            records = parse_observations(get_current_response(lat, lon, key))
            if records:
                samples[site] = records
            else:
                errors.append(f'{site}: no reported AQI returned')
        except Exception as exc:
            errors.append(f'{site}: {_safe_error(exc, key)}')
    status = 'ok' if len(samples) == min(len(points), 6) else ('partial' if samples else 'unavailable')
    detail = f'{len(samples)}/{min(len(points),6)} reference areas have reported AQI; ' + '; '.join(errors[:2])
    return {'status': status, 'detail': detail[:250], 'features': [], 'values': samples}


def airnow_panel(feeds: dict) -> str:
    feed = feeds.get('AirNow air quality', {})
    vals = feed.get('values', {})
    if not isinstance(vals, dict) or not vals:
        return ('<article class="card wide"><h2>AirNow reporting-area AQI</h2>'
                '<p class="small">No current AirNow observations in the saved snapshot. '
                'A missing feed is not a clean-air reading. '
                'Requires a separate AirNow key; regional AQI values are not individual station measurements.</p>'
                '</article>')
    rows=[]
    for site, observations in list(vals.items())[:6]:
        if not isinstance(observations, list):
            continue
        for r in observations[:12]:
            if not isinstance(r, dict):
                continue
            fields = [site, r.get('pollutant',''),r.get('aqi',''),r.get('category',''),
                      r.get('date',''),r.get('hour',''),r.get('reporting_area','')]
            rows.append('<tr>' + ''.join('<td>'+escape(str(v),quote=True)+'</td>' for v in fields)+'</tr>')
    if not rows:
        return '<article class="card wide"><h2>AirNow AQI</h2><p>No validated values available.</p></article>'
    return ('<article class="card wide"><h2>AirNow current reporting-area AQI</h2>'
            '<p class="small">Saved snapshot, not a live stream. Values describe the AirNow '
            'reporting area serving each reference coordinate (some locations may repeat the same area). '
            'AQI is not particulate concentration or verified wildfire smoke attribution. '
            'Observation times are from the provider; check freshness before interpretation.</p>'
            '<div class="scroll"><table><thead><tr><th>Reference city</th><th>Pollutant</th>'
            '<th>AQI</th><th>Category</th><th>Observed date</th><th>Hour</th><th>Reporting area</th>'
            '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div></article>')
