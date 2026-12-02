"""Collect an attributable, time-stamped snapshot of California fire/environment services.

No API requests happen when users open the offline EmberScope dashboard.
Failures remain explicit; empty results are never silently treated as 'no fires'.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from src.fire_data.fire_sources import fetch_firms, fetch_calfire_history
from src.environment.landfire_overlay import landfire_feed  # EmberScope LANDFIRE/AirNow feature patch
from src.environment.airnow_observations import airnow_feed

CA_BOUNDS = (-125.0, 32.0, -113.5, 42.1)  # approximate search envelope, NOT CA state boundary
NIFC_INCIDENTS = "https://services5.arcgis.com/b7cJ4YYc9GM63RSz/arcgis/rest/services/USA_Active_Wildfires___Current_Incidents/FeatureServer/1"
NIFC_PERIMETERS = "https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/WFIGS_Interagency_Perimeters_Current/FeatureServer/0"
USDM = "https://services5.arcgis.com/0OTVzJS4K09zlixn/arcgis/rest/services/USDM_current/FeatureServer/0"
USGS_EPQS = "https://epqs.nationalmap.gov/v1/json"
LANDFIRE_URL = "https://www.landfire.gov/data"
AIRNOW_DOCS = "https://docs.airnowapi.org/webservices"
SAMPLES = {"Los Angeles": (34.0522, -118.2437), "Riverside": (33.9806, -117.3755),
           "San Diego": (32.7157, -117.1611), "Ventura": (34.2805, -119.2945),
           "San Bernardino": (34.1083, -117.2898), "Santa Ana": (33.7455, -117.8677)}


def read_json(url: str, max_bytes: int = 5_000_000) -> dict:
    req = Request(url, headers={"User-Agent": "EmberScope academic research/0.5", "Accept": "application/json"})
    with urlopen(req, timeout=25) as response:
        payload = response.read(max_bytes + 1)
    if len(payload) > max_bytes:
        raise ValueError("Service response exceeds safe snapshot limit")
    obj = json.loads(payload.decode("utf-8-sig"))
    if isinstance(obj, dict) and obj.get("error"):
        raise ValueError(str(obj["error"]))
    if not isinstance(obj, dict):
        raise ValueError("Expected JSON object")
    return obj


def polygon_center(geometry: dict) -> tuple[float, float] | None:
    """Approximate bounding-box center, not an ignition point or precise centroid."""
    points = []
    def walk(value):
        if isinstance(value, list):
            if len(value) >= 2 and all(isinstance(v, (int, float)) for v in value[:2]):
                points.append((value[0], value[1]))
            else:
                for child in value:
                    walk(child)
    walk(geometry.get("coordinates", []))
    if not points:
        return None
    lons, lats = zip(*points)
    return ((min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2)


def _display_geometry(geometry: dict) -> dict | None:
    """Keep actual source polygon outlines, bounded for fast dashboard rendering.

    Large rings are sampled along the source boundary. These are display-only
    generalized perimeters, not ignition points or complete official geometry.
    """
    kind = geometry.get("type")
    if kind not in ("Polygon", "MultiPolygon"):
        return None
    polygons = ([geometry.get("coordinates", [])] if kind == "Polygon"
                else geometry.get("coordinates", []))
    converted = []
    for polygon in polygons[:12]:
        if not isinstance(polygon, list):
            continue
        rings = []
        for ring in polygon[:20]:
            if not isinstance(ring, list) or len(ring) < 4:
                continue
            points = []
            for pair in ring:
                try:
                    x, y = float(pair[0]), float(pair[1])
                except (TypeError, ValueError, IndexError):
                    continue
                if -180 <= x <= 180 and -90 <= y <= 90:
                    points.append([round(x, 5), round(y, 5)])
            if len(points) < 4:
                continue
            if points[0] != points[-1]:
                points.append(points[0])
            if len(points) > 601:
                n = len(points) - 1
                keep = [points[(i * n) // 599] for i in range(600)]
                points = keep + [keep[0]]
            if len({tuple(p) for p in points}) >= 3:
                rings.append(points)
        if rings:
            converted.append(rings)
    if not converted:
        return None
    if kind == "Polygon":
        return {"type": kind, "coordinates": converted[0]}
    return {"type": kind, "coordinates": converted}


def feature_points(obj: dict, source: str, limit: int = 150) -> list[dict]:
    if obj.get("type") != "FeatureCollection" or not isinstance(obj.get("features"), list):
        raise ValueError("Expected GeoJSON FeatureCollection")
    results = []
    for feature in obj["features"][:limit]:
        geometry = feature.get("geometry") or {}
        kind = geometry.get("type")
        if kind == "Point":
            coords = geometry.get("coordinates") or []
            pos = coords[:2] if len(coords) >= 2 else None
        elif kind in ("Polygon", "MultiPolygon"):
            pos = polygon_center(geometry)
        else:
            continue
        if not pos:
            continue
        try:
            lon, lat = float(pos[0]), float(pos[1])
        except (TypeError, ValueError):
            continue
        if not (CA_BOUNDS[0] <= lon <= CA_BOUNDS[2] and CA_BOUNDS[1] <= lat <= CA_BOUNDS[3]):
            continue
        props = feature.get("properties") or {}
        title = next((str(props[k]) for k in ("attr_IncidentName", "IncidentName", "poly_IncidentName", "FIRE_NAME", "FireName", "Name") if props.get(k)), "Unnamed record")
        record = {"longitude": lon, "latitude": lat, "title": title[:100],
                  "geometry": "approximate polygon center" if kind != "Point" else "incident point",
                  "source": source}
        if kind in ("Polygon", "MultiPolygon"):
            geometry_geojson = _display_geometry(geometry)
            if geometry_geojson:
                record["shape"] = geometry_geojson
        results.append(record)
    return results


def query_arcgis(url: str, limit: int = 150) -> list[dict]:
    w, s, e, n = CA_BOUNDS
    params = {"where": "1=1", "geometry": f"{w},{s},{e},{n}", "geometryType": "esriGeometryEnvelope",
              "inSR": "4326", "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "outSR": "4326",
              "returnGeometry": "true", "resultRecordCount": str(limit), "f": "geojson"}
    return feature_points(read_json(url + "/query?" + urlencode(params)), url, limit)


def query_usdm(lat: float, lon: float) -> str:
    params = {"where": "1=1", "geometry": json.dumps({"x": lon, "y": lat, "spatialReference": {"wkid": 4326}}),
              "geometryType": "esriGeometryPoint", "inSR": "4326", "spatialRel": "esriSpatialRelIntersects",
              "outFields": "DM", "returnGeometry": "false", "f": "json"}
    obj = read_json(USDM + "/query?" + urlencode(params))
    features = obj.get("features")
    if not isinstance(features, list):
        raise ValueError("USDM service returned no features field")
    if not features:
        return "Outside classified drought polygons (not a missing feed)"
    value = (features[0].get("attributes") or {}).get("DM")
    return str(value) if value is not None else "Unknown drought category"


def query_elevation(lat: float, lon: float) -> float | None:
    params = {"x": lon, "y": lat, "units": "Meters", "wkid": 4326, "includeDate": "false"}
    obj = read_json(USGS_EPQS + "?" + urlencode(params))
    value = obj.get("value")
    try:
        elevation = float(value)
    except (TypeError, ValueError):
        return None
    if -1000 < elevation < 9000:
        return round(elevation, 1)
    return None


def outcome(status: str, detail: str, features: list | None = None, values: dict | None = None) -> dict:
    return {"status": status, "detail": detail[:250], "features": features or [], "values": values or {}}


def collect_snapshot(points: dict = SAMPLES) -> dict:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    feeds = {}

    for name, url, limit in (("NIFC incidents (IRWIN)", NIFC_INCIDENTS, 350),
                             ("NIFC current perimeters", NIFC_PERIMETERS, 75)):
        try:
            data = query_arcgis(url, limit)
            feeds[name] = outcome("ok", f"{len(data)} records returned in approximate California envelope; service may truncate", data)
        except Exception as exc:
            feeds[name] = outcome("unavailable", f"Request failed: {type(exc).__name__}: {exc}")

    try:
        data = fetch_calfire_history()
        records = feature_points({"type": "FeatureCollection", "features": data.get("features", [])}, "CAL FIRE historical", 150)
        feeds["CAL FIRE historical perimeters"] = outcome("ok", "Historical polygon previews, capped at 150; not active fires", records)
    except Exception as exc:
        feeds["CAL FIRE historical perimeters"] = outcome("unavailable", f"Request failed: {type(exc).__name__}: {exc}")

    if os.getenv("NASA_FIRMS_MAP_KEY", "").strip():
        try:
            raw = fetch_firms()
            records = []
            for f in raw.get("features", []):
                lon, lat = f["geometry"]["coordinates"][:2]
                props = f.get("properties", {})
                records.append({"longitude": float(lon), "latitude": float(lat),
                                "title": f"Satellite detection {props.get('acq_date', '')} {props.get('acq_time', '')}",
                                "geometry": "satellite thermal anomaly", "source": "NASA FIRMS"})
            feeds["NASA FIRMS"] = outcome("ok", f"{len(records)} satellite thermal anomalies; NOT verified incidents", records)
        except Exception as exc:
            # Do not persist FIRMS MAP_KEY in a network exception or dashboard.
            message = str(exc)
            map_key = os.getenv("NASA_FIRMS_MAP_KEY", "").strip()
            if map_key:
                message = message.replace(map_key, "[REDACTED]")
            feeds["NASA FIRMS"] = outcome("unavailable", f"Request failed: {type(exc).__name__}: {message}")
    else:
        feeds["NASA FIRMS"] = outcome("needs_key", "Set NASA_FIRMS_MAP_KEY before collecting")

    for name, query in (("U.S. Drought Monitor", query_usdm), ("USGS 3DEP elevation", query_elevation)):
        values = {}
        errors = []
        for site, (lat, lon) in points.items():
            try:
                value = query(lat, lon)
                if value is None:
                    raise ValueError("API returned no usable value")
                values[site] = value
            except Exception as exc:
                errors.append(f"{site}: {type(exc).__name__}")
        status = "ok" if len(values) == len(points) else ("partial" if values else "unavailable")
        feeds[name] = outcome(status, f"{len(values)}/{len(points)} sampled reference locations; " + ", ".join(errors[:3]), values=values)

    # LANDFIRE is a versioned raster product, not a lightweight current observation API.
    feeds["LANDFIRE vegetation & fuels"] = landfire_feed(Path(__file__).resolve().parents[2] / "live/california_sources/environment/landfire")
    # September 2026 AirNow service revisions require credentials and reviewed parameters.
    feeds["AirNow air quality"] = airnow_feed(points)

    return {"schema_version": 1, "retrieved_utc": now, "scope": "California approximate bounding rectangle",
            "feeds": feeds, "references": {"LANDFIRE": LANDFIRE_URL, "AirNow": AIRNOW_DOCS}}


def save_snapshot(path: Path, snapshot: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temp.replace(path)
