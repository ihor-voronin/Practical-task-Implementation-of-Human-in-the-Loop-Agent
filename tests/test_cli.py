import pytest

from parking_bot import cli
from parking_bot.config import Settings


@pytest.fixture
def settings(tmp_path, monkeypatch):
    settings = Settings(
        _env_file=None,
        sqlite_path=tmp_path / "parking.db",
        vector_backend="memory",
        embedding_provider="fake",
    )
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    return settings


def test_parser_requires_a_known_command():
    parser = cli.build_parser()

    assert parser.parse_args(["chat", "-v"]).verbose is True
    with pytest.raises(SystemExit):
        parser.parse_args(["unknown"])


def test_init_db_creates_database(settings, capsys):
    assert cli.main(["init-db"]) == 0

    assert settings.sqlite_path.exists()
    assert "60 parking spaces" in capsys.readouterr().out


def test_ingest_reports_chunk_count(settings, capsys):
    assert cli.main(["ingest"]) == 0

    assert "chunks into the memory vector store" in capsys.readouterr().out


def test_missing_api_key_is_reported_not_raised(settings, capsys, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    assert cli.main(["chat"]) == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().err
