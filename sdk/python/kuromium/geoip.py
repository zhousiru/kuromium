"""GeoIP auto-alignment (CloakBrowser geoip=True parity)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import urllib.request


COUNTRY_TO_LANG: dict[str, str] = {
    "US": "en-US,en",
    "GB": "en-GB,en",
    "CA": "en-CA,en",
    "AU": "en-AU,en",
    "DE": "de-DE,de,en",
    "FR": "fr-FR,fr,en",
    "JP": "ja-JP,ja,en",
    "SG": "en-SG,en",
    "HK": "zh-HK,zh,en",
    "TW": "zh-TW,zh,en",
    "KR": "ko-KR,ko,en",
    "NL": "nl-NL,nl,en",
    "ES": "es-ES,es,en",
    "IT": "it-IT,it,en",
    "BR": "pt-BR,pt,en",
}


@dataclass(frozen=True)
class GeoIPResult:
    ip: str
    country_code: str
    timezone: str
    languages: str
    latitude: float | None = None
    longitude: float | None = None


def resolve_geoip(proxy: str | None = None, timeout: float = 15.0) -> GeoIPResult:
    """Resolve egress IP, timezone, locale, and coordinates through the configured proxy."""
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(
        "http://ip-api.com/json/?fields=status,query,countryCode,timezone,lat,lon",
        headers={"User-Agent": "curl/8.7.1"},
    )
    with opener.open(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("status") != "success" or not data.get("query") or not data.get("timezone"):
        raise RuntimeError(f"GeoIP resolution failed: {data!r}")
    cc = str(data.get("countryCode", "US")).upper()
    lat = float(data["lat"]) if data.get("lat") is not None else None
    lon = float(data["lon"]) if data.get("lon") is not None else None
    return GeoIPResult(
        ip=str(data["query"]),
        country_code=cc,
        timezone=str(data["timezone"]),
        languages=COUNTRY_TO_LANG.get(cc, "en-US,en"),
        latitude=lat,
        longitude=lon,
    )
