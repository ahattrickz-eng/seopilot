"""SSRF protection: only let the crawler fetch public internet addresses."""

import ipaddress
import socket
from urllib.parse import urlparse

# NAT64 prefixes (RFC 6052 well-known + RFC 8215 local-use). ISPs that run
# IPv6-only networks with DNS64 (common on mobile/fibre ISPs) return addresses
# like 64:ff9b::671b:226f for ordinary IPv4 websites; the real IPv4 address is
# the last 32 bits, and that is what must be checked.
_NAT64_PREFIXES = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
)


def _effective_ip(ip: ipaddress._BaseAddress) -> ipaddress._BaseAddress:
    """Unwrap IPv6 addresses that carry an IPv4 address (IPv4-mapped, NAT64)."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return ip.ipv4_mapped
        if any(ip in net for net in _NAT64_PREFIXES):
            return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip


def _is_blocked(ip: ipaddress._BaseAddress) -> bool:
    ip = _effective_ip(ip)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def is_safe_public_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False

        hostname = parsed.hostname
        if not hostname or hostname.lower() == "localhost":
            return False

        addresses = socket.getaddrinfo(hostname, None)
        if not addresses:
            return False

        for address in addresses:
            if _is_blocked(ipaddress.ip_address(address[4][0])):
                return False
        return True
    except Exception:
        return False
