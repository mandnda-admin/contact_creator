"""Chrome 프로필에서 MailSuite(Mailtrack) 확장 위치를 찾는다."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path


MAILSUITE_EXTENSION_IDS = {
    # Email Tracker by Mailtrack / Mailsuite (official)
    "ndnaehgpjlnokgebbaldlmgkapkpjkkb",
}


@dataclass(frozen=True)
class ChromeProfile:
    user_data_dir: Path
    profile_directory: str  # Default, Profile 1, ...
    has_mailsuite: bool

    @property
    def profile_path(self) -> Path:
        return self.user_data_dir / self.profile_directory


def default_user_data_dir() -> Path:
    override = (
        os.environ.get("MAILSUITE_CHROME_USER_DATA_DIR")
        or os.environ.get("CONTACT_CREATOR_CHROME_USER_DATA_DIR")
        or ""
    ).strip()
    if override:
        return Path(override)

    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local) / "Google" / "Chrome" / "User Data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Google" / "Chrome"
    return Path.home() / ".config" / "google-chrome"


def list_chrome_profiles(user_data_dir: Path | None = None) -> list[ChromeProfile]:
    root = user_data_dir or default_user_data_dir()
    if not root.exists():
        return []

    profiles: list[ChromeProfile] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        name = child.name
        if name in {"System Profile", "Guest Profile"} or name.startswith("."):
            continue
        # Profile folders: Default, Profile N, Person 1, etc.
        if name != "Default" and not name.startswith("Profile") and not name.startswith(
            "Person"
        ):
            # Still allow folders that contain Preferences + Extensions
            if not (child / "Preferences").exists() and not (child / "Extensions").exists():
                continue
        profiles.append(
            ChromeProfile(
                user_data_dir=root,
                profile_directory=name,
                has_mailsuite=_profile_has_mailsuite(child),
            )
        )
    return profiles


def find_mailsuite_profile(
    user_data_dir: Path | None = None,
) -> ChromeProfile | None:
    profiles = list_chrome_profiles(user_data_dir)
    for profile in profiles:
        if profile.has_mailsuite:
            return profile
    # Prefer Default if nothing detected
    for profile in profiles:
        if profile.profile_directory == "Default":
            return profile
    return profiles[0] if profiles else None


def _profile_has_mailsuite(profile_path: Path) -> bool:
    extensions_dir = profile_path / "Extensions"
    if extensions_dir.is_dir():
        for ext_id in MAILSUITE_EXTENSION_IDS:
            if (extensions_dir / ext_id).is_dir():
                return True
        # Fallback: scan manifests for Mailtrack/Mailsuite name
        for manifest in extensions_dir.glob("*/**/manifest.json"):
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            name = str(data.get("name") or "").lower()
            if "mailtrack" in name or "mailsuite" in name:
                return True

    for prefs_name in ("Secure Preferences", "Preferences"):
        prefs_path = profile_path / prefs_name
        if not prefs_path.is_file():
            continue
        try:
            text = prefs_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if any(ext_id in text for ext_id in MAILSUITE_EXTENSION_IDS):
            return True
        if "mailtrack" in text.lower() or "mailsuite" in text.lower():
            return True
    return False


def main(argv: list[str] | None = None) -> int:
    """CLI: print JSON {user_data_dir, profile_directory, has_mailsuite}."""
    args = list(sys.argv[1:] if argv is None else argv)
    root = Path(args[0]) if args else None
    profile = find_mailsuite_profile(root)
    if profile is None:
        print("{}")
        return 1
    print(
        json.dumps(
            {
                "user_data_dir": str(profile.user_data_dir),
                "profile_directory": profile.profile_directory,
                "has_mailsuite": profile.has_mailsuite,
                "profile_path": str(profile.profile_path),
            },
            ensure_ascii=False,
        )
    )
    return 0 if profile.has_mailsuite else 2


if __name__ == "__main__":
    raise SystemExit(main())
