import pytest

from research_bridge.workspace.__main__ import main
from research_bridge.workspace.settings import SettingsInvalid, read_settings

PERSONAL = {"APP_MODE": "personal", "DATABASE_URL": "postgresql://user@localhost:5433/anything"}


def test_the_personal_mode_may_start():
    settings = read_settings(PERSONAL)

    assert settings.database.database == "anything"
    assert settings.web_folder is None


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
    monkeypatch.setattr("sys.argv", ["research_bridge.workspace"])
    monkeypatch.delenv("APP_MODE", raising=False)

    assert main() == 1

    assert "APP_MODE must be 'personal'" in capsys.readouterr().err
