"""E2E tests of the port the server fixture serves on: never one the page cannot open."""

from collections.abc import Container
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


class FirstRefused:
    """Refuse the first port asked about, as if Chrome refused it, besides the ports always refused.

    It records every port asked about.
    """

    def __init__(self, always: Container[int]) -> None:
        self.always = always
        self.asked: list[int] = []

    def __contains__(self, port: object) -> bool:
        """Record the port, and return whether it is the first one asked about or one always refused."""
        assert isinstance(port, int)
        self.asked.append(port)
        return len(self.asked) == 1 or port in self.always


@pytest.fixture
def refused_ports(refused_ports: Container[int]) -> FirstRefused:
    """Make the server refuse the first port the OS gives, besides the ports Chrome refuses."""
    return FirstRefused(refused_ports)


def test_a_refused_port_is_skipped(page: Page, server: str, refused_ports: FirstRefused) -> None:
    """The server is served on a later port the OS gives, and the page opens."""
    port = urlsplit(server).port
    assert len(refused_ports.asked) >= 2
    assert refused_ports.asked[-1] == port
    assert refused_ports.asked[0] != port
    page.goto(server)
    expect(page.locator("#queue-empty")).to_be_visible()
