import json

import pytest

from tools import build_web_player as player


def test_build_writes_config_and_offline_assets(tmp_path, monkeypatch):
    monkeypatch.setenv("MARIANA_JITSI_ORIGIN", "https://Meet.Example.org/")
    player.build(tmp_path)
    assert json.loads((tmp_path / "manifest.webmanifest").read_bytes())
    assert '"https://meet.example.org"' in (tmp_path / "meeting-config.js").read_text()
    shell = (tmp_path / "sw.js").read_text(encoding="utf-8")
    assert "__REVISION__" not in shell
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    for name in ("studio-desk.js", "studio-desk.css", "portable-pulse.js"):
        assert (tmp_path / name).stat().st_size > 0
        assert f"./{name}" in shell
        assert f'"{name}"' in html
    catalog = (player.ROOT / "mariana/pulse_presets.json").read_bytes()
    assert catalog in (tmp_path / "portable-pulse.js").read_bytes()
    grammar = (tmp_path / "command-grammar.js").read_text(encoding="utf-8")
    assert "fx pulse steps <lane> <pad>" in grammar
    assert "fx plugin install" not in grammar
    assert (tmp_path / "icon-192.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


@pytest.mark.parametrize("origin", ["http://meet.example.org", "https://meet.example.org/path", "https://meet.example.org:0"])
def test_build_rejects_invalid_meeting_origin(tmp_path, monkeypatch, origin):
    monkeypatch.setenv("MARIANA_JITSI_ORIGIN", origin)
    with pytest.raises(ValueError, match="MARIANA_JITSI_ORIGIN"):
        player.build(tmp_path)
    assert not (tmp_path / "index.html").exists()


def test_web_and_apple_config_use_one_release(tmp_path, monkeypatch):
    version, number = player.release_versions()
    player.build(tmp_path / 'web')
    assert json.loads((tmp_path / 'web/release-info.json').read_bytes()) == {'version': version, 'mobile_build': number}
    assert "'./release-info.json'" in (tmp_path / 'web/sw.js').read_text(encoding='utf-8')

    monkeypatch.setattr(player, 'ROOT', tmp_path)
    monkeypatch.setattr(player, 'icon', lambda size: b'icon')
    (tmp_path / 'version.json').write_text(json.dumps({'version': '2.4.0-rc.2', 'mobile_build': 18}), encoding='utf-8')
    player.apple_icons()
    assert (tmp_path / 'build/apple-icons/MarianaVersion.xcconfig').read_text(encoding='utf-8').splitlines() == [
        'MARKETING_VERSION = 2.4.0', 'CURRENT_PROJECT_VERSION = 18', 'MARIANA_RELEASE_VERSION = 2.4.0-rc.2',
    ]


@pytest.mark.parametrize(('version', 'build'), [('v2.2', 5), ('2.2.1', -1), ('2.2.1', True), ('2.2.1', 2100000001)])
def test_invalid_canonical_release_fails_build(tmp_path, monkeypatch, version, build):
    monkeypatch.setattr(player, 'ROOT', tmp_path)
    (tmp_path / 'version.json').write_text(json.dumps({'version': version, 'mobile_build': build}), encoding='utf-8')
    with pytest.raises(ValueError, match='Invalid'):
        player.release_versions()
