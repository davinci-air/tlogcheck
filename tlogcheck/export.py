"""Machine-readable outputs: JSON summary, GeoJSON and KML of the mission and flight tracks."""

from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from . import __version__
from .analyze import Analysis

NAV_COMMANDS = {16, 17, 18, 19, 21, 22, 82, 84, 85}


def _clean(v: Any) -> Any:
    if isinstance(v, float):
        return None if math.isnan(v) else round(v, 3)
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    return v


def to_dict(a: Analysis) -> Dict[str, Any]:
    s = a.session
    return _clean(
        {
            "tool": f"tlogcheck {__version__}",
            "file": os.path.basename(s.path),
            "start_epoch": s.start_epoch,
            "duration_s": s.duration,
            "vehicle_type": s.vehicle_type,
            "autopilot": s.autopilot,
            "verdict": a.worst,
            "stats": a.stats,
            "flights": [
                {
                    "index": f.index,
                    "armed_at_s": f.t_arm,
                    "disarmed_at_s": f.t_disarm,
                    "duration_s": f.duration,
                    "modes": f.modes,
                    "max_alt_m": f.max_alt,
                    "max_distance_m": f.max_dist,
                    "path_length_m": f.path_length,
                    "max_speed_ms": f.max_speed,
                    "waypoints_reached": [{"t_s": t, "seq": seq} for t, seq in f.waypoints],
                    "landed": f.landed,
                }
                for f in a.flights
            ],
            "findings": [
                {
                    "severity": f.severity,
                    "code": f.code,
                    "title": {"en": f.title_en, "ko": f.title_ko},
                    "detail": {"en": f.detail_en, "ko": f.detail_ko},
                    "check": {"en": f.check_en, "ko": f.check_ko},
                    "count": f.count,
                    "t_first_s": f.t_first,
                    "t_last_s": f.t_last,
                }
                for f in a.findings
            ],
            "mission": [
                {"seq": m.seq, "command": m.command_name, "lat": m.lat, "lon": m.lon, "alt": m.alt}
                for m in s.mission
            ],
        }
    )


def write_json(a: Analysis, path: str) -> str:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(to_dict(a), fh, ensure_ascii=False, indent=2)
    return path


def _mission_points(a: Analysis):
    return [m for m in a.session.mission if m.command in NAV_COMMANDS and not (m.lat == 0 and m.lon == 0)]


def to_geojson(a: Analysis) -> Dict[str, Any]:
    feats: List[Dict[str, Any]] = []
    pts = _mission_points(a)
    if len(pts) >= 2:
        feats.append(
            {
                "type": "Feature",
                "properties": {"kind": "mission", "items": len(pts)},
                "geometry": {"type": "LineString", "coordinates": [[m.lon, m.lat, m.alt] for m in pts]},
            }
        )
    for m in pts:
        feats.append(
            {
                "type": "Feature",
                "properties": {"kind": "mission_item", "seq": m.seq, "command": m.command_name, "alt": m.alt},
                "geometry": {"type": "Point", "coordinates": [m.lon, m.lat, m.alt]},
            }
        )
    for f in a.flights:
        if len(f.track) >= 2:
            feats.append(
                {
                    "type": "Feature",
                    "properties": {
                        "kind": "flight_track",
                        "flight": f.index,
                        "duration_s": round(f.duration, 1),
                        "max_alt_m": round(f.max_alt, 1),
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[p.lon, p.lat, round(p.rel_alt, 2)] for p in f.track],
                    },
                }
            )
    return {"type": "FeatureCollection", "features": feats}


def write_geojson(a: Analysis, path: str) -> str:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(to_geojson(a), fh, indent=1)
    return path


def to_kml(a: Analysis) -> str:
    name = escape(os.path.basename(a.session.path))
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
        f"<name>{name}</name>",
        '<Style id="mission"><LineStyle><color>ff00a5ff</color><width>3</width></LineStyle></Style>',
        '<Style id="track"><LineStyle><color>ffff7f00</color><width>2</width></LineStyle></Style>',
    ]
    pts = _mission_points(a)
    if len(pts) >= 2:
        coords = " ".join(f"{m.lon},{m.lat},{m.alt}" for m in pts)
        parts.append(
            "<Placemark><name>Mission</name><styleUrl>#mission</styleUrl>"
            f"<LineString><altitudeMode>relativeToGround</altitudeMode><coordinates>{coords}</coordinates>"
            "</LineString></Placemark>"
        )
    for m in pts:
        parts.append(
            f"<Placemark><name>{m.seq} {escape(m.command_name)}</name>"
            f"<Point><altitudeMode>relativeToGround</altitudeMode><coordinates>{m.lon},{m.lat},{m.alt}</coordinates>"
            "</Point></Placemark>"
        )
    for f in a.flights:
        if len(f.track) >= 2:
            coords = " ".join(f"{p.lon},{p.lat},{max(p.rel_alt, 0):.2f}" for p in f.track)
            parts.append(
                f"<Placemark><name>Flight {f.index}</name><styleUrl>#track</styleUrl>"
                f"<LineString><altitudeMode>relativeToGround</altitudeMode><coordinates>{coords}</coordinates>"
                "</LineString></Placemark>"
            )
    parts.append("</Document></kml>")
    return "\n".join(parts)


def write_kml(a: Analysis, path: str) -> str:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(to_kml(a))
    return path
