"""URL validation and SSRF protection (blocks the crawler from reaching internal addresses).

Uses literal IP addresses so no DNS lookups or network access are needed.
"""

import pytest

from app.utils.security import is_safe_public_url
from app.utils.url_validator import validate_url


@pytest.mark.parametrize("url", [
    "https://example.com",
    "http://example.com/path?q=1",
    "https://sub.domain.co.in/page",
])
def test_valid_urls(url):
    assert validate_url(url) is True


@pytest.mark.parametrize("url", [
    "",
    "example.com",            # no scheme
    "ftp://example.com",      # wrong scheme
    "javascript:alert(1)",
    "file:///etc/passwd",
    "https://",               # no host
    "not a url",
])
def test_invalid_urls(url):
    assert validate_url(url) is False


@pytest.mark.parametrize("url", [
    "http://8.8.8.8/",
    "https://1.1.1.1/dns-query",
])
def test_public_ip_allowed(url):
    assert is_safe_public_url(url) is True


@pytest.mark.parametrize("url", [
    "http://localhost/",
    "http://LOCALHOST:8000/admin",
    "http://127.0.0.1/",
    "http://127.0.0.1:27017/",       # local database port
    "http://10.0.0.5/",              # private ranges
    "http://172.16.0.1/",
    "http://192.168.1.1/router",
    "http://169.254.169.254/latest/meta-data/",  # cloud metadata endpoint
    "http://0.0.0.0/",
    "http://[::1]/",
    "ftp://8.8.8.8/",                # wrong scheme
    "https:///nohost",
])
def test_internal_and_unsafe_targets_blocked(url):
    assert is_safe_public_url(url) is False


# NAT64 (DNS64 ISPs) wrap the real IPv4 address inside 64:ff9b::/96
@pytest.mark.parametrize("url, expected", [
    ("http://[64:ff9b::671b:226f]/", True),    # 103.27.34.111 - public
    ("http://[64:ff9b::0a00:0001]/", False),   # 10.0.0.1 - private
    ("http://[64:ff9b::7f00:0001]/", False),   # 127.0.0.1 - loopback
    ("http://[64:ff9b::a9fe:a9fe]/", False),   # 169.254.169.254 - cloud metadata
    ("http://[::ffff:192.168.1.1]/", False),   # IPv4-mapped private
    ("http://[::ffff:8.8.8.8]/", True),        # IPv4-mapped public
])
def test_nat64_and_mapped_addresses_check_the_embedded_ipv4(url, expected):
    assert is_safe_public_url(url) is expected
