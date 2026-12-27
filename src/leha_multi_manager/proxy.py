"""Proxy validation and responsive SOCKS5 proxy discovery."""

import random
import re
import socket
from urllib.parse import urlparse
import requests

_HOST_PORT_RE = re.compile(r"^[A-Za-z0-9.\-]+:\d{1,5}$")
_VALID_SCHEMES = {"http", "https", "socks4", "socks5"}


def normalize_and_validate_proxy(raw_proxy: str) -> tuple[bool, str]:
    """Validate and normalize a proxy string. Empty string disables proxy."""
    val = (raw_proxy or "").strip()
    if not val:
        return True, ""

    if "://" not in val:
        if not _HOST_PORT_RE.match(val):
            return False, val
        host, port_s = val.rsplit(":", 1)
        port = int(port_s)
        if not (1 <= port <= 65535) or not host:
            return False, val
        return True, f"http://{val}"

    parsed = urlparse(val)
    if parsed.scheme.lower() not in _VALID_SCHEMES:
        return False, val
    if not parsed.hostname:
        return False, val
    try:
        port = parsed.port
    except ValueError:
        return False, val
    if port is None or not (1 <= port <= 65535):
        return False, val
    return True, val


def check_proxy_alive(ip_port: str, timeout: float = 0.75) -> bool:
    """Verify TCP reachability of a host:port proxy endpoint."""
    try:
        host, port_str = ip_port.rsplit(":", 1)
        port = int(port_str)
        if not (1 <= port <= 65535):
            return False
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def fetch_verified_socks5_proxy() -> str:
    """Fetch public SOCKS5 proxies and return the first responsive endpoint."""
    endpoints = [
        "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=socks5&timeout=3000&country=all",
        "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks5.txt",
    ]
    candidates: list[str] = []
    for url in endpoints:
        try:
            resp = requests.get(url, timeout=3.5)
            if resp.status_code == 200:
                lines = [line.strip() for line in resp.text.splitlines() if ":" in line]
                candidates.extend(lines[:60])
        except Exception:
            continue

    random.shuffle(candidates)
    for item in candidates[:25]:
        if check_proxy_alive(item, timeout=0.75):
            return f"socks5://{item}"
    return ""
