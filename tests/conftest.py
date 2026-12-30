import httpx
import pytest

from src import pipeline


@pytest.fixture(autouse=True)
def isolate_from_real_services(monkeypatch, tmp_path):
    """Stop every test from reading the real .env file or reaching the network."""

    def block_request(self, request):
        raise AssertionError("Tests must not use the network")

    monkeypatch.setattr(pipeline, "ENV_FILE", tmp_path / "absent.env", raising=False)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", block_request)
