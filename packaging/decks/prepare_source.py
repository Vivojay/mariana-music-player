"""Prepare the native loader and companion branding on the pinned Mixxx source."""

import sys
from pathlib import Path

from package_skins import bundle_skins

APP = "Mariana Decks"
COPYRIGHT = "Original DJ engine and application based on Mixxx 2.5.6. See LICENSE."
MARK = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
    '<rect x="3" y="3" width="94" height="94" rx="19" fill="#18304b"/>'
    '<circle cx="34" cy="50" r="18" fill="none" stroke="#c9eeff" stroke-width="5"/>'
    '<circle cx="66" cy="50" r="18" fill="none" stroke="#53ccb1" stroke-width="5"/>'
    '<circle cx="34" cy="50" r="4" fill="#c9eeff"/>'
    '<circle cx="66" cy="50" r="4" fill="#53ccb1"/></svg>\n'
)


def replace(path: Path, old: bytes, new: bytes) -> None:
    contents = path.read_bytes()
    if b"\r\n" in contents:
        old = old.replace(b"\n", b"\r\n")
        new = new.replace(b"\n", b"\r\n")
    if contents.count(old) != 1:
        raise ValueError(f"Cannot apply audited companion source change to {path}")
    path.write_bytes(contents.replace(old, new))


def prepare(source: Path) -> None:
    bundle_skins(source / "res/skins")
    main_window = source / "src/mixxxmainwindow.cpp"
    include = b'#include "library/library_prefs.h"\n'
    replace(main_window, include, include + b'#include "mariana_live_loader.h"\n')
    start_auto_dj = b"    // Start Auto DJ if the cmdline arg is passed.\n"
    replace(main_window, start_auto_dj,
            b"    mariana::startLiveLoader(this,\n"
            b"            m_pCoreServices->getSettings()->getSettingsPath(),\n"
            b"            pPlayerManager.get(),\n"
            b"            m_pCoreServices->getLibrary().get());\n\n" + start_auto_dj)
    for name in ("mariana_live_loader.h", "mariana_deck_controls.h"):
        header = Path(__file__).with_name(name)
        (main_window.parent / name).write_bytes(header.read_bytes())
    replace(source / "src/util/versionstore.cpp",
            b'const QString kMixxx = QStringLiteral("Mixxx");',
            b'const QString kMixxx = QStringLiteral("Mariana Decks");')
    replace(source / "src/util/cmdlineargs.cpp",
            b'                  QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation)\n'
            b'                          .append("/"))',
            b'#ifdef Q_OS_WIN\n'
            b'                  QDir(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation))\n'
            b'                          .filePath(QStringLiteral("Mixxx/")))\n'
            b'#elif defined(Q_OS_MACOS)\n'
            b'                  QDir::homePath().append("/Library/Application Support/Mariana Decks/"))\n'
            b'#else\n'
            b'                  QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation)\n'
            b'                          .append("/"))\n'
            b'#endif')
    replace(source / "src/main.cpp", b'QCoreApplication::setOrganizationDomain("mixxx.org");',
            b'QCoreApplication::setOrganizationDomain("github.com/Vivojay");')
    splash_name = "mariana-decks-splash.svg"
    splash = Path(__file__).with_name(splash_name)
    (source / "res/images" / splash_name).write_bytes(splash.read_bytes())
    launch_resource = b'        <file>images/mixxx-icon-logo-symbolic.svg</file> <!-- default launch image -->\n'
    replace(source / "res/mixxx.qrc", launch_resource,
            launch_resource + f"        <file>images/{splash_name}</file>\n".encode("ascii"))
    # A skin may set its own launch image. Set the image on the label so that
    # the skin's remaining styles, including the progress bar, still apply.
    launch_label = b"    QLabel *label = new QLabel(this);\n"
    replace(source / "src/skin/legacy/launchimage.cpp", launch_label,
            launch_label + (
                f'    label->setStyleSheet(QStringLiteral("image: url(:/images/{splash_name});"));\n'
            ).encode("ascii"))
    rc = source / "src/mixxx.rc"
    replace(rc, b'IDI_ICON1               ICON    DISCARDABLE     "res/images/icons/ic_mixxx.ico"',
            b'// The application has its own window icon and inherits no upstream executable icon.')
    replace(rc, b'#define VER_PRODUCTNAME_STR         "Mixxx\\0"',
            b'#define VER_PRODUCTNAME_STR         "Mariana Decks\\0"')
    replace(rc, b'#define VER_FILEDESCRIPTION_STR     "Mixxx digital DJ software"',
            b'#define VER_FILEDESCRIPTION_STR     "Mariana Decks DJ companion"')
    replace(rc, b'#define VER_COMPANYNAME_STR         "The Mixxx Development Team"',
            b'#define VER_COMPANYNAME_STR         "Mariana Decks contributors"')
    for asset in (
        "res/images/icons/scalable/apps/mixxx.svg",
        "res/images/mixxx_logo.svg",
        "res/images/mixxx-icon-logo-symbolic.svg",
        "res/images/mixxx-icon-logo-christmas.svg",
    ):
        path = source / asset
        if not path.is_file():
            raise ValueError(f"Expected branded asset is missing: {path}")
        path.write_text(MARK, encoding="utf-8")
    (source / "README-Mariana-Decks.md").write_text(
        f"# {APP}\n\n{COPYRIGHT}\n\n"
        "This independent companion adds an opt-in local track loader and distinct product branding.\n"
        "It is maintained separately from the upstream project.\n\n"
        "Build it on Windows x64 with Visual Studio 2022 C++ tools and Python 3.12. "
        "Open the x64 Native Tools prompt and run windows-build.cmd from this source directory. "
        "The script uses the pinned build environment in tools/windows_buildenv.bat.\n\n"
        "The upstream license and notices remain in LICENSE. Contributor attribution is available "
        "in the app and upstream source.\n\n"
        "Choose Mariana Studio or Mariana Dreamscape under Preferences > Interface > Skin. "
        "Skin credits and licenses are in their respective skins folders.\n\n"
        "This companion uses the existing Windows Mixxx settings directory so the "
        "user keeps their controller mappings, audio setup, and library. Close the "
        "stock application before opening this build.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
