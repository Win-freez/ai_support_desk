import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from src.utils.postgres.settings import SettingsPostgres


@pytest.fixture
def environment_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_HOST", "db.internal")
    monkeypatch.setenv("POSTGRES_PORT", "5444")
    monkeypatch.setenv("POSTGRES_USER", "desk@support")
    monkeypatch.setenv("POSTGRES_PASSWORD", "a:b@c/%+?#")
    monkeypatch.setenv("POSTGRES_DB", "support")


@pytest.mark.usefixtures("environment_postgres")
def test_postgres_url_preserves_credentials_and_port() -> None:
    settings = SettingsPostgres()
    url = make_url(settings.DB_URL)
    assert url.drivername == "postgresql+asyncpg"
    assert url.host == "db.internal"
    assert url.port == 5444
    assert url.username == "desk@support"
    assert url.password == "a:b@c/%+?#"
    assert url.database == "support"
    assert "a:b@c/%+?#" not in repr(settings)


@pytest.mark.usefixtures("environment_postgres")
@pytest.mark.parametrize("port", ["0", "65536", "invalid"])
def test_postgres_rejects_invalid_port(
    monkeypatch: pytest.MonkeyPatch, port: str
) -> None:
    monkeypatch.setenv("POSTGRES_PORT", port)
    with pytest.raises(ValidationError, match="POSTGRES_PORT"):
        SettingsPostgres()
