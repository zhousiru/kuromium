"""GeoIP auto-alignment (CloakBrowser geoip=True parity)."""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import json
import socket
import struct
import urllib.parse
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


_GEOIP_HOST = "ip-api.com"
_GEOIP_PATH = "/json/?fields=status,query,countryCode,timezone,lat,lon"


def _socks5_http_get(proxy: str, host: str, path: str, timeout: float) -> bytes:
    """Minimal RFC 1928/1929 SOCKS5 CONNECT + HTTP/1.1 GET (remote DNS, no deps).

    urllib has no SOCKS support, so `geoip=True` used to crash with SOCKS5 proxies
    — exactly the configuration that needs egress alignment most.
    """
    u = urllib.parse.urlsplit(proxy)
    s = socket.create_connection((u.hostname, u.port or 1080), timeout=timeout)
    try:
        methods = b"\x00\x02" if u.username else b"\x00"
        s.sendall(b"\x05" + bytes([len(methods)]) + methods)
        ver, method = s.recv(2)
        if ver != 5 or method == 0xFF:
            raise RuntimeError("SOCKS5 proxy refused authentication methods")
        if method == 2:
            user = urllib.parse.unquote(u.username or "").encode()
            pw = urllib.parse.unquote(u.password or "").encode()
            s.sendall(b"\x01" + bytes([len(user)]) + user + bytes([len(pw)]) + pw)
            if s.recv(2)[1] != 0:
                raise RuntimeError("SOCKS5 proxy authentication failed")
        try:
            addr = b"\x01" + ipaddress.IPv4Address(host).packed
        except ValueError:
            addr = b"\x03" + bytes([len(host)]) + host.encode()
        s.sendall(b"\x05\x01\x00" + addr + struct.pack("!H", 80))
        rep = s.recv(4)
        if len(rep) < 2 or rep[1] != 0:
            raise RuntimeError(f"SOCKS5 CONNECT failed (rep={rep[1] if len(rep) > 1 else '?'})")
        atyp = rep[3]
        skip = {1: 4, 4: 16}.get(atyp)
        if skip is None:
            skip = s.recv(1)[0]
        s.recv(skip + 2)
        s.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: curl/8.7.1\r\n"
                  "Accept: */*\r\nConnection: close\r\n\r\n".encode())
        buf = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    finally:
        s.close()
    head, _, body = buf.partition(b"\r\n\r\n")
    if b"transfer-encoding: chunked" in head.lower():
        out, rest = b"", body
        while rest:
            size_line, _, rest = rest.partition(b"\r\n")
            size = int(size_line.split(b";")[0] or b"0", 16)
            if size == 0:
                break
            out, rest = out + rest[:size], rest[size + 2:]
        body = out
    return body


def resolve_geoip(proxy: str | None = None, timeout: float = 15.0) -> GeoIPResult:
    """Resolve egress IP, timezone, locale, and coordinates through the configured proxy."""
    if proxy and proxy.lower().startswith(("socks5://", "socks5h://", "socks://")):
        raw = _socks5_http_get(proxy, _GEOIP_HOST, _GEOIP_PATH, timeout)
        data = json.loads(raw.decode("utf-8"))
    else:
        handlers = []
        if proxy:
            handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        opener = urllib.request.build_opener(*handlers)
        req = urllib.request.Request(
            f"http://{_GEOIP_HOST}{_GEOIP_PATH}",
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
