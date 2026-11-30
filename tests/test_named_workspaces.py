import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from mariana import paths
from mariana.credentials import CredentialStore, environment_name
from mariana.database import MarianaDatabase
from mariana.listener_profiles import ListenerProfiles, ListenerWorkspaces
from mariana.paired_trust import KeyringPairingSecrets
from mariana.playlists import PlaylistStore
from mariana.preferences import MediaPreferences
from mariana.web_session import NativeSession


@pytest.fixture
def root(tmp_path, monkeypatch):
    resources = tmp_path / "bundle"
    for name, value in {"settings/system.toml": "name='Mariana'", "settings/settings.yml.default": "fresh: yes",
                        "settings/settings.yml": "old: yes", "lib.lib": "/global/private/media",
                        "user/user_data.yml": "global_activity: yes", "data/mariana.db": "legacy"}.items():
        target = resources / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value)
    data = tmp_path / "listeners-data"
    monkeypatch.setenv("MARIANA_RESOURCE_DIR", str(resources))
    monkeypatch.setenv("MARIANA_DATA_DIR", str(data))
    monkeypatch.delenv("MARIANA_PROFILE", raising=False)
    monkeypatch.delenv("MARIANA_WORKSPACE", raising=False)
    return data


def open_workspace(monkeypatch, name):
    monkeypatch.setenv("MARIANA_WORKSPACE", name)
    result = paths.initialize_runtime_paths(paths.discover_runtime_paths())
    monkeypatch.setattr(paths, "_runtime_paths", result)
    return result


def test_reopening_keeps_favorites_and_playlists_and_skips_legacy_files(root, monkeypatch):
    first = open_workspace(monkeypatch, "Friday Set")
    assert first.settings.read_text() == "fresh: yes"
    assert "/global" not in first.library_file.read_text()
    assert "global_activity" not in first.user_data.read_text()
    assert not first.database.exists()
    with closing(MarianaDatabase(first.database)) as db:
        PlaylistStore(db).create("Encore")
        MediaPreferences(db).set_rating("song", 4)
        MediaPreferences(db).set("song", "favorite")
    for other in ("Saturday", "Sunday"):
        other_paths = open_workspace(monkeypatch, other)
        with closing(MarianaDatabase(other_paths.database)) as db:
            assert PlaylistStore(db).list() == [] and MediaPreferences(db).rating("song") == 0
    again = open_workspace(monkeypatch, "FRIDAY SET")
    assert again == first
    with closing(MarianaDatabase(again.database)) as db:
        assert PlaylistStore(db).get("Encore").name == "Encore"
        assert MediaPreferences(db).is_favorite("song") and MediaPreferences(db).rating("song") == 4
        PlaylistStore(db).create("Set Two")
    assert not (root / "data" / "mariana.db").exists()
    monkeypatch.delenv("MARIANA_WORKSPACE")
    ordinary = paths.discover_runtime_paths()
    assert ordinary.data == root and ordinary.can_import_legacy_state


def test_same_workspace_name_across_profiles_keeps_secrets_and_identity_separate(root, monkeypatch):
    first = open_workspace(monkeypatch, "Mix")
    first_service = CredentialStore().service
    first_pairing = KeyringPairingSecrets()._service
    first_env = environment_name("station")
    profiles = ListenerProfiles(root)
    profiles.command(["create", "Stage"], "default")
    monkeypatch.setenv("MARIANA_PROFILE", "Stage")
    second = open_workspace(monkeypatch, "Mix")
    assert first.workspace_id != second.workspace_id
    assert first_env != environment_name("station") and first_service != CredentialStore().service
    assert first_pairing != KeyringPairingSecrets()._service
    assert second.workspace_id in CredentialStore().service
    monkeypatch.setenv(first_env, "other-workspace")
    monkeypatch.setenv("MARIANA_ICECAST_PASSWORD_STATION", "global-secret")
    assert not os.environ.get(environment_name("station"))
    profiles.command(["rename", "Stage", "Tour"], second.profile_id)
    monkeypatch.setenv("MARIANA_PROFILE", "Tour")
    assert paths.discover_runtime_paths() == second
    assert profiles.resolve() == "default"


def test_concurrent_start_has_one_workspace_and_initializes_cleanly(root, monkeypatch):
    monkeypatch.setenv("MARIANA_WORKSPACE", "Live")
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda _: paths.initialize_runtime_paths(paths.discover_runtime_paths()), range(12)))
    assert len({result.data for result in results}) == 1
    workspaces = ListenerWorkspaces(root / "workspaces")
    assert workspaces.names() == ["Live"]
    for invalid in ("/outside", "../outside", "a\nb", "x" * 41, ""):
        with pytest.raises(ValueError, match="workspace name"):
            workspaces.open(invalid)
    assert workspaces.names() == ["Live"]


def test_list_launcher_is_listener_scoped_and_does_not_start_audio_or_create_workspace(root, monkeypatch):
    command = [sys.executable, str(Path(__file__).resolve().parents[1] / "main.py"), "--list-workspaces"]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    assert "No saved workspaces" in result.stdout and not root.exists()
    open_workspace(monkeypatch, "Session A")
    invalid = subprocess.run([sys.executable, command[1], "--workspace", "../outside"], check=False,
                             capture_output=True, text=True)
    assert invalid.returncode == 2 and "workspace name" in invalid.stderr
    monkeypatch.setenv("MARIANA_WORKSPACE", "must not create this")
    assert subprocess.check_output(command, text=True).strip() == "Session A"
    assert ListenerWorkspaces(root / "workspaces").names() == ["Session A"]


def test_reopened_workspace_requires_a_fresh_browser_invite_and_grant(root, monkeypatch):
    state = open_workspace(monkeypatch, "Evening")
    with closing(MarianaDatabase(state.database)) as db:
        PlaylistStore(db).create("Night")
    session = NativeSession()
    invite = session.invite
    status, body = session.request("pair", invite, {}, {})
    assert status == 200
    old_token = body["token"]
    reopened = open_workspace(monkeypatch, "Evening")
    session = NativeSession()
    assert session.request("pair", invite, {}, {})[0] == 403
    assert session.request("state", old_token, {}, {})[0] == 403
    assert not session.trusted and not session.controls and not session.share_library
    status, body = session.request("pair", session.invite, {}, {})
    assert status == 200 and body["token"] != old_token
    with closing(MarianaDatabase(reopened.database)) as db:
        assert PlaylistStore(db).get("Night").name == "Night"
