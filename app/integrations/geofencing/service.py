import math
from dataclasses import dataclass
from datetime import datetime

EARTH_RADIUS_METERS = 6_371_000.0


@dataclass(frozen=True, slots=True)
class GeofenceMatch:
    location_id: object
    location_name: str
    distance_meters: float
    within_geofence: bool


def haversine_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in meters between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(EARTH_RADIUS_METERS * c, 2)


def find_nearest_geofence(
    latitude: float,
    longitude: float,
    locations: list[object],
) -> GeofenceMatch | None:
    """Find the closest active office location and check whether coordinates fall inside radius."""
    active_locations = [loc for loc in locations if getattr(loc, "is_active", True)]
    if not active_locations:
        return None

    best: GeofenceMatch | None = None
    for loc in active_locations:
        dist = haversine_distance_meters(latitude, longitude, loc.latitude, loc.longitude)
        within = dist <= loc.geofence_radius_meters
        if best is None or dist < best.distance_meters:
            best = GeofenceMatch(
                location_id=loc.id,
                location_name=loc.name,
                distance_meters=dist,
                within_geofence=within,
            )
    return best


def is_suspicious_location_jump(
    prev_lat: float,
    prev_lon: float,
    prev_time: datetime,
    curr_lat: float,
    curr_lon: float,
    curr_time: datetime,
    *,
    max_speed_kmh: float = 500.0,
) -> bool:
    """Flag physically implausible location changes between consecutive attendance events."""
    elapsed_seconds = abs((curr_time - prev_time).total_seconds())
    if elapsed_seconds < 1.0:
        dist = haversine_distance_meters(prev_lat, prev_lon, curr_lat, curr_lon)
        return dist > 1000.0

    dist_km = haversine_distance_meters(prev_lat, prev_lon, curr_lat, curr_lon) / 1000.0
    speed_kmh = dist_km / (elapsed_seconds / 3600.0)
    return speed_kmh > max_speed_kmh
