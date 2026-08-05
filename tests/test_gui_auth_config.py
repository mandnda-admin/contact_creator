from contact_creator.config import Settings


def test_gui_password_defaults_empty(monkeypatch):
    monkeypatch.delenv("GUI_PASSWORD", raising=False)
    settings = Settings(_env_file=None)
    assert settings.gui_password == ""


def test_gui_password_from_env(monkeypatch):
    monkeypatch.setenv("GUI_PASSWORD", "team-secret")
    settings = Settings(_env_file=None)
    assert settings.gui_password == "team-secret"
