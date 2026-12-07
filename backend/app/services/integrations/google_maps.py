"""Google Maps Platform - geocode an event venue address (outdoor location only).
Indoor routing uses the app's own venue graph (Feature 7), not Maps."""
import httpx

from app.core.config import settings


def geocode(address: str) -> dict | None:
    """Returns {"lat", "lng", "place_id", "formatted_address"} or None."""
    if not settings.google_maps_api_key:
        return None
    resp = httpx.get(
        "https://maps.googleapis.com/maps/api/geocode/json",
        params={"address": address, "key": settings.google_maps_api_key},
        timeout=15,
    )
    resp.raise_for_status()
    results = resp.json().get("results") or []
    if not results:
        return None
    top = results[0]
    loc = top["geometry"]["location"]
    return {"lat": loc["lat"], "lng": loc["lng"], "place_id": top.get("place_id"),
            "formatted_address": top.get("formatted_address")}
