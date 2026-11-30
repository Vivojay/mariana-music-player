"""Inspect the mobile preview packages before publication and record their SHA-256 digests."""

import argparse
import hashlib
import json
import plistlib
import re
import shlex
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import IO
from zipfile import BadZipFile, ZipFile

from tools.build_web_player import ROOT, release_versions


def _stream_sha256(stream: IO[bytes]) -> str:
    digest = hashlib.sha256()
    while block := stream.read(1024 * 1024):
        digest.update(block)
    return digest.hexdigest()


def sha256(path: Path) -> str:
    with path.open('rb') as file:
        return _stream_sha256(file)


def android_manifest(path: Path, aapt2: Path, bundletool: Path):
    if path.suffix == '.apk':
        result = subprocess.run([aapt2, 'dump', 'badging', path], check=True, capture_output=True, encoding='utf-8')
        for line in result.stdout.splitlines():
            if line.startswith('package: '):
                fields = dict(field.split('=', 1) for field in shlex.split(line[9:]) if '=' in field)
                return fields['name'], fields['versionName'], fields['versionCode']
        raise ValueError(f'{path.name}: missing APK package declaration')
    result = subprocess.run(
        ['java', '-jar', bundletool, 'dump', 'manifest', f'--bundle={path}', '--module=base'],
        check=True, capture_output=True, encoding='utf-8',
    )
    manifest = ET.fromstring(result.stdout)
    android = '{http://schemas.android.com/apk/res/android}'
    if manifest.tag != 'manifest':
        raise ValueError(f'{path.name}: missing app bundle manifest')
    return manifest.attrib['package'], manifest.attrib[android + 'versionName'], manifest.attrib[android + 'versionCode']


def verify_payload(package: ZipFile, prefix: str, inputs: dict[str, Path], release: tuple[str, int]):
    counts = Counter(package.namelist())
    for name, source in inputs.items():
        member = prefix + name
        if counts[member] != 1:
            raise ValueError(f'{package.filename}: expected one {member} resource')
        with package.open(member) as handle:
            if _stream_sha256(handle) != sha256(source):
                raise ValueError(f'{package.filename}: {member} differs from the build input')
    metadata = json.loads(package.read(prefix + 'release-info.json'))
    if (not isinstance(metadata, dict) or type(metadata.get('mobile_build')) is not int
            or (metadata.get('version'), metadata['mobile_build']) != release):
        raise ValueError(f'{package.filename}: embedded release metadata differs from version.json')


def resources(root: Path):
    web = root / 'build/web-player'
    phone = {path.relative_to(web).as_posix(): path for path in web.rglob('*') if path.is_file()}
    for required in ('index.html', 'player.js', 'sw.js', 'release-info.json'):
        if required not in phone:
            raise ValueError(f'Build the web player first: {required} is missing')
    watch = {
        'release-info.json': web / 'release-info.json',
        'theme_presets.json': root / 'mariana/theme_presets.json',
        'practice-duet.json': root / 'res/karaoke/practice-duet.json',
        'practice-duet.wav': root / 'res/karaoke/practice-duet.wav',
    }
    return phone, watch


def inventory_entry(root: Path, path: Path, product_id: str, kind: str) -> dict:
    return {'path': path.relative_to(root).as_posix(), 'application_id': product_id, 'kind': kind,
            'size_bytes': path.stat().st_size, 'sha256': sha256(path)}


def verify_android(root: Path, release: tuple[str, int], aapt2: Path, bundletool: Path):
    phone, watch = resources(root)
    watch['release-info.json'] = root / 'version.json'
    entries = []
    for module, inputs in (('app', phone), ('wear', watch)):
        product_id = 'org.marianaplayer.' + module
        outputs = root / 'mobile/android' / module / 'build/outputs'
        for kind, path, prefix in (
            ('debug-apk', outputs / 'apk/debug' / f'{module}-debug.apk', 'assets/'),
            ('release-aab', outputs / 'bundle/release' / f'{module}-release.aab', 'base/assets/'),
        ):
            if android_manifest(path, aapt2, bundletool) != (product_id, release[0], str(release[1])):
                raise ValueError(f'{path.name}: unexpected packaged application ID, versionName or versionCode')
            with ZipFile(path) as package:
                verify_payload(package, prefix, inputs, release)
            entries.append(inventory_entry(root, path, product_id, kind))
    return entries


def verify_apple(root: Path, release: tuple[str, int]):
    phone, watch = resources(root)
    entries = []
    for product, inputs, folder in (('Phone', phone, 'web-player/'), ('Watch', watch, '')):
        product_id = 'org.marianaplayer.' + product.lower()
        path = root / 'mobile/apple' / f'Mariana{product}-simulator.zip'
        app = f'Mariana{product}.app/'
        with ZipFile(path) as package:
            plist_path = app + 'Info.plist'
            if package.namelist().count(plist_path) != 1:
                raise ValueError(f'{path.name}: expected one packaged Info.plist')
            info = plistlib.loads(package.read(plist_path))
            expected = {
                'CFBundleIdentifier': product_id, 'CFBundleShortVersionString': release[0].split('-')[0],
                'CFBundleVersion': str(release[1]),
                'CFBundleSupportedPlatforms': ['iPhoneSimulator' if product == 'Phone' else 'WatchSimulator'],
            }
            if product == 'Phone':
                expected['MarianaReleaseVersion'] = release[0]
            for key, value in expected.items():
                if info.get(key) != value:
                    raise ValueError(f'{path.name}: unexpected packaged {key}')
            verify_payload(package, app + folder, inputs, release)
        entries.append(inventory_entry(root, path, product_id, 'simulator-app-zip'))
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('platform', choices=('apple', 'android'))
    parser.add_argument('--revision', required=True, help='Full source commit used for this build')
    parser.add_argument('--inventory', required=True, type=Path)
    parser.add_argument('--aapt2', type=Path)
    parser.add_argument('--bundletool', type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', args.revision):
        parser.error('--revision requires a full commit hash')
    try:
        release = release_versions()
        if args.platform == 'android':
            if args.aapt2 is None or args.bundletool is None:
                parser.error('Android verification requires --aapt2 and --bundletool')
            artifacts = verify_android(ROOT, release, args.aapt2, args.bundletool)
        else:
            artifacts = verify_apple(ROOT, release)
        inventory = {'revision': args.revision, 'version': release[0], 'mobile_build': release[1], 'artifacts': artifacts}
        args.inventory.write_text(json.dumps(inventory, indent=2) + '\n', encoding='utf-8')
        print(f'Verified {len(artifacts)} packages. Inventory written to {args.inventory}')
    except (OSError, KeyError, ValueError, BadZipFile, ET.ParseError, plistlib.InvalidFileException,
            subprocess.CalledProcessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
