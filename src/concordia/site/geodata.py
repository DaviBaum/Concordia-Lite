"""Cached OpenStreetMap acquisition: geocoding and map context.

Nominatim resolves the address; Overpass supplies nearby roads and building
footprints for orientation and context drawing.  Responses are cached on disk
so repeated runs are deterministic and do not re-query the public services.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from pydantic import Field

from concordia.kernel.models import FrozenModel

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "concordia-lite-site-prototype/0.1 (research prototype; no bulk use)"
EARTH_RADIUS_M = 6_371_008.8


class GeocodeResult(FrozenModel):
    query: str
    latitude: float
    longitude: float
    display_name: str
    osm_type: str
    osm_id: int
    provider: str = "nominatim"


class LocalFrame(FrozenModel):
    """Equirectangular tangent frame centered on the site (meters, x=east, y=north)."""

    origin_latitude: float
    origin_longitude: float

    def to_local(self, latitude: float, longitude: float) -> tuple[float, float]:
        x = (
            math.radians(longitude - self.origin_longitude)
            * math.cos(math.radians(self.origin_latitude))
            * EARTH_RADIUS_M
        )
        y = math.radians(latitude - self.origin_latitude) * EARTH_RADIUS_M
        return x, y

    def to_geodetic(self, x: float, y: float) -> tuple[float, float]:
        latitude = self.origin_latitude + math.degrees(y / EARTH_RADIUS_M)
        longitude = self.origin_longitude + math.degrees(
            x / (EARTH_RADIUS_M * math.cos(math.radians(self.origin_latitude)))
        )
        return latitude, longitude


class RoadSegment(FrozenModel):
    name: str
    highway: str
    points: tuple[tuple[float, float], ...]


class ContextBuilding(FrozenModel):
    osm_id: int
    points: tuple[tuple[float, float], ...]
    levels: int | None = None


class SiteContext(FrozenModel):
    geocode: GeocodeResult
    frame: LocalFrame
    radius_m: float
    roads: tuple[RoadSegment, ...]
    buildings: tuple[ContextBuilding, ...]
    fetched_at: str
    cache_hit: bool = Field(default=False)


def _cache_path(cache_root: Path, kind: str, key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return cache_root / f"{kind}_{digest}.json"


def _http_json(url: str, *, data: bytes | None = None, timeout_s: float = 45.0) -> Any:
    request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        return json.loads(response.read().decode("utf-8"))


def geocode_address(address: str, cache_root: Path) -> GeocodeResult:
    cache_root.mkdir(parents=True, exist_ok=True)
    cache = _cache_path(cache_root, "geocode", address.strip().lower())
    if cache.exists():
        return GeocodeResult.model_validate_json(cache.read_text(encoding="utf-8"))
    query = urllib.parse.urlencode({"q": address, "format": "jsonv2", "limit": 1})
    payload = _http_json(f"{NOMINATIM_URL}?{query}")
    if not payload:
        raise ValueError(f"Nominatim returned no match for address: {address!r}")
    top = payload[0]
    result = GeocodeResult(
        query=address,
        latitude=float(top["lat"]),
        longitude=float(top["lon"]),
        display_name=str(top.get("display_name", address)),
        osm_type=str(top.get("osm_type", "unknown")),
        osm_id=int(top.get("osm_id", 0)),
    )
    cache.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    time.sleep(1.0)  # Nominatim usage policy: at most one request per second.
    return result


def _overpass_query(latitude: float, longitude: float, radius_m: float) -> str:
    return (
        "[out:json][timeout:40];"
        f"(way(around:{radius_m:.0f},{latitude:.7f},{longitude:.7f})[highway];"
        f"way(around:{radius_m:.0f},{latitude:.7f},{longitude:.7f})[building];);"
        "out tags geom;"
    )


def fetch_site_context(
    geocode: GeocodeResult, cache_root: Path, *, radius_m: float = 140.0
) -> SiteContext:
    cache_root.mkdir(parents=True, exist_ok=True)
    key = f"{geocode.latitude:.7f}|{geocode.longitude:.7f}|{radius_m:.0f}"
    cache = _cache_path(cache_root, "context", key)
    frame = LocalFrame(origin_latitude=geocode.latitude, origin_longitude=geocode.longitude)
    if cache.exists():
        stored = SiteContext.model_validate_json(cache.read_text(encoding="utf-8"))
        return stored.model_copy(update={"cache_hit": True})
    payload = _http_json(
        OVERPASS_URL,
        data=urllib.parse.urlencode(
            {"data": _overpass_query(geocode.latitude, geocode.longitude, radius_m)}
        ).encode("utf-8"),
    )
    roads: list[RoadSegment] = []
    buildings: list[ContextBuilding] = []
    for element in payload.get("elements", ()):
        geometry = element.get("geometry") or ()
        points = tuple(frame.to_local(node["lat"], node["lon"]) for node in geometry)
        if len(points) < 2:
            continue
        tags = element.get("tags", {})
        if "highway" in tags:
            roads.append(
                RoadSegment(
                    name=tags.get("name", ""),
                    highway=str(tags["highway"]),
                    points=points,
                )
            )
        elif "building" in tags and len(points) >= 3:
            levels_raw = tags.get("building:levels")
            try:
                levels = int(float(levels_raw)) if levels_raw is not None else None
            except ValueError:
                levels = None
            buildings.append(
                ContextBuilding(osm_id=int(element.get("id", 0)), points=points, levels=levels)
            )
    context = SiteContext(
        geocode=geocode,
        frame=frame,
        radius_m=radius_m,
        roads=tuple(roads),
        buildings=tuple(buildings),
        fetched_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    )
    cache.write_text(context.model_dump_json(indent=2), encoding="utf-8")
    return context
