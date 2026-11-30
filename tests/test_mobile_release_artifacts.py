import hashlib
import json
import plistlib
import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest

from tools import verify_mobile_artifacts as verify


@pytest.fixture
def build(tmp_path):
    version = ('1.2.3-dev.4', 7)
    release = {'version': version[0], 'mobile_build': version[1]}
    files = {
        'version.json': json.dumps(release, indent=2),
        'build/web-player/release-info.json': json.dumps(release),
        'build/web-player/index.html': '<title>Player</title>',
        'build/web-player/player.js': 'console.log(1)',
        'build/web-player/sw.js': 'self.addEventListener',
        'build/web-player/strudel-runtime/runtime.js': 'engine',
        'mariana/theme_presets.json': '{}',
        'res/karaoke/practice-duet.json': '{}',
        'res/karaoke/practice-duet.wav': 'wave fixture',
    }
    for name, text in files.items():
        dest = tmp_path / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding='utf-8')
    return tmp_path, version


def make_apple(root, release, *, change=None):
    phone, watch = verify.resources(root)
    paths = []
    for product, resources, folder in (('Phone', phone, 'web-player/'), ('Watch', watch, '')):
        app = f'Mariana{product}.app/'
        info = {
            'CFBundleIdentifier': 'org.marianaplayer.' + product.lower(),
            'CFBundleShortVersionString': '1.2.3', 'CFBundleVersion': str(release[1]),
            'CFBundleSupportedPlatforms': ['iPhoneSimulator' if product == 'Phone' else 'WatchSimulator'],
        }
        if product == 'Phone':
            info['MarianaReleaseVersion'] = release[0]
        members = {app + folder + name: file.read_bytes() for name, file in resources.items()}
        if change:
            change(product, info, members)
        members[app + 'Info.plist'] = plistlib.dumps(info, fmt=plistlib.FMT_BINARY)
        archive = root / 'mobile/apple' / f'Mariana{product}-simulator.zip'
        archive.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive, 'w') as package:
            for name, data in members.items():
                package.writestr(name, data)
        paths.append(archive)
    return paths


def test_apple_inventory_from_binary_plists_and_actual_archives(build):
    root, release = build
    paths = make_apple(root, release)
    entries = verify.verify_apple(root, release)
    assert [row['sha256'] for row in entries] == [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
    assert [row['size_bytes'] for row in entries] == [path.stat().st_size for path in paths]
    assert [row['application_id'] for row in entries] == ['org.marianaplayer.phone', 'org.marianaplayer.watch']


@pytest.mark.parametrize(('product', 'key', 'bad'), [
    ('Watch', 'CFBundleIdentifier', 'org.marianaplayer.phone'),
    ('Watch', 'CFBundleVersion', '6'),
    ('Phone', 'CFBundleShortVersionString', '1.2.2'),
    ('Phone', 'MarianaReleaseVersion', '1.2.3-dev.3'),
    ('Phone', 'CFBundleSupportedPlatforms', ['iPhoneOS']),
])
def test_apple_rejects_wrong_packaged_metadata(build, product, key, bad):
    root, release = build

    def change(name, info, members):
        if name == product:
            info[key] = bad

    make_apple(root, release, change=change)
    with pytest.raises(ValueError, match=key):
        verify.verify_apple(root, release)


@pytest.mark.parametrize(('product', 'file'), [('Phone', 'web-player/strudel-runtime/runtime.js'), ('Watch', 'practice-duet.wav')])
def test_apple_detects_resource_drift_under_same_version(build, product, file):
    root, release = build

    def change(name, info, members):
        if name == product:
            members[f'Mariana{name}.app/' + file] = b'stale bytes'

    make_apple(root, release, change=change)
    with pytest.raises(ValueError, match='differs from the build input'):
        verify.verify_apple(root, release)


def make_android(root, *, stale=False):
    phone, watch = verify.resources(root)
    watch['release-info.json'] = root / 'version.json'
    for module, inputs in (('app', phone), ('wear', watch)):
        outputs = root / 'mobile/android' / module / 'build/outputs'
        for subdir, file, prefix in (
            ('apk/debug', f'{module}-debug.apk', 'assets/'),
            ('bundle/release', f'{module}-release.aab', 'base/assets/'),
        ):
            path = outputs / subdir / file
            path.parent.mkdir(parents=True)
            with ZipFile(path, 'w') as package:
                for name, src in inputs.items():
                    if stale and module == 'wear' and name == 'release-info.json':
                        continue
                    package.writestr(prefix + name, src.read_bytes())


def install_manifest_reader(monkeypatch, release, *, bad=None):
    calls = []

    def reader(args, **kwargs):
        calls.append(args)
        if args[1:3] == ['dump', 'badging']:
            role = Path(args[3]).name.split('-')[0]
            version = bad if role == 'app' and bad else release[0]
            output = f"package: name='org.marianaplayer.{role}' versionCode='{release[1]}' versionName='{version}'"
        else:
            assert args[0:2] == ['java', '-jar'] and args[3:5] == ['dump', 'manifest'] and args[-1] == '--module=base'
            role = Path(args[5].removeprefix('--bundle=')).name.split('-')[0]
            output = (f'<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="org.marianaplayer.{role}" '
                      f'android:versionCode="{release[1]}" android:versionName="{release[0]}"/>')
        return subprocess.CompletedProcess(args, 0, stdout=output)

    monkeypatch.setattr(verify.subprocess, 'run', reader)
    return calls


def test_android_inspects_each_package_and_its_resources(build, monkeypatch):
    root, release = build
    make_android(root)
    calls = install_manifest_reader(monkeypatch, release)
    entries = verify.verify_android(root, release, Path('aapt2'), Path('bundletool.jar'))
    assert len(calls) == len(entries) == 4
    assert all(row['sha256'] == hashlib.sha256((root / row['path']).read_bytes()).hexdigest() for row in entries)


@pytest.mark.parametrize(('stale', 'bad', 'reason'), [
    (True, None, 'expected one assets/release-info'),
    (False, '1.2.2', 'packaged application ID, versionName or versionCode'),
])
def test_android_checks_wear_resources_and_apk_metadata(build, monkeypatch, stale, bad, reason):
    root, release = build
    make_android(root, stale=stale)
    install_manifest_reader(monkeypatch, release, bad=bad)
    with pytest.raises(ValueError, match=reason):
        verify.verify_android(root, release, Path('aapt2'), Path('bundletool.jar'))


def test_embedded_metadata_cannot_override_canonical_version(build):
    root, release = build
    (root / 'build/web-player/release-info.json').write_text('{"version":"old","mobile_build":true}', encoding='utf-8')
    make_apple(root, release)
    with pytest.raises(ValueError, match=r'metadata differs from version\.json'):
        verify.verify_apple(root, release)


def test_bundle_manifest_resolves_android_namespace(build, monkeypatch):
    root, release = build
    make_android(root)
    reader = install_manifest_reader(monkeypatch, release)
    original = verify.subprocess.run

    def altered(args, **kwargs):
        output = original(args, **kwargs)
        if args[0] == 'java':
            output.stdout = output.stdout.replace('android:versionCode="7"', 'android:versionCode="6"')
        return output

    monkeypatch.setattr(verify.subprocess, 'run', altered)
    with pytest.raises(ValueError, match=r'app-release\.aab'):
        verify.verify_android(root, release, Path('aapt2'), Path('bundletool.jar'))
    assert len(reader) == 2
