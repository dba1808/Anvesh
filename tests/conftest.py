from __future__ import annotations

import pytest

from anvesh.app.config.settings import Settings
from anvesh.app.database.session import init_database


@pytest.fixture()
def test_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("ANVESH_EMBEDDING_PROVIDER", "hashing")
    settings = Settings.load(tmp_path / "workspace")
    init_database(settings.database_url)
    return settings
