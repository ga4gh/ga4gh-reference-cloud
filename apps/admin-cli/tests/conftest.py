"""Shared fixtures. Unit tests never touch a real database or Kratos: handlers get stand-ins instead"""

from unittest.mock import MagicMock

import pytest


@pytest.fixture
def fake_database(monkeypatch):
    """A stand-in DatabaseEngine, returned wherever a handler module calls DatabaseEngine()

    Configure it per test (e.g. fake_database.get_visa_by_id.return_value = ...), then patch it into the modules
    under test with fake_database.install("refcloud.handlers.visa.status", ...)
    """
    engine = MagicMock(name="DatabaseEngine")

    def install(*modules):
        for module in modules:
            monkeypatch.setattr(f"{module}.DatabaseEngine", lambda: engine)

    engine.install = install
    return engine
