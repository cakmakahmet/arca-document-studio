"""Keep tests away from the employee's persisted document archive."""
import pytest


@pytest.fixture(autouse=True)
def isolated_document_storage(tmp_path, monkeypatch):
    from backend import api

    monkeypatch.setenv('ARCA_NO_LLM_DATA_DIR', str(tmp_path / 'isolated-archive'))
    api._sessions.clear()
    yield
    api._sessions.clear()
