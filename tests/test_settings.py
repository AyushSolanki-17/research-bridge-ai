import pytest

from research_bridge_server.__main__ import main
from research_bridge_server.settings import AppMode, SettingsInvalid, read_settings

PERSONAL = {"APP_MODE": "personal", "DATABASE_URL": "postgresql://user@localhost:5433/anything"}
SERVER = {
    "APP_MODE": "server",
    "PUBLIC_URL": "https://lab.example.org",
    "DATABASE_URL": "postgresql://user@localhost:5433/anything",
}


def test_the_personal_mode_may_start():
    settings = read_settings(PERSONAL)

    assert settings.mode == AppMode.PERSONAL
    assert settings.database.database == "anything"
    assert settings.web_folder is None
    assert settings.public_address is None


def test_server_mode_accepts_https_public_url():
    settings = read_settings(SERVER)

    assert settings.mode == AppMode.SERVER
    assert settings.public_address is not None
    assert settings.public_address.origin == "https://lab.example.org"
    assert settings.public_address.hostname == "lab.example.org"
    assert settings.public_address.cookie_secure is True


def test_server_mode_accepts_http_on_localhost_without_secure_cookie():
    settings = read_settings({**SERVER, "PUBLIC_URL": "http://localhost:8000/"})

    assert settings.public_address is not None
    assert settings.public_address.origin == "http://localhost:8000"
    assert settings.public_address.host == "localhost:8000"
    assert settings.public_address.cookie_secure is False


def test_server_mode_refuses_missing_public_url():
    without_url = {k: v for k, v in SERVER.items() if k != "PUBLIC_URL"}
    with pytest.raises(SettingsInvalid, match="PUBLIC_URL"):
        read_settings(without_url)


@pytest.mark.parametrize(
    "url",
    [
        "http://lab.example.org",
        "http://192.168.1.5:8000",
        "ftp://lab.example.org",
        "lab.example.org",
        "https://lab.example.org/app",
    ],
)
def test_server_mode_refuses_non_https_or_invalid_public_url(url):
    with pytest.raises(SettingsInvalid, match="PUBLIC_URL"):
        read_settings({**SERVER, "PUBLIC_URL": url})


def test_server_mode_allows_cloud_run():
    settings = read_settings({**SERVER, "K_SERVICE": "research-bridge"})

    assert settings.mode == AppMode.SERVER


@pytest.mark.parametrize("mode", ["", "hosted", "Personal"])
def test_another_mode_is_refused(mode):
    with pytest.raises(SettingsInvalid, match="APP_MODE"):
        read_settings({**PERSONAL, "APP_MODE": mode})


def test_a_missing_mode_is_refused():
    with pytest.raises(SettingsInvalid, match="make workspace"):
        read_settings({})


def test_cloud_run_is_refused():
    with pytest.raises(SettingsInvalid, match="must never be hosted"):
        read_settings({**PERSONAL, "K_SERVICE": "research-bridge"})


def test_a_web_folder_that_is_not_built_is_refused(tmp_path):
    with pytest.raises(SettingsInvalid, match="npm run build"):
        read_settings({**PERSONAL, "WEB_DIR": str(tmp_path)})


def test_the_command_does_not_start_a_server_without_the_mode(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["research_bridge_server"])
    monkeypatch.delenv("APP_MODE", raising=False)

    assert main() == 1

    assert "APP_MODE must be 'personal' or 'server'" in capsys.readouterr().err
