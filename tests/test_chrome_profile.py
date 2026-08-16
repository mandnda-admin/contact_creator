import json
from pathlib import Path

from contact_creator.chrome_profile import (
    MAILSUITE_EXTENSION_IDS,
    find_mailsuite_profile,
    list_chrome_profiles,
)


def test_find_mailsuite_profile(tmp_path: Path):
    user_data = tmp_path / "User Data"
    default = user_data / "Default"
    other = user_data / "Profile 1"
    (default / "Extensions").mkdir(parents=True)
    ext_id = next(iter(MAILSUITE_EXTENSION_IDS))
    (other / "Extensions" / ext_id / "1.0").mkdir(parents=True)
    (other / "Extensions" / ext_id / "1.0" / "manifest.json").write_text(
        json.dumps({"name": "Email Tracker by Mailtrack"}),
        encoding="utf-8",
    )
    (default / "Preferences").write_text("{}", encoding="utf-8")
    (other / "Preferences").write_text("{}", encoding="utf-8")

    profiles = list_chrome_profiles(user_data)
    assert {p.profile_directory for p in profiles} >= {"Default", "Profile 1"}
    found = find_mailsuite_profile(user_data)
    assert found is not None
    assert found.profile_directory == "Profile 1"
    assert found.has_mailsuite is True


def test_chrome_debug_script_mentions_profile_directory():
    root = Path(__file__).resolve().parents[1]
    ps1 = (root / "scripts" / "start-chrome-debug.ps1").read_text(encoding="utf-8")
    assert "profile-directory" in ps1
    assert "chrome_profile" in ps1
    assert "ndnaehgpjlnokgebbaldlmgkapkpjkkb" in ps1
