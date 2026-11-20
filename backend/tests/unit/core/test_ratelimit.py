"""Security L9: credential limits fail closed, and IPv6 clients are keyed by their /64."""

from __future__ import annotations

import pytest
from redis.asyncio import Redis

from app.core.errors import ServiceUnavailableError
from app.core.ratelimit import Limit, address_key, check, hit, network_key


@pytest.mark.parametrize(
    ("address", "key"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("2001:db8:1:2:aaaa:bbbb:cccc:dddd", "2001:db8:1:2::/64"),
        ("2001:db8:1:2::1", "2001:db8:1:2::/64"),
        ("::ffff:198.51.100.4", "198.51.100.4"),
        ("unknown", "unknown"),
    ],
)
def test_addresses_are_keyed_by_network(address: str, key: str) -> None:
    assert address_key(address) == key


def test_two_addresses_in_one_ipv6_64_share_a_budget() -> None:
    assert address_key("2001:db8::1") == address_key("2001:db8::ffff:1")
    assert address_key("2001:db8::1") != address_key("2001:db8:0:1::1")


async def test_a_credential_limit_fails_closed_when_redis_is_down() -> None:
    down = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2)
    try:
        with pytest.raises(ServiceUnavailableError):
            await hit(down, Limit("login_addr", 5, 60, fail_closed=True), "x")
        with pytest.raises(ServiceUnavailableError):
            await check(down, Limit("login_email_failures", 5, 60, fail_closed=True), "x")
        await hit(down, Limit("upload", 5, 60), "x")  # other burst limits still fail open
    finally:
        await down.aclose()


def test_ipv6_clients_also_have_a_48_network_key() -> None:
    assert network_key("2001:db8:7:1::1") == network_key("2001:db8:7:ffff::1") == "2001:db8:7::/48"
    assert network_key("203.0.113.7") is None
    assert network_key("::ffff:198.51.100.4") is None
