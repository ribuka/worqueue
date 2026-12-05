"""E2E tests of the port the server fixture serves on: never one the page cannot open."""

from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


class FirstRefused:
    """Refuse the first port asked about, as if Chrome refused it, and record every port asked about."""

    def __init__(self) -> None:
        self.asked: list[int] = []

    def __contains__(self, port: object) -> bool:
        """Record the port, and return whether it is the first one asked about."""
        assert isinstance(port, int)
        self.asked.append(port)
        return len(self.asked) == 1


@pytest.fixture
def refused_ports() -> FirstRefused:
    """Make the server refuse the first port the OS gives."""
    return FirstRefused()


def test_a_refused_port_is_skipped(page: Page, server: str, refused_ports: FirstRefused) -> None:
    """The server is served on the next port the OS gives, and the page opens."""
    assert refused_ports.asked[1:] == [urlsplit(server).port]
    assert refused_ports.asked[0] != refused_ports.asked[1]
    page.goto(server)
    expect(page.locator("#queue-empty")).to_be_visible()

