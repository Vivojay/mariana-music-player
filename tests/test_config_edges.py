from copy import deepcopy
from pathlib import Path
from random import Random

import pytest
import toml

from config_manager import deep_merge_defaults, load_system_settings, load_user_settings


def _merge_cases():
    # Fixed examples reproduce the original regressions on slow and fast hosts.
    yield {"volume": 0, "\u00e9": 1}, {"volume": 80, "e\u0301": 2}
    yield {"音楽": 0}, {"音楽": 3, "🎵": -1}
    yield {str(i): i for i in range(10)}, {str(i): -i for i in range(5, 15)}
    yield {"": -(2**120), "volume": 0}, {"": 1, "音楽": 2**120}

    # Cover all 4**5 membership arrangements with distinct values on each side.
    keys = ("audio", "volume", "enabled", "音楽", "🎵")
    for left in range(1 << len(keys)):
        for right in range(1 << len(keys)):
            yield ({key: -i for i, key in enumerate(keys) if left & (1 << i)},
                   {key: i + 1 for i, key in enumerate(keys) if right & (1 << i)})

    # Keep variable-width UTF-8, repeated keys and independent large integers.
    rng = Random(646)
    for _ in range(512):
        pool = (*keys, *(rng.randbytes(rng.randint(1, 64)).decode("utf-8", "replace") for _ in range(5)))
        current = {rng.choice(pool): rng.randrange(-(2**128), 2**128) for _ in range(rng.randrange(11))}
        defaults = {rng.choice(pool): rng.randrange(-(2**128), 2**128) for _ in range(rng.randrange(11))}
        yield current, defaults


def test_deep_merge_is_additive_and_does_not_mutate_inputs():
    checked = 0
    for index, (current, defaults) in enumerate(_merge_cases()):
        original_current = deepcopy(current)
        original_defaults = deepcopy(defaults)
        merged, changed = deep_merge_defaults(current, defaults)
        assert current == original_current, index
        assert defaults == original_defaults, index
        assert merged == {**original_defaults, **original_current}, index
        assert changed is any(key not in original_current for key in original_defaults), index
        assert deep_merge_defaults(merged, defaults) == (merged, False), index
        checked += 1
    assert checked == 1540


def test_merge_defaults_exhausts_missing_existing_and_overlapping_keys():
    # Each of four keys may appear in neither map, either map or both.
    keys = ("volume", "enabled", "audio", "音楽")
    for left in range(16):
        for right in range(16):
            current = {k: 0 for i, k in enumerate(keys) if left & (1 << i)}
            defaults = {k: 1 for i, k in enumerate(keys) if right & (1 << i)}
            expected = {**defaults, **current}
            merged, changed = deep_merge_defaults(current, defaults)
            assert merged == expected
            assert changed is bool(right & ~left)
            assert deep_merge_defaults(merged, defaults) == (expected, False)


def test_nested_merge_retries_and_does_not_share_mutable_values():
    current = {"audio": {"enabled": False, "tracks": []}, "source": None}
    defaults = {"audio": {"enabled": True, "filters": ["eq"]}, "source": {"type": "local"}}
    merged, changed = deep_merge_defaults(current, defaults)
    assert changed
    assert merged == {"audio": {"enabled": False, "tracks": [], "filters": ["eq"]}, "source": None}
    assert deep_merge_defaults(merged, defaults) == (merged, False)
    merged["audio"]["tracks"].append("track")
    merged["audio"]["filters"].clear()
    assert current["audio"]["tracks"] == []
    assert defaults["audio"]["filters"] == ["eq"]


def test_load_user_settings_creates_missing_parent_and_file(tmp_path: Path):
    defaults = tmp_path / "defaults.yml"
    defaults.write_text("nested:\n  enabled: true\n", encoding="utf-8")
    settings = tmp_path / "missing" / "settings.yml"

    assert load_user_settings(settings, defaults) == {"nested": {"enabled": True}}
    assert settings.is_file()


def test_load_user_settings_can_avoid_persisting_migration(tmp_path: Path):
    defaults = tmp_path / "defaults.yml"
    defaults.write_text("enabled: true\n", encoding="utf-8")
    settings = tmp_path / "settings.yml"

    assert load_user_settings(settings, defaults, persist_migration=False) == {"enabled": True}
    assert not settings.exists()


@pytest.mark.parametrize(
    ("defaults_text", "settings_text", "message"),
    [
        ("- invalid\n", "{}\n", "Default settings"),
        ("{}\n", "- invalid\n", "User settings"),
        ("false\n", "{}\n", "Default settings"),
        ("[]\n", "{}\n", "Default settings"),
        ("enabled: true\n", "0\n", "User settings"),
        ("enabled: true\n", "false\n", "User settings"),
        ("enabled: true\n", "[]\n", "User settings"),
    ],
)
def test_load_user_settings_rejects_non_mapping_roots(tmp_path, defaults_text, settings_text, message):
    defaults = tmp_path / "defaults.yml"
    settings = tmp_path / "settings.yml"
    defaults.write_text(defaults_text, encoding="utf-8")
    settings.write_text(settings_text, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_user_settings(settings, defaults)
    assert settings.read_text(encoding="utf-8") == settings_text


def test_empty_settings_migrate_once(tmp_path, monkeypatch):
    defaults = tmp_path / "defaults.yml"
    settings = tmp_path / "settings.yml"
    defaults.write_text("enabled: true\n", encoding="utf-8")
    settings.write_text("", encoding="utf-8")
    assert load_user_settings(settings, defaults) == {"enabled": True}
    monkeypatch.setattr("config_manager.save_user_settings", lambda *_: pytest.fail("unexpected rewrite"))
    assert load_user_settings(settings, defaults) == {"enabled": True}


def test_load_system_settings_reads_requested_path(tmp_path: Path):
    path = tmp_path / "system.toml"
    path.write_text(toml.dumps({"about": {"first_boot": False}}), encoding="utf-8")
    assert load_system_settings(path)["about"]["first_boot"] is False
