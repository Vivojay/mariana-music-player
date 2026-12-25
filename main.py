#################################################################################################################################
#
#           Mariana Player v0.7.0 dev
#     (Read help.md for help on commands)
#
#    Supported runtime: 64-bit Windows and CPython 3.12.
#    Install the locked dependencies from requirements.txt and run `python main.py`.
#    FFmpeg and FFprobe should be available on PATH for online media and metadata features.

# This app may take a LOT of time to load at first...
# Hence the loading prompt...

# Editor's Note: Make sure to brew a nice coffee beforehand... :)
#################################################################################################################################


# IMPORTS BEGIN #

import math
import sys
import threading
import time
from contextvars import ContextVar
from dataclasses import replace
from functools import lru_cache
from typing import TYPE_CHECKING, TypedDict, cast

if TYPE_CHECKING:
    from mariana.paired_companion import PairedCompanion

# Choose the first view before initializing audio, storage or the desktop.
_START_IN_TUI = False
if __name__ == '__main__':
    if sys.argv[1:2] == ['--mariana-tone-keys']:
        from mariana.tone_keys import main as run_tone_keys
        sys.exit(run_tone_keys(sys.argv[2:]))
    if sys.argv[1:2] == ['--mariana-fx-plugin']:
        from mariana.effect_plugin import main as render_fx_plugin
        sys.exit(render_fx_plugin(sys.argv[2:]))
    if sys.argv[1:2] == ['--mariana-mini']:
        from mariana.mini_widget import main as run_mini
        sys.exit(run_mini())
    if sys.argv[1:2] == ['--mariana-video-window']:
        from mariana.video_window import main as run_video_window
        sys.exit(run_video_window(sys.argv[2:]))
    import argparse
    import os

    parser = argparse.ArgumentParser(description='Start the Mariana music player.')
    parser.add_argument('view', nargs='?', choices=['tui'], help='open the terminal player immediately')
    parser.add_argument('--tui', action='store_true', help='open the terminal player immediately')
    parser.add_argument('--profile', metavar='NAME', help='open an existing listener profile for this run')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--workspace', metavar='NAME', help='create or reopen an isolated workspace for this listener')
    group.add_argument('--list-workspaces', action='store_true', help='list saved workspaces for this listener and exit')
    options = parser.parse_args()
    if options.profile is not None or options.workspace is not None or options.list_workspaces or 'MARIANA_WORKSPACE' in os.environ:
        from mariana.listener_profiles import ListenerWorkspaces
        from mariana.paths import discover_runtime_paths, runtime_paths
        if options.profile is not None:
            os.environ['MARIANA_PROFILE'] = options.profile
        if options.workspace is not None:
            os.environ['MARIANA_WORKSPACE'] = options.workspace
        try:
            if options.list_workspaces:
                listener = discover_runtime_paths(include_workspace=False)
                names = ListenerWorkspaces(listener.data / 'workspaces').names()
                print('\n'.join(names) or 'No saved workspaces for this listener.')
                sys.exit(0)
            runtime_paths()
        except ValueError as error:
            parser.error(str(error))
    _START_IN_TUI = options.tui or options.view == 'tui'
    if _START_IN_TUI and not (sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty()):
        parser.error('the TUI needs an interactive terminal for input and output')

_BOOT_TOTAL = 31
_STARTUP_NOTICES: list[str] = []


def _boot_notice(message, *cli_lines):
    """Keep recoverable direct-launch notices for the first unlocked workspace."""
    if _START_IN_TUI:
        _STARTUP_NOTICES.append(message)
    else:
        for line in cli_lines or (message,):
            if line is not None:
                print(line)


def _boot_progress(step, label=''):
    """Render one in-place, text-and-bar startup progress update."""
    if _START_IN_TUI:
        return
    width = 24
    completed = max(0, min(width, round(width * step / _BOOT_TOTAL)))
    bar = '#' * completed + '-' * (width - completed)
    print(
        f"Loaded {step}/{_BOOT_TOTAL} [{bar}] {step / _BOOT_TOTAL:>4.0%} {label:<18}",
        end='\r',
        flush=True,
    )


APP_BOOT_START_TIME = time.time();                  _boot_progress(1, 'core')

import os;                                          _boot_progress(2, 'paths')
# import itertools;                                   print("Loaded 3/31",  end='\r')

import re;                                          _boot_progress(3, 'matching')
_boot_progress(4, 'runtime')
_boot_progress(5, 'runtime')
import random as rand;                              _boot_progress(6, 'selection')
import importlib;                                   _boot_progress(7, 'extensions')
import terminal_colors as colored;                  _boot_progress(8, 'terminal')
import subprocess as sp;                            _boot_progress(9, 'processes')
import shutil
import restore_default;                             _boot_progress(10, 'configuration')
_boot_progress(11, 'configuration')
import json;                                        _boot_progress(12, 'storage')
import webbrowser;                                  _boot_progress(13, 'web links')
import tempfile
from pathlib import Path
from sqlite3 import Error as SQLiteError

from mariana.tls import enable_system_trust_store

SYSTEM_TRUST_STORE_ENABLED = enable_system_trust_store()

# import concurrent.futures;                          print("Loaded 15/31", end='\r')

import sounddevice;                                 _boot_progress(14, 'audio devices')
# from scipy.io.wavfile import read;                  print("Loaded 15/31", end='\r')
from mariana.terminal_io import secret_input as getpass;                        _boot_progress(15, 'prompts')
from url_validate import id_if_url_is_of_yt_format, url_is_valid; _boot_progress(16, 'URL validation')
from tabulate import tabulate as tbl;               _boot_progress(17, 'tables')
from ruamel.yaml import YAML;                       _boot_progress(18, 'settings')
from collections.abc import Iterable, Mapping;      _boot_progress(19, 'collections')
from logger import SAY;                             _boot_progress(20, 'logging')
from first_boot_welcome_screen import notify;       _boot_progress(21, 'first run')
from config_manager import load_system_settings, load_user_settings, save_user_settings
from mariana import playback_diagnostics
from mariana.albums import AlbumCatalog, AlbumError
from mariana.artwork import ArtworkState, create_artwork_manager
from mariana.explore import Explorer
from mariana.live_rooms import LiveRooms
from mariana.broadcast import BroadcastError, BroadcastState, IcecastBroadcaster
from mariana.chapters import normalize_chapters
from mariana.canonical_media import find_canonical_media, find_duplicate_favorites
from mariana.command_catalog import serialize_command_catalog
from mariana.effect_studio import EffectStudio
from mariana.extractor_urls import extractor_command, is_web_media_url, youtube_recording_id
from mariana.equalizer import EqualizerService, command_intent as equalizer_command_intent
from mariana.focus_mode import (
    FirebaseFocusTransport,
    FocusModeError,
    FocusModeService,
    FocusStateStore,
    focus_environment,
)
from mariana.discovery_schedule import MIXES, DiscoverySchedule
from mariana.commands import (
    DOWNLOAD_TYPOS,
    is_search_command,
    SearchAction,
    SearchMode,
    SearchScope,
    normalize_command,
    parse_search,
    search_rows,
)
from mariana.captions import CaptionError, CaptionPreferences
from mariana.command_parser import CommandSyntaxError, split_command
from mariana.collection_transfer import (
    CollectionTransferError,
    CollectionTransferService,
    TransferOperation,
    parse_transfer_request,
)
from mariana.credentials import CredentialError, CredentialStore
from mariana.database import MarianaDatabase
from mariana.desktop_control import DesktopControl
from mariana.discovery import DiscoverySelection
from mariana.entertainment_catalog import BY_ID as ENTERTAINMENT_ENTRIES
from mariana.entertainment_catalog import CatalogueReader, catalogue_details, search_catalogue
from mariana.download import DownloadError, download_media, prepare_download_target
from mariana.download_jobs import DownloadJobError, DownloadManager
from mariana.desktop_downloads import DesktopDownloads
from mariana.adhoc_identification import (
    DEFAULT_CAPTURE_SECONDS,
    MAX_CAPTURE_SECONDS,
    MIN_CAPTURE_SECONDS,
    AdHocIdentificationError,
    AdHocIdentificationService,
    CapturePhase,
)
from mariana.identity import AcoustIDClient, IdentificationService, LRCLIBClient, MusicBrainzClient, MIN_FINGERPRINT_SECONDS, IdentificationError, find_fpcalc
from mariana.homepage import (
    HOMEPAGE_CACHE_STATE_KEY, HomepageConfiguration, HomepageService, ListenBrainzFreshReleasesProvider,
    MusicNewsProvider, create_homepage_image_cache, official_destination_sections,
)
from mariana.homepage_events import FollowedShows
from mariana.lyrics_presentation import LyricsPresentationService
from mariana.library import LibraryCatalog, LibraryError
from mariana.library_service import LibraryProfilerService
from mariana.librivox import (
    API_INFO_URL as LIBRIVOX_API_INFO_URL,
    DEFAULT_LIMIT as LIBRIVOX_DEFAULT_LIMIT,
    LibrivoxCatalog,
    LibrivoxError,
)
from mariana.local_match import LocalMatchResult, LocalMatchStatus, LocalMediaMatcher
from mariana.loudness import LoudnessError, MissingRSGain, RSGainAnalyzer
from mariana.content_advisories import ADVISORY_USAGE, advisory_rows, save_listener_advisory
from mariana.recording_releases import album_details, lookup_album
from mariana.media_details import clean_component, flattened_details, format_file_size, format_probed_media_type, short_filename_plan, display_media_error, display_media_uri, normalized_provider_metadata
from mariana.media_removal import MediaRemovalError, MediaRemovalService
from mariana.models import (
    IdentityStatus,
    MediaCapabilities,
    MediaChapter,
    MediaRef,
    MediaSource,
    PlaybackSnapshot,
    PlaybackState,
    QueueStrategy,
    canonical_uri,
    has_durable_podcast_identity,
    truncate_display_cells,
)
from mariana.navigation import NavigationContext, NavigationEntry, NavigationScope, parse_navigation, parse_relative_reference
from mariana.occasions import banner_line, configured_country, desktop_verse, detect_country, occasion_greeting, occasion_palette, prewarm_occasion_calendars, validate_region, visual_occasion
from mariana.output_devices import OutputDeviceError, default_output_device
from mariana.output_targets import OutputTargetError, bind_output_target
from mariana.artist_watch import following, run_artist_command
from mariana.speech_capture import SpeechCapture, show_live
from mariana.karaoke import KaraokeSession, USAGE as KARAOKE_USAGE, read_score
from mariana.online_loudness import OnlineLoudnessAnalyzer
from mariana.online_prefetch import OnlinePrefetch, matches_filter
from mariana.paths import initialize_runtime_paths
from mariana.platform import PlatformCapabilityError, open_path, reveal_path
from mariana.playlists import PlaylistError, PlaylistStore
from mariana.playback_resume import PlaybackResumeTracker
from mariana.theme_palette import PRESETS as THEME_PALETTES, active_theme, ansi_foreground, change_theme, resolved_theme, saved_colors
from mariana.playback_status import (
    FavoriteStatusProjection,
    PlaybackChapterProjection,
    PlaybackPolicyProjection,
    PlaybackStatusProjection,
    project_playback_status,
)
from mariana.playback import BYTES_PER_FRAME, SAMPLE_RATE, PlaybackError, find_executable
from mariana.playback_events import LocalPlaybackEvents, Scaling
from mariana.play_regions import (
    PlayRegionError,
    PlayRegionStore,
    format_region_time,
    parse_region_time,
)
from mariana.preferences import MediaPreferences, PreferenceEntry, PreferenceState
from mariana.presence import PresenceCoordinator, PresencePrivacyMode, sanitize_presence_text
from mariana.queueing import PersistentQueue, QueueError
from mariana.radio import RadioCatalog, RadioError
from mariana.seek import SeekSyntaxError, parse_seek_target
from mariana.recipe_queue import restore_snapshot as restore_recipe_queue_snapshot
from mariana.session_recipes import RecipeError
from mariana.session_service import SessionRecipeService
from mariana.sleep_timer import SleepAction, SleepTimer, parse_duration
from mariana.sources import FailureCode, MediaFailure, ResolvedMedia
from mariana.station import StationError, StationManager
from mariana.stems import StemError, StemInput, StemService, parse_stem_selection
from mariana.tones import TONE_HELP, parse_tone, render_tone
from mariana import tone_procedures, tone_keys
from mariana.clips import ClipSession
from mariana.strudel_projects import (
    MAX_CODE_BYTES as STRUDEL_MAX_CODE_BYTES,
    MAX_PREVIEW_SECONDS as STRUDEL_MAX_PREVIEW_SECONDS,
    MAX_PROJECTS as STRUDEL_MAX_PROJECTS,
    StrudelProjectError,
    StrudelProjectStore,
    render_portable,
)
from mariana.tag_commands import TagCommandService
from mariana.tags import TagError, TagStore
from mariana.station_discovery import StationDiscovery, StationSeedError
from mariana.setup import SetupStateError, SetupStateStore
from mariana.tool_setup import install_setup_tools, discover_media_tools, persist_media_tools, setup_media_tools, executable_version
from mariana.toolchain import ToolchainError, ToolchainManager, find_javascript_runtime
from mariana.user_state import load_user_data, write_user_data_atomic
from mariana.version import __version__
from mariana.cli_video import CliVideoError, CliVideoWindow
from mariana.video import LocalVideo, VideoUnavailable, presentation_arguments
from mariana.video_detection import model_path as detection_model_path, runtime_available as detection_runtime_available
from mariana.video_filters import PRESETS as VIDEO_FILTERS
from mariana.integrations.discord_presence import (
    DiscordPresenceFailureCode,
    DiscordPresencePublisher,
)
from recommendation_engine import Candidate, RecommendationEngine
from runtime_check import PLAYBACK_PREREQUISITE_ERRORS, check_runtime, format_runtime_report
from beta.mediadl import media_DL
from beta.youtube_media import YouTubeError, media_info, parse_browser_profile, resolve_stream, youtube_error_message
_boot_progress(22, 'media services')

online_streaming_ext_load_error = 0
comtypes_load_error = False # Made available after fix from comtypes issue #244, #180
                            # Previously: comtypes_load_error = True
lyrics_ext_load_error = 0
REDDIT_RETIRED_MESSAGE = (
    "Reddit live sessions (RPAN) have been retired and are no longer available in Mariana Player."
)

# try:
#     import librosa
#     print("Loaded 23/31",  end='\r') # Time taking import (Sometimes, takes ages...)
# except ImportError:
#     print("[WARN] Could not load music computation extension...")
#     print("[WARN] ...Skipped 23/31")

CURDIR = os.path.dirname(os.path.realpath(__file__))
os.chdir(CURDIR)
RUNTIME_PATHS = initialize_runtime_paths()
SOUND_CACHE_PATH = RUNTIME_PATHS.state('data', 'snd_files.json')
LYRICS_TEXT_PATH = RUNTIME_PATHS.temporary / 'lyrics.txt'
LYRICS_HTML_PATH = RUNTIME_PATHS.temporary / 'lyrics.html'

from beta import ffmpeg_player as vas

_boot_progress(23, 'playback')

try:
    YT_query = importlib.import_module("beta.YT_query")
    _boot_progress(24, 'YouTube')
except ImportError:
    _boot_notice("The online streaming extension could not be loaded.",
                 "[INFO] Could not load online streaming extension..." if not online_streaming_ext_load_error else None,
                 "[INFO] ...Skipped 25/31")

try:
    from beta.IPrint import IPrint, blue_gradient_print, cols, loading
    _boot_progress(25, 'display')
except ImportError:
    lyrics_ext_load_error = 1
    _boot_notice("The coloured print extension could not be loaded.",
                 "[INFO] Could not load coloured print extension...", "[INFO] ...Skipped 26/31")

try:
    from lyrics_provider import get_lyrics
    _boot_progress(26, 'lyrics')
except ImportError:
    _boot_notice("The lyrics extension could not be loaded.", "[INFO] Could not load lyrics extension...",
                 "[INFO] ...Could not load online streaming extension..." if not lyrics_ext_load_error else None,
                 "[INFO] ...Skipped 27/31")

from lyrics_provider.detect_song import get_song_info

_boot_progress(27, 'identification')


try:
    from mariana.platform import get_master_volume, set_master_volume
    _boot_progress(28, 'system volume')
except Exception:
    comtypes_load_error = True
    SAY(visible=False, # global var `visible` hasn't been defined yet...
        log_message="comtypes load failed",
        display_message="", # ...because we don't want to display anything on screen to the user
        log_priority=2)

_boot_progress(29, 'platform')

try:
    from beta.podcasts import get_latest_podbean_data
    from beta.podcasts import vendors as pod_vendors
    _boot_progress(30, 'podcasts')
except Exception:
    _boot_notice("The podcast extension could not be loaded.",
                 "[INFO] Could not load podcast extension...", "[INFO] ...Skipped 31/31")

_boot_progress(31, 'opening profile')
if not _START_IN_TUI:
    print()

# IMPORTS END #


# TODO - Replace `err`s with `SAY`s
# TODO - Rename SAY to `err` or `errlogger`... in whole codebase?
# TODO - Add option to display type of error in display_message parameter of `SAY`
#        to print kind of log [ (debg)/(info)/(warn)/(fatl) ] ??

yaml = YAML(typ='safe')  # Allows for safe YAML loading

webbrowser.register_standard_browsers()

RUNTIME_PATHS.logs.mkdir(parents=True, exist_ok=True)

def create_required_files_if_not_exist(*files):
    for file in files:
        if not os.path.isfile(file):
            path = Path(file)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('w', encoding="utf-8") as _:
                pass


def clear_terminal():
    """Clear the visible terminal, scrollback, and cursor position consistently."""
    print('\033[2J\033[3J\033[H', end='', flush=True)


def _configured_discord_application_id(system_settings):
    """Return the public Discord application ID, preferring a developer override."""
    return (
        os.environ.get('MARIANA_DISCORD_APPLICATION_ID')
        or system_settings.get('system_settings', {}).get('discord_application_id')
    )


def _configured_presence_mode(settings):
    """Return a safe privacy mode for persisted settings."""
    value = settings.get('integrations', {}).get('discord', {}).get('presence', {}).get('mode', 'off')
    try:
        return PresencePrivacyMode(value)
    except (TypeError, ValueError):
        return PresencePrivacyMode.OFF


def _configured_desktop_close_behavior(settings):
    """Return the validated desktop close-button policy."""
    desktop_settings = settings.get('desktop')
    if not isinstance(desktop_settings, dict):
        return 'tray'
    value = desktop_settings.get('close button', 'tray')
    return value if value in {'tray', 'quit'} else 'tray'

create_required_files_if_not_exist(
    RUNTIME_PATHS.logs / 'history.log',
    RUNTIME_PATHS.logs / 'general.log',
)

SYSTEM_SETTINGS = load_system_settings()
SETUP_STORE = SetupStateStore(RUNTIME_PATHS)
try:
    FIRST_BOOT = SETUP_STORE.load().status != 'complete'
except SetupStateError:
    FIRST_BOOT = True
if os.environ.get('MARIANA_E2E') == '1' and os.environ.get('MARIANA_E2E_FIRST_BOOT') != '1':
    FIRST_BOOT = False

ISDEV = SYSTEM_SETTINGS['isdev'] # Useful as a test flag for new features

try:
    with RUNTIME_PATHS.library_file.open(encoding='utf-8') as logfile:
        paths = logfile.read().splitlines()
        paths = [path for path in paths if not path.startswith('#')]
        paths = list(set(paths))
except OSError:
    if not FIRST_BOOT:
        sys.exit("[INFO] Could not find lib.lib file. "
                 "Please create one and add desired source directories. Aborting program.")


def _startup_questions(title, action):
    if not _START_IN_TUI:
        return action()
    from mariana.setup_terminal import run_setup
    return run_setup(title, action, SETTINGS.get('appearance', {}))


def first_startup_greet(is_first_boot):
    global FIRST_BOOT, SOFT_FATAL_ERROR_INFO

    if is_first_boot:
        try:
            import first_boot_setup
            if SOFT_FATAL_ERROR_INFO := _startup_questions(
                'Set up Mariana', lambda: first_boot_setup.fbs(about=SYSTEM_SETTINGS, store=SETUP_STORE)
            ):
                SOFT_FATAL_ERROR_INFO = "User skipped startup"
            FIRST_BOOT = SETUP_STORE.load().status != 'complete'
            refresh_runtime_configuration(show_report=not _START_IN_TUI)
            reload_sounds(quick_load = False)
        except ImportError:
            sys.exit('[ERROR] Critical guide setup-file missing, please consider reinstalling this file or the entire program\nAborting Mariana Player. . .')

try:
    USER_DATA, invalid_user_data_backup = load_user_data(
        RUNTIME_PATHS.user_data,
        RUNTIME_PATHS.resource('user', 'user_data.yml') if RUNTIME_PATHS.can_import_legacy_state else None,
    )
    if invalid_user_data_backup is not None:
        _boot_notice(
            '[WARNING] Recovered empty or invalid user statistics; '
            f'the previous file was retained at {invalid_user_data_backup}'
        )
except OSError:
    SAY(visible=True,
        display_message = f'Encountered missing program file @{RUNTIME_PATHS.user_data}',
        log_message = 'User data file not found',
        log_priority = 1) # Log fatal crash
    sys.exit(1) # Fatal crash


def _configured_playback_events(settings):
    """Return validated, privacy-conservative local interaction settings."""
    section = settings.get('playback events')
    if not isinstance(section, dict):
        section = {}
    enabled = section.get('enabled', False)
    forwarding = section.get('forward to log', False)
    retention = section.get('retention days', 90)
    return {
        'enabled': enabled if type(enabled) is bool else False,
        'forward_to_log': forwarding if type(forwarding) is bool else False,
        'retention_days': retention
        if isinstance(retention, int) and not isinstance(retention, bool) and 1 <= retention <= 3650
        else 90,
    }


def _configured_homepage(settings):
    """Return independent, validated homepage visibility/network preferences."""
    return HomepageConfiguration.from_mapping(settings.get('homepage'))


def _configured_automatic_artwork(settings):
    """Return the opt-in automatic network-artwork preference."""
    artwork_settings = settings.get('artwork')
    if not isinstance(artwork_settings, dict):
        return False
    value = artwork_settings.get('automatic online retrieval', False)
    return value if type(value) is bool else False


CROSSFADE_DEFAULT_SECONDS = 5.0
CROSSFADE_MAX_SECONDS = 30.0


def _configured_crossfade_seconds(settings):
    """Return a bounded overlap duration while preserving an explicit zero."""
    playback_settings = settings.get('playback')
    if not isinstance(playback_settings, dict):
        return CROSSFADE_DEFAULT_SECONDS
    value = playback_settings.get('crossfade seconds', CROSSFADE_DEFAULT_SECONDS)
    if isinstance(value, bool):
        return 0.0
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return 0.0
    return seconds if math.isfinite(seconds) and 0 <= seconds <= CROSSFADE_MAX_SECONDS else 0.0


def _configured_focus_youtube_ids(settings, environment):
    """Return stable video identities, never transient resolver URLs."""
    section = settings.get('focus mode')
    configured = section.get('youtube ids', []) if isinstance(section, dict) else []
    values = list(configured) if isinstance(configured, list) else []
    values.extend(str(environment.get('MARIANA_FOCUS_YOUTUBE_IDS') or '').split(','))
    return [str(value).strip() for value in values if str(value).strip()]



def _emit_discovery_event(event, payload) -> None:
    """Adapt typed service callbacks to the existing best-effort desktop emitter."""
    DESKTOP_CONTROL.emit(event, dict(payload))


def _trusted_artwork_reference(media: MediaRef, resolved: ResolvedMedia | None) -> str | None:
    """Select resolver/provider artwork without trusting arbitrary URL metadata."""
    candidate = resolved.metadata.get('artwork') if resolved is not None else None
    if not candidate and media.source == MediaSource.PODCAST:
        candidate = media.resolver_data.get('artwork')
    if media.source not in {MediaSource.PODCAST, MediaSource.YOUTUBE, MediaSource.URL}:
        return None
    return str(candidate).strip() if isinstance(candidate, str) and candidate.strip() else None


def _artwork_active_media_changed(
    media: MediaRef | None,
    resolved: ResolvedMedia | None,
) -> None:
    """Bind presentation-only artwork work to the authoritative active media."""
    _remember_session_media(media)
    lookup = globals().get('_COVER_LOOKUP')
    previous = ARTWORK.projection().media_id if lookup else None
    if media is None:
        ARTWORK.clear()
    else:
        ARTWORK.activate(
            media.stable_id,
            projection_media_id=media.stable_id,
            local_path=media.original_uri if media.source == MediaSource.LOCAL else None,
            trusted_provider_url=_trusted_artwork_reference(media, resolved),
        )
    if previous and (media is None or previous != media.stable_id):
        lookup.retry_after_release(ARTWORK, previous)


_ARTWORK_SINK_REMOVE = None
_ARTWORK_OBSERVER_REVISION = 0


def _connect_artwork_controller() -> None:
    """Attach artwork observation whenever runtime configuration replaces the controller."""
    global _ARTWORK_SINK_REMOVE, _ARTWORK_OBSERVER_REVISION
    _ARTWORK_OBSERVER_REVISION += 1
    revision = _ARTWORK_OBSERVER_REVISION
    if _ARTWORK_SINK_REMOVE is not None:
        try:
            _ARTWORK_SINK_REMOVE()
        except Exception:
            pass
    controller = vas.controller

    def active_media_changed(media, resolved):
        if revision == _ARTWORK_OBSERVER_REVISION and controller is vas.controller:
            _artwork_active_media_changed(media, resolved)

    _ARTWORK_SINK_REMOVE = controller.add_active_media_sink(active_media_changed)


def _close_artwork_controller() -> None:
    """Detach the presentation observer before closing its owned artwork service."""
    global _ARTWORK_SINK_REMOVE, _ARTWORK_OBSERVER_REVISION
    _ARTWORK_OBSERVER_REVISION += 1
    remove = _ARTWORK_SINK_REMOVE
    _ARTWORK_SINK_REMOVE = None
    try:
        if remove is not None:
            remove()
    finally:
        ARTWORK.close()
SETTINGS = load_user_settings()
prewarm_occasion_calendars(SETTINGS)
# Serialize shared settings persistence from terminal and desktop requests.
_SETTINGS_WRITE_LOCK = threading.RLock()


def _persist_equalizer_configuration(value):
    with _SETTINGS_WRITE_LOCK:
        # Save a new mapping first; a failed atomic save must not publish live changes.
        save_user_settings({**SETTINGS, 'equalizer': value}, RUNTIME_PATHS.settings)
        SETTINGS['equalizer'] = value

def _persist_caption_configuration(value):
    with _SETTINGS_WRITE_LOCK:
        save_user_settings({**SETTINGS, 'captions': value}, RUNTIME_PATHS.settings)
        SETTINGS['captions'] = value


YT_query.configure(
    browser_profile=SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile')
)

MEDIA_TOOLS = SETTINGS.get('media tools', {})
if MEDIA_TOOLS.get('javascript bin'):
    os.environ['MARIANA_JAVASCRIPT_RUNTIME'] = str(MEDIA_TOOLS['javascript bin'])
AUTOPLAY_ENABLED = bool(SETTINGS.get('playback', {}).get('autoplay', True))
TOOLCHAIN = ToolchainManager(RUNTIME_PATHS)
DATABASE = MarianaDatabase(RUNTIME_PATHS.database)
DATABASE.migrate_legacy_play_counts(RUNTIME_PATHS.user_data)
from mariana import listening_xp, paired_picture, studio_jobs, studio_view, voice_actions
from mariana.stream_engagement import StreamEngagement, describe_streams
STREAM_TIME = StreamEngagement(DATABASE, SAMPLE_RATE)
from mariana.chapter_likes import ChapterLikes
CHAPTER_LIKES = ChapterLikes(DATABASE)
KARAOKE = KaraokeSession(DATABASE)
PLAYBACK_EVENT_SETTINGS = _configured_playback_events(SETTINGS)
PLAYBACK_EVENTS = LocalPlaybackEvents(
    DATABASE,
    **PLAYBACK_EVENT_SETTINGS,
    log_sink=lambda message: SAY(visible=False, log_priority=3, log_message=message),
)
_SESSION_REPLAY_ACTIVE = threading.Event()
_SESSION_MEDIA_LOCK = threading.Lock()
_SESSION_MEDIA: dict[str, MediaRef] = {}
_SESSION_ACTIVE_ID: str | None = None
_SESSION_LAST_SETTINGS: dict | None = None


def _capture_committed_playback_event(**event):
    """Multicast one committed event; optional capture never breaks playback."""
    if event.get("action") == "play" and event.get("play_kind") == "start":
        STREAM_TIME.submit(event["stable_id"], event["session_id"], 0)
    accepted = False
    for sink in (PLAYBACK_EVENTS.capture, getattr(globals().get('SESSIONS'), 'capture_playback_event', None)):
        if sink is not None:
            try:
                accepted = bool(sink(**event)) or accepted
            except Exception:
                pass
    return accepted


def _remember_session_media(media):
    global _SESSION_ACTIVE_ID
    with _SESSION_MEDIA_LOCK:
        previous = _SESSION_ACTIVE_ID
        _SESSION_ACTIVE_ID = media.stable_id if media else None
        if media is not None:
            _SESSION_MEDIA.pop(media.stable_id, None)
            _SESSION_MEDIA[media.stable_id] = MediaRef.from_dict(media.to_dict())
            while len(_SESSION_MEDIA) > 512:
                _SESSION_MEDIA.pop(next(iter(_SESSION_MEDIA)))
    service = globals().get('SESSIONS')
    if media is None and previous is not None and service is not None:
        service.capture_stop(reason='automatic')
    if media is not None and _SESSION_REPLAY_ACTIVE.is_set():
        _set_current_media_state(media)


def _session_media(stable_id):
    """Worker-only catalog lookup; paths never enter the portable journal."""
    snapshot = vas.controller.snapshot()
    media = snapshot.media if snapshot.media and snapshot.media.stable_id == stable_id else None
    if media is None:
        media = PREFERENCES.media(stable_id)
    if media is None:
        media = next((item.media for item in QUEUE.items() if item.media.stable_id == stable_id), None)
    if media is None:
        with _SESSION_MEDIA_LOCK:
            media = _SESSION_MEDIA.get(stable_id)
    if media is not None:
        _ensure_media_playable(media)
        if PLAY_REGIONS.get(media) is not None:
            raise RecipeError('Preferred play regions are not supported by recipe replay yet')
    return media


def _session_queue_settings(settings):
    snapshot = QUEUE.export_snapshot()
    snapshot['state'].update({
        'repeat_mode': settings['repeat'], 'consume_mode': settings['consume'], 'autofill': settings['autofill'],
    })
    QUEUE.restore_snapshot(snapshot)


def _session_restore_queue(state, resolved):
    """Restore a validated hierarchy and its committed order in one transaction."""
    snapshot = restore_recipe_queue_snapshot(state, resolved)
    for key in state['queue']:
        _ensure_media_playable(resolved[key])
    QUEUE.restore_snapshot(snapshot)
    _emit_queue_desktop_state()


def _session_settings(queue_state):
    controller = vas.controller
    return {
        'repeat': queue_state.get('repeat_mode', 'off'),
        'consume': bool(queue_state.get('consume_mode')), 'autofill': bool(queue_state.get('autofill')),
        'crossfade_ms': round(controller.crossfade_seconds * 1000),
        'replaygain': {
            'enabled': controller.replaygain_enabled, 'mode': controller.replaygain_mode,
            'preamp_db': controller.replaygain_preamp_db,
            'prevent_clipping': controller.replaygain_prevent_clipping,
        },
    }


def _capture_session_queue():
    """Observe committed queue/settings changes, not raw input or diagnostic logs."""
    global _SESSION_LAST_SETTINGS
    service = globals().get('SESSIONS')
    if service is None or service.status()['state'] not in {'preparing', 'recording'}:
        return
    try:
        snapshot = QUEUE.export_snapshot()
        if _LOOP_OVERRIDE['mode'] != 'off' or _STEM_SELECTION['names'] or STATION.session() is not None:
            service.mark_unsupported()
            return
        state = snapshot['state']
        active = vas.controller.snapshot().media
        if active is not None and PLAY_REGIONS.get(active) is not None:
            service.mark_unsupported()
            return
        service.capture_queue_snapshot(snapshot)
        settings = _session_settings(state)
        previous = _SESSION_LAST_SETTINGS
        if previous is not None:
            for kind, data, old in (
                ('gain_settings', settings['replaygain'], previous['replaygain']),
                ('crossfade_settings', {'crossfade_ms': settings['crossfade_ms']},
                 {'crossfade_ms': previous['crossfade_ms']}),
                ('queue_settings', {key: settings[key] for key in ('repeat', 'consume', 'autofill')},
                 {key: previous[key] for key in ('repeat', 'consume', 'autofill')}),
            ):
                if data != old:
                    service.capture_settings(kind, data)
        _SESSION_LAST_SETTINGS = settings
    except Exception:
        service.mark_unsupported()


LOCAL_MATCHER = LocalMediaMatcher(DATABASE)
_LOCAL_COPY_HINTED_MEDIA_IDS: set[str] = set()
_LOCAL_COPY_HINT_LOCK = threading.Lock()
PREFERENCES = MediaPreferences(DATABASE)
PLAY_REGIONS = PlayRegionStore(DATABASE)
STRUDEL_PROJECTS = StrudelProjectStore(RUNTIME_PATHS.state('strudel', 'projects.json'))
REPLAYGAIN_SETTINGS = {
    **SETTINGS.get('replaygain', {}),
    **DATABASE.get_state('replaygain', {}),
}
LIVE_LEVELING_SETTINGS = {
    **SETTINGS.get('radio', {}).get('live leveling', {}),
    **DATABASE.get_state('radio_live_leveling', {}),
}
QUEUE = PersistentQueue(DATABASE)
_LOOP_LOCK = threading.RLock()
_LOOP_OVERRIDE = {
    'mode': 'off',
    'media_id': None,
    'title': None,
}
RADIO = RadioCatalog(DATABASE)
IDENTITY = IdentificationService(
    DATABASE,
    acoustid=AcoustIDClient(SETTINGS.get('identification', {}).get('acoustid api key')),
    musicbrainz=MusicBrainzClient(),
    lrclib=LRCLIBClient(),
    fpcalc_bin=MEDIA_TOOLS.get('fpcalc bin'),
)
RECOMMENDER = RecommendationEngine(
    DATABASE,
    exploration=SETTINGS.get('recommendations', {}).get('exploration', 0.10),
    mmr_lambda=SETTINGS.get('recommendations', {}).get('mmr diversity', 0.75),
    blocked=PREFERENCES.is_blocked,
)
ALBUMS = AlbumCatalog(
    DATABASE,
    musicbrainz=IDENTITY.musicbrainz,
    browser_profile=SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile'),
)
EXPLORER = Explorer(ALBUMS, IDENTITY.musicbrainz)
LIBRIVOX = LibrivoxCatalog()
DOWNLOADS = DownloadManager(
    DATABASE,
    artwork_lookup=lambda identity, url: ARTWORK.for_download(identity, url) if 'ARTWORK' in globals() else None,
    ffmpeg_bin=MEDIA_TOOLS.get('ffmpeg bin'),
    browser_profile=SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile'),
    on_update=lambda payload: DESKTOP_CONTROL.emit('download', payload),
)
DESKTOP_DOWNLOADS = DesktopDownloads(
    DOWNLOADS,
    lambda: Path(SETTINGS['download']['downloads folder']),
    ffmpeg_bin=MEDIA_TOOLS.get('ffmpeg bin'),
)
vas.configure(
    ffmpeg_bin=MEDIA_TOOLS.get('ffmpeg bin'),
    crossfade_seconds=_configured_crossfade_seconds(SETTINGS),
    catalog=RADIO,
    browser_profile=SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile'),
    replaygain=REPLAYGAIN_SETTINGS,
    live_leveling=LIVE_LEVELING_SETTINGS,
    play_region_provider=PLAY_REGIONS.get,
    playback_event_sink=_capture_committed_playback_event,
)
vas.controller.engagement_sink = STREAM_TIME.submit
ADHOC_IDENTIFICATION = AdHocIdentificationService(
    lambda media, pcm: IDENTITY.identify_pcm_window(media, pcm),
    on_update=lambda status: _adhoc_identification_update(status),
)
vas.controller.add_identification_sink(
    lambda samples, frames, media_id, session_id, decoder_token, position, mixed: ADHOC_IDENTIFICATION.offer(
        samples,
        frames,
        media_id=media_id,
        playback_session_id=session_id,
        decoder_token=decoder_token,
        start_position_seconds=position,
        mixed=mixed,
    )
)
vas.controller.add_active_media_sink(ADHOC_IDENTIFICATION.active_media_changed)
get_lyrics.configure(IDENTITY, vas.controller)
FX = EffectStudio(lambda: vas.controller, lambda: _video_executable('ffmpeg'),
                  RUNTIME_PATHS.state('fx', 'presets'),
                  notify=lambda view: DESKTOP_CONTROL.emit('fx-pulse', {'view': view}))
EQUALIZER = EqualizerService(lambda: vas.controller.equalizer, SETTINGS.get('equalizer'), _persist_equalizer_configuration)
DESKTOP_CONTROL = DesktopControl()


def _emit_lyrics(payload: dict[str, object], target: DesktopControl = DESKTOP_CONTROL) -> None:
    # A delayed resolver result belongs to the desktop that created this service.
    target.emit('lyrics', payload)


TIMED_LYRICS = LyricsPresentationService(
    IDENTITY, database=DATABASE, on_change=_emit_lyrics,
    permitted=lambda media: not _is_media_blocked(media),
    snapshot=lambda: vas.controller.snapshot(),
)
_FOCUS_ENVIRONMENT = focus_environment(RUNTIME_PATHS.resource('.env'))


def _notify_focus_recovery() -> None:
    _schedule_focus_recovery()


FOCUS_MODE = FocusModeService(
    FocusStateStore(RUNTIME_PATHS.state('focus-state.json')),
    transport=FirebaseFocusTransport(environment=_FOCUS_ENVIRONMENT),
    approved_youtube_ids=_configured_focus_youtube_ids(SETTINGS, _FOCUS_ENVIRONMENT),
    on_recovery=_notify_focus_recovery,
)
STEMS = StemService(RUNTIME_PATHS.state('cache', 'stems'), ffmpeg_bin=MEDIA_TOOLS.get('ffmpeg bin'))
_STEM_SELECTION = {'media_id': None, 'names': ()}


def _publish_video_state(payload: dict[str, object]) -> None:
    DESKTOP_CONTROL.emit('video', payload)


SESSIONS = SessionRecipeService(
    RUNTIME_PATHS.state('sessions'), playback=lambda: vas.controller, lookup_media=_session_media,
    restore_queue=_session_restore_queue, configure_queue=_session_queue_settings,
    set_replay_active=lambda active: _SESSION_REPLAY_ACTIVE.set() if active else _SESSION_REPLAY_ACTIVE.clear(),
)
PAIRED_COMPANION: 'PairedCompanion | None' = None


PLAYBACK_RESUME = PlaybackResumeTracker(
    DATABASE,
    lambda: vas.controller.snapshot(),
    lambda payload: DESKTOP_CONTROL.emit('resume-offer', payload),
)
_VIDEO_WINDOW_LOCK = threading.RLock()


def _cli_video_allowed():
    return visible and not _SESSION_REPLAY_ACTIVE.is_set() and FOCUS_MODE.allows_command(['video', 'open'])


def _cli_picture_closed():
    # A previous window's exit notification can arrive after a reopen.
    with _VIDEO_WINDOW_LOCK:
        if not CLI_VIDEO.is_open and not DESKTOP_CONTROL.enabled:
            try:
                VIDEO.request('audio')
            except VideoUnavailable:
                pass  # The presentation service can finish shutting down first.


def _video_executable(name):
    return find_executable(name, MEDIA_TOOLS.get('ffmpeg bin'))


CLI_VIDEO = CliVideoWindow(
    video_status=lambda: VIDEO.host_status(include_clock=True), cache=RUNTIME_PATHS.state('cache', 'video'),
    ffmpeg=lambda: _video_executable('ffmpeg'), on_close=_cli_picture_closed, allowed=_cli_video_allowed,
)
VIDEO = LocalVideo(
    RUNTIME_PATHS.state('cache', 'video'), lambda: vas.controller.snapshot(),
    _publish_video_state,
    resolve_video=lambda media, resolved: vas.controller.resolvers.resolve_video(
        media, resolved, terminal_picture=not DESKTOP_CONTROL.enabled),
    download_folder=lambda: _download_destination(),
    local_viewer=lambda: "electron" if DESKTOP_CONTROL.enabled else "cli",
    enabled=lambda: paired_picture.browser() is None and (DESKTOP_CONTROL.enabled or CLI_VIDEO.is_open),
    executable=_video_executable,
    youtube_cache_settings=SETTINGS.get('youtube video cache') if isinstance(SETTINGS.get('youtube video cache'), dict) else None,
    caption_preferences=CaptionPreferences(SETTINGS.get('captions'), _persist_caption_configuration),
)

_PRESENTATION_OBSERVER_REMOVERS = []
_PRESENTATION_OBSERVER_GENERATION = None


def _connect_video_controller() -> None:
    """Reconnect presentation observers when the authoritative controller changes."""
    global _PRESENTATION_OBSERVER_GENERATION
    _disconnect_video_controller()
    controller = vas.controller
    generation = object()
    _PRESENTATION_OBSERVER_GENERATION = generation

    def video_changed(media, resolved):
        if vas.controller is controller and _PRESENTATION_OBSERVER_GENERATION is generation:
            mode = VIDEO.activate(media, resolved)
            if paired_picture.browser() is not None or media is None or not _cli_video_allowed():
                return
            if DESKTOP_CONTROL.enabled:
                if mode == 'video' or (mode == 'auto' and VIDEO.auto_open_local(media)):
                    DESKTOP_CONTROL.emit('video-window', {'open': True})
                elif mode == 'audio':
                    DESKTOP_CONTROL.emit('video-window', {'open': False})
            elif (not CLI_VIDEO.is_open and (sys.platform != 'linux' or os.environ.get('DISPLAY'))
                    and VIDEO.auto_open_local(media)):
                threading.Thread(
                    target=_open_default_local_picture, args=(controller, media, generation),
                    name='mariana-auto-picture', daemon=True,
                ).start()

    def resume_changed(media, resolved):
        if vas.controller is controller and _PRESENTATION_OBSERVER_GENERATION is generation:
            PLAYBACK_RESUME.activate(media, resolved)

    _PRESENTATION_OBSERVER_REMOVERS.extend((
        controller.add_active_media_sink(video_changed),
        controller.add_active_media_sink(resume_changed),
    ))


def _open_default_local_picture(controller, media, generation):
    """Open the picture off the playback thread after confirming the selected video."""
    def current():
        return (vas.controller is controller and _PRESENTATION_OBSERVER_GENERATION is generation
                and controller.snapshot().media is media and VIDEO.auto_open_local(media))

    with _VIDEO_WINDOW_LOCK:
        if not current() or not _cli_video_allowed() or DESKTOP_CONTROL.enabled:
            return
        was_open = CLI_VIDEO.is_open
        try:
            CLI_VIDEO.open()
            if current():
                VIDEO.request('auto', expected_media=media)
            elif not was_open:
                CLI_VIDEO.close()
        except (CliVideoError, VideoUnavailable, PlaybackError, OSError):
            # The audio session is still valid. video status reports window startup errors.
            return


def _disconnect_video_controller() -> None:
    global _PRESENTATION_OBSERVER_GENERATION
    _PRESENTATION_OBSERVER_GENERATION = None
    while _PRESENTATION_OBSERVER_REMOVERS:
        _PRESENTATION_OBSERVER_REMOVERS.pop()()


_connect_video_controller()

ARTWORK = create_artwork_manager(
    RUNTIME_PATHS.state('cache', 'artwork'),
    automatic_online=_configured_automatic_artwork(SETTINGS),
    on_update=lambda payload: _emit_discovery_event('artwork', payload),
)
_connect_artwork_controller()
DISCORD_PRESENCE = DiscordPresencePublisher(
    _configured_discord_application_id(SYSTEM_SETTINGS)
)
PRESENCE_MODE = _configured_presence_mode(SETTINGS)
PRESENCE = PresenceCoordinator(
    vas.controller.snapshot,
    DISCORD_PRESENCE,
    mode=PRESENCE_MODE,
)
BROADCASTER = IcecastBroadcaster.from_settings(
    SETTINGS.get('broadcast', {}),
    ffmpeg_bin=MEDIA_TOOLS.get('ffmpeg bin'),
    credentials=CredentialStore(),
    on_update=lambda status: DESKTOP_CONTROL.emit('broadcast', status.to_dict()),
)
def _listener_details(snapshot):
    from mariana.room_mix import room_info
    return room_info(snapshot, DATABASE)


def _listener_rack():
    engine = vas.controller
    return FX.layers, engine.equalizer.reset_serial, engine.pulse.target


LIVE_ROOMS = LiveRooms(
    MEDIA_TOOLS.get('ffmpeg bin'), projection=_listener_details,
    source=_listener_rack, clock=lambda: vas.controller.snapshot(), occasion=lambda: visual_occasion(SETTINGS),
)
vas.controller.add_program_sink(LIVE_ROOMS.offer)
vas.controller.add_program_sink(BROADCASTER.offer)
vas.controller.add_metadata_sink(BROADCASTER.metadata)
SLEEP_TIMER = SleepTimer(
    vas.controller,
    on_update=lambda status: DESKTOP_CONTROL.emit('sleep', status.to_dict()),
)
STATION = StationManager(
    DATABASE,
    QUEUE,
    StationDiscovery(
        DATABASE,
        RECOMMENDER,
        browser_profile=SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile'),
    ),
    on_update=lambda payload: DESKTOP_CONTROL.emit('station', payload),
    pause_playback=vas.controller.pause,
    resume_playback=vas.controller.resume,
)
COMMAND_BUSY = threading.Event()
YOUTUBE_DOWNLOAD_JOBS: set[threading.Thread] = set()
YOUTUBE_DOWNLOAD_JOBS_LOCK = threading.Lock()


def start_youtube_download(download_parameters: dict) -> threading.Thread:
    """Run one yt-dlp job without launching another Mariana executable."""
    media_kind = "audio" if download_parameters.get("typ") == 0 else "video"

    def worker() -> None:
        try:
            status = media_DL(**download_parameters)
            if status == 4:
                SAY(
                    visible=globals().get("visible", True),
                    display_message=f"YouTube {media_kind} download completed.",
                    log_message=f"YouTube {media_kind} download completed",
                    log_priority=3,
                )
            elif status != 5:
                failures = {
                    0: "The configured download folder does not exist.",
                    1: "No download folder is configured.",
                    2: "The download-folder configuration is incomplete.",
                    3: "Mariana could not create its download directory.",
                }
                message = failures.get(status, f"YouTube {media_kind} download failed with status {status}.")
                SAY(
                    visible=globals().get("visible", True),
                    display_message=message,
                    log_message=message,
                    log_priority=2,
                )
        except Exception as error:
            message = f"YouTube {media_kind} download failed: {error}"
            SAY(
                visible=globals().get("visible", True),
                display_message=message,
                log_message=message,
                log_priority=2,
            )
        finally:
            with YOUTUBE_DOWNLOAD_JOBS_LOCK:
                YOUTUBE_DOWNLOAD_JOBS.discard(threading.current_thread())

    thread = threading.Thread(
        target=worker,
        name=f"mariana-youtube-{media_kind}-download",
        daemon=True,
    )
    with YOUTUBE_DOWNLOAD_JOBS_LOCK:
        YOUTUBE_DOWNLOAD_JOBS.add(thread)
    thread.start()
    return thread


# Variables
APP_BOOT_END_TIME = time.time()
EXIT_INFO = 0
FATAL_ERROR_INFO = None
SOFT_FATAL_ERROR_INFO = None
RECENTS_QUEUE = []
YOUTUBE_PLAY_TYPE = None

isplaying = False
currentsong = None  # No audio playing initially
ismuted = False
lyrics_saved_for_song = False
currentsong_length = None

songindex = -1

lyrics_window_note = "[Please close the lyrics window to continue issuing more commands...]"
current_media_type = None
_NAVIGATION_CONTEXT: NavigationContext | None = None
_LAST_SEARCH_CONTEXT: NavigationContext | None = None
_FIND_LIBRARY_REVISION = 0
_LAST_TAG_CONTEXT: NavigationContext | None = None
# Queue steps can each commit a cursor change; bound one CLI request even when
# repeat mode prevents the queue from ever reaching an end.
_MAX_QUEUE_NAVIGATION_STEPS = 100

RUNTIME_REPORT = check_runtime(
    MEDIA_TOOLS.get('ffmpeg bin'),
    MEDIA_TOOLS.get('fpcalc bin'),
    MEDIA_TOOLS.get('rsgain bin'),
)
if not FIRST_BOOT and not _START_IN_TUI:
    for runtime_message in format_runtime_report(RUNTIME_REPORT):
        print(f"[{runtime_message}]")
if RUNTIME_REPORT.errors and not FIRST_BOOT:
    FATAL_ERROR_INFO = "; ".join(RUNTIME_REPORT.errors)

"""
NO SUCH THING AS current_media_player now

random audio (optional repeat, no repeat by default)
log data about each audio path
    timestamp of play (int --> in unix time??)
    list of tags (str List)
    favourited? (bool)
    corrupted? (bool)
    blacklisted? (bool)
    duration played (int --> in ms)

    # Maybe
    estimated bpm
    estimated key/scale
"""

# Log levels from logger.py -> [Only for REF]
# logleveltypes = {0: "none", 1: "fatal", 2: "warn", 3: "info", 4: "debug"}

# From settings
enforce_os_requirement = SYSTEM_SETTINGS['system_settings']['enforce_os_requirement']

# Supported file extensions
# Progress is derived from PCM frames emitted to the output device.
supported_file_types = SYSTEM_SETTINGS["system_settings"]['supported_file_types']
max_wait_limit_to_get_song_length = SYSTEM_SETTINGS['system_settings']['max_wait_limit_to_get_song_length']
MAX_RECENTS_SIZE = SYSTEM_SETTINGS["system_settings"]['max_recents_size']

visible = SETTINGS['visible']
loglevel = SETTINGS.get('loglevel')
DEFAULT_EDITOR = SETTINGS.get('editor path')
FALLBACK_RESULT_COUNT = SETTINGS['display items count']['general']['fallback']
MAX_RESULT_COUNT = SETTINGS['display items count']['general']['maximum']
max_yt_search_results_threshold = SETTINGS['display items count']['youtube-search results']['maximum']

LIBRARY_SETTINGS = SETTINGS.get('library', {})


def _managed_library_roots():
    enabled = DATABASE.get_state(
        'library_include_downloads',
        SETTINGS.get('include music folder in library', True),
    )
    configured = SETTINGS.get('download', {}).get('downloads folder')
    if not enabled or not configured:
        return []
    root = Path(configured).expanduser()
    if SETTINGS.get('download', {}).get('make a separate mariana folder within "downloads folder"'):
        root /= SYSTEM_SETTINGS['system_settings']['mariana_dl_dir']
    return [(root, 'downloads')]


LIBRARY = LibraryCatalog(
    DATABASE,
    library_file=RUNTIME_PATHS.library_file,
    supported_extensions=supported_file_types,
    ffmpeg_bin=MEDIA_TOOLS.get('ffmpeg bin'),
    fpcalc_bin=MEDIA_TOOLS.get('fpcalc bin'),
    identity_service=IDENTITY,
    online_enrichment=LIBRARY_SETTINGS.get('online enrichment', False),
    rsgain_bin=MEDIA_TOOLS.get('rsgain bin') or TOOLCHAIN.resolve('rsgain'),
    analyze_loudness=bool(REPLAYGAIN_SETTINGS.get('enabled') and REPLAYGAIN_SETTINGS.get('analyze missing', True)),
    managed_roots=_managed_library_roots,
)


def refresh_runtime_configuration(*, show_report=False):
    """Apply setup-time tool paths to already-created services in this process."""
    global SETTINGS, MEDIA_TOOLS, RUNTIME_REPORT, FATAL_ERROR_INFO, AUTOPLAY_ENABLED
    global visible, loglevel, DEFAULT_EDITOR

    refreshed = load_user_settings()
    SETTINGS.clear()
    SETTINGS.update(refreshed)
    MEDIA_TOOLS = SETTINGS.setdefault('media tools', {})
    if MEDIA_TOOLS.get('javascript bin'):
        os.environ['MARIANA_JAVASCRIPT_RUNTIME'] = str(MEDIA_TOOLS['javascript bin'])
    AUTOPLAY_ENABLED = bool(SETTINGS.get('playback', {}).get('autoplay', True))
    visible = SETTINGS.get('visible', True)
    loglevel = SETTINGS.get('loglevel', 3)
    DEFAULT_EDITOR = SETTINGS.get('editor path')
    browser_profile = SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile')
    YT_query.configure(browser_profile=browser_profile)
    vas.configure(
        ffmpeg_bin=MEDIA_TOOLS.get('ffmpeg bin'),
        crossfade_seconds=_configured_crossfade_seconds(SETTINGS),
        catalog=RADIO,
        browser_profile=browser_profile,
        replaygain=REPLAYGAIN_SETTINGS,
        live_leveling=LIVE_LEVELING_SETTINGS,
        play_region_provider=PLAY_REGIONS.get,
        playback_event_sink=_capture_committed_playback_event,
    )
    vas.controller.engagement_sink = STREAM_TIME.submit
    _connect_online_audio()
    PLAYBACK_EVENTS.configure(**_configured_playback_events(SETTINGS))
    if equalizer_service := globals().get('EQUALIZER'):
        equalizer_service.restore_processor()
    if fx_service := globals().get('FX'):
        fx_service.restore_processor()
    _connect_video_controller()
    if artwork_service := globals().get('ARTWORK'):
        artwork_service.clear()
        artwork_service.set_automatic_online(_configured_automatic_artwork(SETTINGS))
        _connect_artwork_controller()
    if homepage_service := globals().get('HOMEPAGE'):
        homepage_configuration = _configured_homepage(SETTINGS)
        homepage_service.configure(
            show_on_startup=homepage_configuration.show_on_startup,
            online_enabled=homepage_configuration.online_enabled,
        )
    IDENTITY.fpcalc_bin = MEDIA_TOOLS.get('fpcalc bin')
    LIBRARY.ffmpeg_bin = MEDIA_TOOLS.get('ffmpeg bin')
    LIBRARY.fpcalc_bin = MEDIA_TOOLS.get('fpcalc bin')
    LIBRARY.rsgain = RSGainAnalyzer(MEDIA_TOOLS.get('rsgain bin'))
    RUNTIME_REPORT = check_runtime(
        MEDIA_TOOLS.get('ffmpeg bin'),
        MEDIA_TOOLS.get('fpcalc bin'),
        MEDIA_TOOLS.get('rsgain bin'),
    )
    FATAL_ERROR_INFO = '; '.join(RUNTIME_REPORT.errors) if RUNTIME_REPORT.errors else None
    if show_report:
        for runtime_message in format_runtime_report(RUNTIME_REPORT):
            print(f'[{runtime_message}]')
    return RUNTIME_REPORT


def ensure_managed_tool_migration():
    """Offer one versioned, default-yes repair for installations predating the full bundle."""
    bundle = 'official-tools-2026.07.1'
    if DATABASE.get_state('managed_tool_prompt_version') == bundle:
        return None
    status = discover_media_tools(SETTINGS)
    javascript = find_javascript_runtime(MEDIA_TOOLS.get('javascript bin'))
    if status.complete and javascript:
        DATABASE.set_state('managed_tool_prompt_version', bundle)
        return status
    if os.environ.get('MARIANA_E2E') == '1':
        return status

    def installation_error(error):
        IPrint(
            f'Managed tool installation failed: {error}. It will be offered again; '
            "use 'tools setup' for manual paths.",
            visible=visible or _START_IN_TUI,
        )
        if _START_IN_TUI:
            input('Press Enter to continue. ')

    def offer():
        print('\nMariana can install the missing verified media tools now (FFmpeg, fpcalc, rsgain, and Deno).')
        answer = input('Automatically download and configure them? [Y/n]: ').strip().casefold()
        while answer not in {'', 'y', 'yes', 'n', 'no'}:
            answer = input('Please enter Y or N [Y]: ').strip().casefold()
        if answer in {'n', 'no'}:
            DATABASE.set_state('managed_tool_prompt_version', bundle)
            IPrint("Skipped for this version; run 'tools setup' whenever you are ready.", visible=visible)
            return status, False
        try:
            configured = install_setup_tools(TOOLCHAIN, status, javascript, SETTINGS,
                                             progress=lambda message: IPrint(message, visible=visible))
            updated = discover_media_tools(configured)
            if not updated.complete or not find_javascript_runtime(configured.get('media tools', {}).get('javascript bin')):
                raise ToolchainError('one or more installed executables failed validation')
            persist_media_tools(updated, configured, paths=RUNTIME_PATHS)
            return updated, True
        except (ToolchainError, OSError) as error:
            installation_error(error)
            return status, False

    DESKTOP_CONTROL.emit('desktop-open', {'panel': 'console'})
    status, installed = _startup_questions('Set up media tools', offer)
    if installed:
        try:
            refresh_runtime_configuration(show_report=not _START_IN_TUI)
            DATABASE.set_state('managed_tool_prompt_version', bundle)
        except (ToolchainError, OSError) as error:
            _startup_questions('Set up media tools', lambda failure=error: installation_error(failure))
        else:
            if not _START_IN_TUI:
                IPrint('Managed media tools are ready.', visible=visible)
    return status

ONLINE_LOUDNESS = OnlineLoudnessAnalyzer(
    LIBRARY.loudness,
    controller_provider=lambda: vas.controller,
    resolvers_provider=lambda: vas.controller.resolvers,
    analyzer_provider=lambda: LIBRARY.rsgain,
    enabled_provider=lambda: vas.controller.replaygain_enabled,
)
ONLINE_PREFETCH = OnlinePrefetch(
    RUNTIME_PATHS.state('cache', 'prefetch'),
    resolvers_provider=lambda: vas.controller.resolvers,
)


_ONLINE_AUDIO_REMOVE = None
_ONLINE_AUDIO_GENERATION = None


def _disconnect_online_audio():
    global _ONLINE_AUDIO_REMOVE, _ONLINE_AUDIO_GENERATION
    _ONLINE_AUDIO_GENERATION = None
    remove, _ONLINE_AUDIO_REMOVE = _ONLINE_AUDIO_REMOVE, None
    if remove is not None:
        remove()


def _connect_online_audio():
    global _ONLINE_AUDIO_REMOVE, _ONLINE_AUDIO_GENERATION
    _disconnect_online_audio()
    controller = vas.controller
    controller.loudness_repository = LIBRARY.loudness
    generation = _ONLINE_AUDIO_GENERATION = object()

    def observe(media, resolved):
        if vas.controller is controller and _ONLINE_AUDIO_GENERATION is generation:
            ONLINE_LOUDNESS.observe(media, resolved)

    _ONLINE_AUDIO_REMOVE = controller.add_active_media_sink(observe)

    def cached_recording(media):
        # The look-ahead switch controls speculation, not reuse of complete recordings.
        if threading.current_thread().name == 'mariana-playback-complete':
            ONLINE_PREFETCH.wait_for_completion(media.stable_id, 3.0)
        return ONLINE_PREFETCH.complete_path_for(media)

    controller.offline_provider = cached_recording
    if complete := globals().get('_on_queue_item_complete'):
        controller.on_complete = complete


_connect_online_audio()
LIBRARY_SERVICE = LibraryProfilerService(
    LIBRARY,
    playback_state=lambda: vas.controller.snapshot().state,
    watch=LIBRARY_SETTINGS.get('watch', True),
    reconcile_seconds=LIBRARY_SETTINGS.get('reconcile hours', 6) * 60 * 60,
    network_poll_seconds=LIBRARY_SETTINGS.get('network poll seconds', 600),
    probe_workers=LIBRARY_SETTINGS.get('probe workers', 2),
    deep_workers=LIBRARY_SETTINGS.get('deep workers', 1),
)
MEDIA_REMOVAL = MediaRemovalService(DATABASE, LIBRARY, QUEUE, vas.controller)
MEDIA_REMOVAL.recover()

if not loglevel:
    restore_default.restore('loglevel', SETTINGS)
    loglevel = SETTINGS.get('loglevel')

# From last session info
cached_volume = 1  # Set as a factor between 0 to 1 times of max volume player volume

def OrderedSet(iterable):
    result = []
    [result.append(i) for i in iterable if i not in result]
    return result


# Flattens list of any depth
def flatten(values):
    for el in values:
        if isinstance(el, Iterable) and not isinstance(el, (str, bytes)):
            yield from flatten(el)
        else:
            yield el


# Function to extract files from folders recursively
def audio_file_gen(Dir, ext):
    for root, _dirs, files in os.walk(Dir):
        for filename in files:
            if os.path.splitext(filename)[1] == ext:
                yield os.path.join(root, filename)


_LIBRARY_VIEW_LOCK = threading.RLock()
_LIBRARY_SCAN_ID = None
_LIBRARY_MEMBERS = ()


def _publish_library(media, scan_id, *, fallback=(), background=False):
    """Publish one ordered snapshot for search, playback and the default queue."""
    global _sound_files, _sound_files_names_only, _sound_files_names_enumerated
    global _FIND_LIBRARY_REVISION, _LIBRARY_SCAN_ID, _LIBRARY_MEMBERS
    from mariana.queueing import DEFAULT_LIBRARY_ORIGIN

    members = tuple((item.stable_id, item.original_uri) for item in media)
    files = [path for _, path in members] if members else list(fallback)
    names = [os.path.splitext(os.path.basename(path))[0] for path in files]
    numbered = list(enumerate(names, 1))
    # A user-created queue or restored playlist has its own order.
    changed = False
    if not background or QUEUE.origin() == DEFAULT_LIBRARY_ORIGIN:
        changed = QUEUE.sync_library_defaults(media)
    _sound_files, _sound_files_names_only, _sound_files_names_enumerated = files, names, numbered
    _LIBRARY_MEMBERS, _LIBRARY_SCAN_ID = members, scan_id
    _FIND_LIBRARY_REVISION += 1
    return changed


def _refresh_scanned_library():
    """Adopt a completed scan on a new listing, never in the middle of numbered playback."""
    global _LIBRARY_SCAN_ID
    completed = getattr(LIBRARY, 'completed_scan_id', None)
    if not completed or completed == _LIBRARY_SCAN_ID or _SESSION_REPLAY_ACTIVE.is_set():
        return
    with _LIBRARY_VIEW_LOCK:
        scan_id, media = LIBRARY.scanned_media(_LIBRARY_SCAN_ID, _LIBRARY_MEMBERS)
        if media is None:
            _LIBRARY_SCAN_ID = scan_id
            return
        changed = _publish_library(media, scan_id, background=True)
    if changed:
        _emit_queue_desktop_state()


def reload_sounds(quick_load=True, full=False):
    global paths
    with _LIBRARY_VIEW_LOCK:
        fallback = []
        scan_id = LIBRARY.completed_scan_id
        media = LIBRARY.media_refs() if quick_load else []
        if quick_load and not media:
            if SOUND_CACHE_PATH.is_file() and not RUNTIME_PATHS.library_file.is_file():
                with SOUND_CACHE_PATH.open(encoding='utf-8') as fp:
                    fallback = json.load(fp)
            else:
                quick_load = False
        if not quick_load:
            if not RUNTIME_PATHS.library_file.is_file():
                SAY(visible=visible, log_message="Library file suddenly made unavailable",
                    display_message="Library file suddenly vanished -_-", log_priority=2)
                return
            LIBRARY.scan('full' if full else 'changed')
            paths = [root['path'] for root in LIBRARY.roots() if root['available']]
            scan_id = LIBRARY.completed_scan_id
            media = LIBRARY.media_refs()
        _publish_library(media, scan_id, fallback=fallback)
        if not quick_load or FIRST_BOOT:
            with SOUND_CACHE_PATH.open('w', encoding='utf-8') as fp:
                json.dump(_sound_files, fp)


reload_sounds(quick_load = not FIRST_BOOT) # First boot requires quick_load to be disabled,
                                           # other boots can do away with quick_loads :)
PREFERENCES.migrate_legacy(RUNTIME_PATHS.state('data', 'track-infos.yml'), LIBRARY)


def _home_saved_media(entry):
    media = PREFERENCES.media(entry.stable_id)
    if media is None and entry.source == MediaSource.LOCAL:
        info = LIBRARY.info(entry.stable_id)
        if info and info.get('state') == 'available' and info.get('canonical_path'):
            media = MediaRef(MediaSource.LOCAL, info['canonical_path'], stable_id=entry.stable_id, title=entry.label)
    return _indexed_local_playback_media(media) if media else None


def _home_recordings():
    from mariana.terminal_library import desktop_library_key

    current = vas.controller.snapshot().media
    entries = [(kind, media, label) for kind, media, label in [('current', current, 'Current media')] if media]
    entries.extend(
        ('favorite', media, entry.label) for entry in PREFERENCES.list(PreferenceState.FAVORITE, limit=4)
        if (media := _home_saved_media(entry)) is not None
    )
    entries.extend(('queue', queued.media, 'Queued media') for queued in QUEUE.items()[:4])
    return {
        'local:' + desktop_library_key(f'{kind}:{media.stable_id}')[:20]: (kind, media, label)
        for kind, media, label in entries
    }


def _homepage_local_content():
    """Project display text and opaque handles, keeping media URIs in the backend."""
    return {
        'library_count': len(LIBRARY.media_refs()),
        'favorite_count': len(PREFERENCES.list_rated()),
        'playlist_count': len(QUEUE.playlists.list()),
        'queue_count': len(QUEUE.items()),
        'items': [
            {'card_id': card_id, 'kind': kind, 'title': media.title or label,
             'subtitle': media.artist or media.source.value}
            for card_id, (kind, media, label) in _home_recordings().items()
        ],
    }


def _home_local_target(item_id):
    if item_id == 'local-summary:favorites':
        return (item_id, item_id) if PREFERENCES.list_rated(limit=1) else None
    if item_id.startswith('local:'):
        return (item_id, item_id) if item_id in _home_recordings() else None
    return None


HOMEPAGE = HomepageService(
    local_target=_home_local_target,
    configuration=_configured_homepage(SETTINGS),
    local_loader=_homepage_local_content,
    cache_load=lambda: DATABASE.get_state(HOMEPAGE_CACHE_STATE_KEY),
    cache_save=lambda payload: DATABASE.set_state(HOMEPAGE_CACHE_STATE_KEY, payload),
    additional_providers=(ListenBrainzFreshReleasesProvider(), MusicNewsProvider('Pitchfork'),
                          MusicNewsProvider('BrooklynVegan')),
    follows=lambda: following(DATABASE),
    shows=FollowedShows(DATABASE, lambda: os.environ.get('MARIANA_TICKETMASTER_API_KEY', '').strip()),
    image_cache=create_homepage_image_cache(RUNTIME_PATHS.state('cache', 'homepage')),
    on_update=lambda payload: _emit_discovery_event('homepage', payload),
)

SCHEDULE = DiscoverySchedule(DATABASE, RECOMMENDER, HOMEPAGE, lambda: FOCUS_MODE.allows_command(['home']))


@lru_cache(maxsize=1)
def _home_media_service():
    from mariana.home_media import HomeMedia
    return HomeMedia(HOMEPAGE)


def _home_media(item_id):
    if not FOCUS_MODE.allows_command(['home']):
        return {'ok': False}
    return _home_media_service().lookup(item_id)


CATALOGUE_READER = CatalogueReader()
DISCOVERY = DiscoverySelection(
    catalog=ALBUMS,
    source=HOMEPAGE.release_target,
    apply=lambda media, intent: _apply_discovery_selection(media, intent),
    unavailable=lambda media: _discovery_unavailable(media),
    on_update=lambda payload: _emit_discovery_event('discovery', payload),
    catalogue_choices=lambda identifier, cancelled: _catalogue_choices(identifier, cancelled),
)

if _sound_files_names_only == []:
    if loglevel in [3, 4]:
        IPrint("[INFO] All source directories are empty, you may and add more source directories to your library", visible=visible)
        IPrint("[INFO] To edit this library file (of source directories), refer to the `help.md` markdown file.", visible=visible)

def recents_queue_save(inf):
    """
    inf = {
        'yt_play_type': int,
        'type': int,
        'identity': (song_info_as_tuple) OR 'some/absolute/file/path',
    }
    inf is a dict of "yt_play_type" (applicable only for YT streams), "identity" and "type" of audio
    "identity" is a kind of unique locater for a audio. It can be a streaming url
    or the filepath of a locally streamed audio (as a string)

    Songs are pushed to the RECENTS_QUEUE and when it is full
    the oldest audios are removed first to clear space for the new ones

    RECENTS_QUEUE has a fixed size (determined by settings.yml)
    (max allowed value = 10,000,000 (1 Million) items)
    """

    global RECENTS_QUEUE, MAX_RECENTS_SIZE

    if current_media_type is None: # Playing local
        inf = [None, -1, inf]
    else:
        if current_media_type == 0:
            inf = [YOUTUBE_PLAY_TYPE, current_media_type, inf]
        else:
            inf = [None, current_media_type, inf]

    # Clear atleast 1 space for the new item
    if len(RECENTS_QUEUE) == MAX_RECENTS_SIZE:
        del RECENTS_QUEUE[0]

    # Store item in the newly cleared space
    RECENTS_QUEUE.append(inf)


def open_in_youtube(local_song_file_path):
    if local_song_detected_name := get_song_info(
        local_song_file_path, get_title_only=True
    ):
        _, youtube_search_query_url = YT_query.search_youtube(search=local_song_detected_name)
        webbrowser.open(youtube_search_query_url)
        return 0
    else:
        SAY(visible=visible,
            display_message = 'Could not detect the current audio',
            log_message = 'Could not detect the current audio',
            log_priority = 3)
        return 1


def _relative_media_reference(request):
    """Resolve a collection-relative target without moving its cursor or playback."""
    media = vas.controller.snapshot().media
    if media is None:
        raise ValueError('Relative media references require currently active media')
    context = None
    scope = request.scope
    if scope == NavigationScope.AUTO and _NAVIGATION_CONTEXT and _NAVIGATION_CONTEXT.matches(media):
        context = _NAVIGATION_CONTEXT
        if context.scope == NavigationScope.FAVORITES:
            context = _favorite_navigation_context(media)
        elif context.scope == NavigationScope.PLAYLIST:
            context = _playlist_navigation_context(context.name, media)
    if scope == NavigationScope.FAVORITES:
        context = _favorite_navigation_context(media)
    elif scope == NavigationScope.PLAYLIST:
        context = _playlist_navigation_context(request.scope_name, media)
    elif scope == NavigationScope.RESULTS:
        if _LAST_SEARCH_CONTEXT is None:
            raise ValueError('No search results are available for navigation')
        context = _bind_navigation_context(_LAST_SEARCH_CONTEXT, media)
    if context is not None:
        target = context.target(request.offset)
        if target is None:
            raise ValueError('Relative media reference is outside the collection')
        entry = target[1]
        if entry.media is None:
            raise ValueError('The referenced media is missing or unavailable')
        return entry.media
    if scope in {NavigationScope.AUTO, NavigationScope.QUEUE}:
        current = QUEUE.current()
        items = QUEUE.items()
        if current is not None and current.media.stable_id == media.stable_id:
            position = next((i for i, item in enumerate(items) if item.queue_id == current.queue_id), None)
            if position is not None:
                repeat = QUEUE.state().get('repeat_mode')
                target = position if repeat == 'one' else position + request.offset
                if repeat == 'all':
                    target %= len(items)
                if target not in range(len(items)):
                    raise ValueError('Relative media reference is outside the queue')
                return items[target].media
        if scope == NavigationScope.QUEUE:
            raise ValueError('Current media is not the active queue item')
    if media.source != MediaSource.LOCAL:
        raise ValueError('No ordered collection is available for current media')
    index = _library_song_index(media.original_uri)
    if not isinstance(index, int):
        raise ValueError('Current media is outside the indexed library')
    target_index = index + request.offset
    if target_index not in range(1, len(_sound_files) + 1):
        raise ValueError('Relative media reference is outside the library')
    return _library_media(target_index)


def _expand_relative_library_target(tokens):
    """Extend explicit library-target commands, not time/gain or preference signs."""
    if not tokens or tokens[0] not in {'path', 'open', 'play', 'block', 'unblock'}:
        return tokens
    request = parse_relative_reference(' '.join(tokens[1:]))
    if request is None:
        return tokens
    media = _relative_media_reference(request)
    if media.source != MediaSource.LOCAL:
        raise ValueError('This command requires a local library item; use media info for online media')
    index = _library_song_index(media.original_uri)
    if not isinstance(index, int):
        raise ValueError('The referenced media is outside the indexed library')
    return [tokens[0], str(index)]


def _media_from_argument(argument):
    relative = parse_relative_reference(argument)
    if relative is not None:
        return _relative_media_reference(relative)
    if argument.isnumeric() and int(argument) in range(1, len(_sound_files) + 1):
        return MediaRef(MediaSource.LOCAL, str(Path(_sound_files[int(argument) - 1]).resolve()))
    if Path(argument).is_file():
        return MediaRef(MediaSource.LOCAL, str(Path(argument).resolve()))
    if argument.startswith(('http://', 'https://')):
        source = MediaSource.YOUTUBE if any(host in argument for host in ('youtube.com', 'youtu.be')) else MediaSource.URL
        return MediaRef(source, argument, resolver_data={'youtube': source == MediaSource.YOUTUBE})
    raise QueueError(f'Not a library index, local path, or media URL: {argument}')


def _preference_media(media):
    if media and media.source == MediaSource.LOCAL:
        info = LIBRARY.info(media.original_uri)
        if info:
            return MediaRef(
                MediaSource.LOCAL,
                info['canonical_path'],
                stable_id=info['library_id'],
                title=(info.get('metadata') or {}).get('title') or media.title,
                artist=(info.get('metadata') or {}).get('artist'),
                album=(info.get('metadata') or {}).get('album'),
                duration=(info.get('metadata') or {}).get('duration') or media.duration,
                provenance='library',
                capabilities=media.capabilities,
                chapters=list(media.chapters),
            )
    return media


class PlaybackBlockedError(ValueError):
    """A safe refusal raised before a blocked item reaches playback."""


def _is_media_blocked(media):
    bound = _preference_media(media)
    if bound is None:
        return False
    if checker := getattr(PREFERENCES, 'is_blocked', None):
        return bool(checker(bound))
    getter = getattr(PREFERENCES, 'get', None)
    return bool(getter and getter(bound) == PreferenceState.BLOCKED)


def _ensure_media_playable(media):
    if _is_media_blocked(media):
        raise PlaybackBlockedError('Playback blocked for this media; use "unblock <library-index>" first')
    return media


def _blocked_label(value, media):
    return f'{value} [Blocked]' if _is_media_blocked(media) else value


def _media_rating(media):
    """Return a bounded rating while accepting pre-rating preference doubles."""
    bound = _preference_media(media)
    if bound is None:
        return 0
    if rating_getter := getattr(PREFERENCES, 'rating', None):
        try:
            return min(5, max(0, int(rating_getter(bound))))
        except (TypeError, ValueError):
            return 0
    return 0


def _is_media_favorite(media):
    bound = _preference_media(media)
    if bound is None:
        return False
    if checker := getattr(PREFERENCES, 'is_favorite', None):
        return bool(checker(bound))
    getter = getattr(PREFERENCES, 'get', None)
    return bool(getter and getter(bound) == PreferenceState.FAVORITE)


def _favorite_marker(media):
    """Return a heart only for a saved favourite, independently of stars."""
    return '♥' if _is_media_favorite(media) else ''


def _preference_markers(media):
    return _favorite_marker(media), '★' * _media_rating(media)


_ACTIVE_LISTING_STATES = {
    PlaybackState.RESOLVING,
    PlaybackState.BUFFERING,
    PlaybackState.PLAYING,
    PlaybackState.PAUSED,
    PlaybackState.SEEKING,
    PlaybackState.CROSSFADING,
}


def _active_media_marker(media):
    """Mark a listed item only when it is the authoritative active media."""
    if media is None:
        return ''
    try:
        snapshot = vas.controller.snapshot()
    except (AttributeError, RuntimeError):
        return ''
    active = getattr(snapshot, 'media', None)
    if active is None or getattr(snapshot, 'state', None) not in _ACTIVE_LISTING_STATES:
        return ''
    if active.stable_id == media.stable_id:
        return '▶'
    if active.source == media.source == MediaSource.RADIO:
        active_station = active.resolver_data.get('station_id')
        listed_station = media.resolver_data.get('station_id')
        if active_station and active_station == listed_station:
            return '▶'
    return ''


def _media_listing_fields(media):
    """Return path-free size/type columns for an available local media item."""
    if media is None or media.source != MediaSource.LOCAL:
        return '', ''
    info = None
    lookup = getattr(LIBRARY, 'info', None)
    if callable(lookup):
        for reference in (media.stable_id, media.original_uri):
            if not reference:
                continue
            try:
                info = lookup(reference)
            except (OSError, RuntimeError, SQLiteError, TypeError, ValueError):
                info = None
            if isinstance(info, Mapping):
                break
    if isinstance(info, Mapping) and info.get('state') not in (None, 'available'):
        return 'Unavailable', 'Unknown'
    metadata = info.get('metadata') if isinstance(info, Mapping) else None
    metadata = metadata if isinstance(metadata, Mapping) else {}
    size = info.get('size') if isinstance(info, Mapping) else None
    if size is None:
        try:
            size = Path(media.original_uri).stat().st_size
        except (OSError, RuntimeError, ValueError):
            pass
    return (
        format_file_size(size),
        format_probed_media_type(metadata.get('format'), metadata.get('codec')),
    )


_LISTING_ORDER_OPTIONS = frozenset({'o', 'desc'})


def _listing_selector(arguments):
    """Return the non-ordering portion of a list/recents command."""
    return [value for value in arguments if value.casefold() not in _LISTING_ORDER_OPTIONS]


def _listing_range(arguments):
    """Return an inclusive, one-based numeric listing range when one was supplied."""
    selector = ' '.join(_listing_selector(arguments)).strip()
    match = re.fullmatch(r'(\d+)\s*-\s*(\d+)', selector)
    return (int(match.group(1)), int(match.group(2))) if match else None


def _listing_regex(arguments):
    """Compile a case-insensitive title filter, including the all/* conveniences."""
    selector = ' '.join(_listing_selector(arguments)).strip()
    if selector.casefold() in {'all', '*'}:
        selector = '.*'
    if not selector:
        return None
    if len(selector) > 512:
        raise ValueError('List pattern must be 512 characters or fewer')
    try:
        return re.compile(selector, re.IGNORECASE)
    except re.error as error:
        raise ValueError(f'Invalid list regular expression: {error.msg}') from error


def _media_display_label(media: MediaRef | None, fallback: str | None = None) -> str:
    """Resolve a local display label without changing stored or playback identity."""
    if label := sanitize_presence_text(getattr(media, 'title', None)):
        return label
    candidates = []
    if media is not None and media.source == MediaSource.LOCAL:
        try:
            info = LIBRARY.info(media.original_uri or media.stable_id)
            if info is None and media.original_uri and media.stable_id != media.original_uri:
                info = LIBRARY.info(media.stable_id)
        except (OSError, RuntimeError, SQLiteError, TypeError, ValueError):
            info = None
        if info:
            candidates.append((info.get('metadata') or {}).get('title'))
            path = info.get('canonical_path')
            if info.get('state') == 'available' and isinstance(path, str) and info.get('library_id'):
                candidates.append(Path(path).stem)
        candidates.append(media.resolver_data.get('library_display_title'))
    candidates.append(fallback)
    for candidate in candidates:
        if label := sanitize_presence_text(candidate):
            return label
    if media is None:
        return 'Media'
    return {
        MediaSource.LOCAL: 'Local media',
        MediaSource.YOUTUBE: 'YouTube media',
        MediaSource.URL: 'Online media',
        MediaSource.PODCAST: 'Podcast',
        MediaSource.RADIO: 'Internet radio',
        MediaSource.RECOMMENDATION: 'Recommended media',
        MediaSource.CATALOG: 'Mariana catalog',
    }.get(media.source, 'Media')


def _scoped_search_media_label(media: MediaRef | None, fallback: str | None = None) -> str:
    """Use the shared display policy for collection search and navigation."""
    return _media_display_label(media, fallback)


def _preference_search_media(entry):
    """Recover stored preference media without requiring it to be playable."""
    media = PREFERENCES.media(entry.stable_id)
    if entry.source == MediaSource.LOCAL and entry.uri:
        try:
            local = _preference_media(
                MediaRef(
                    MediaSource.LOCAL,
                    entry.uri,
                    stable_id=entry.stable_id,
                    title=media.title if media else None,
                    artist=media.artist if media else None,
                    album=media.album if media else None,
                    duration=media.duration if media else None,
                    capabilities=media.capabilities if media else MediaCapabilities(downloadable=False),
                    resolver_data=dict(media.resolver_data) if media else {},
                    chapters=list(media.chapters) if media else [],
                    provenance=media.provenance if media else 'library',
                )
            )
        except (OSError, RuntimeError, TypeError, ValueError):
            local = None
        media = local or media
    elif media is None and entry.source is not None and entry.uri:
        media = MediaRef(
            entry.source,
            entry.uri,
            stable_id=entry.stable_id,
            title=entry.label,
            provenance='saved-preference',
        )
    return media


def _recent_listing_fields(index):
    """Return active/favourite/local facts for one reverse-chronological recent entry."""
    try:
        _play_type, media_player, identity = RECENTS_QUEUE[::-1][index]
        if media_player != -1 or not isinstance(identity, (list, tuple)) or len(identity) < 2:
            return '', '', '', '', ''
        path = identity[1]
        if not isinstance(path, str):
            return '', '', '', '', ''
        media = _preference_media(MediaRef(MediaSource.LOCAL, path))
        return _active_media_marker(media), *_preference_markers(media), *_media_listing_fields(media)
    except (IndexError, TypeError, ValueError):
        return '', '', '', '', ''


def _library_media(index):
    if index not in range(1, len(_sound_files) + 1):
        raise ValueError(f'Library number must be between 1 and {len(_sound_files)}')
    media = _preference_media(MediaRef(MediaSource.LOCAL, str(Path(_sound_files[index - 1]).resolve())))
    if media is None:
        raise ValueError(f'Library item #{index} is unavailable')
    return media


def _indexed_local_playback_media(media, *, queued=False):
    """Resolve catalog metadata and migrate existing queue occurrences only when requested."""
    if media is None or media.source != MediaSource.LOCAL:
        return media
    info = LIBRARY.info(media.original_uri)
    if not info or info.get('state') != 'available':
        return media
    metadata = info.get('metadata') or {}
    canonical_path = info.get('canonical_path')
    library_id = info.get('library_id')
    if not isinstance(canonical_path, str) or not isinstance(library_id, str):
        return media
    from mariana.content_advisories import declared_metadata
    resolver_data = dict(media.resolver_data)
    if any(key in metadata for key in ('content_advisory', 'nsfw_advisory', 'minimum_age')):
        resolver_data['embedded_advisories'] = declared_metadata(
            metadata.get('content_advisory'), metadata.get('nsfw_advisory'), metadata.get('minimum_age'),
        )
    # The catalog already presents this indexed basename in library listings.
    # Keep it separate from media.title so external presence never receives it.
    resolver_data['library_display_title'] = Path(canonical_path).stem
    chapters = media.chapters or [
        MediaChapter.from_dict(item)
        for item in normalize_chapters(metadata.get('chapters'), media.duration or metadata.get('duration'))
    ]
    indexed = MediaRef(
        MediaSource.LOCAL,
        canonical_path,
        stable_id=library_id,
        title=media.title or metadata.get('title'),
        artist=media.artist or metadata.get('artist'),
        album=media.album or metadata.get('album'),
        duration=media.duration or metadata.get('duration'),
        resolver_data=resolver_data,
        provenance='library',
        capabilities=media.capabilities,
        chapters=chapters,
    )
    if queued and indexed.stable_id != media.stable_id:
        QUEUE.bind_indexed_local(media, indexed)
    return indexed


def _media_for_local_match(media):
    """Copy the active media only when playback supplied its finite duration."""
    if media is None or media.duration is not None:
        return media
    snapshot = vas.controller.snapshot()
    if snapshot.media is None or snapshot.media.stable_id != media.stable_id or snapshot.duration is None:
        return media
    payload = media.to_dict()
    payload['duration'] = snapshot.duration
    return MediaRef.from_dict(payload)


def _local_match_in_library_view(media):
    """Translate the matched file identity to the number used by local commands."""
    result = LOCAL_MATCHER.match(media)
    if result.status != LocalMatchStatus.MATCHED:
        return result
    if result.library_id is None:
        return LocalMatchResult(LocalMatchStatus.NO_MATCH)
    row = DATABASE.fetchone(
        "SELECT canonical_path FROM library_files WHERE library_id=? AND state='available'",
        (result.library_id,),
    )
    if row is None:
        return LocalMatchResult(LocalMatchStatus.NO_MATCH)
    try:
        index = _sound_files.index(row['canonical_path']) + 1
    except ValueError:
        index = None
    return replace(result, library_index=index)


def _show_local_copy_hint(media):
    """Print one path-free hint per matched online item for this process."""
    if media is None:
        return None
    candidate = _media_for_local_match(media)
    try:
        duration = float(candidate.duration)
    except (TypeError, ValueError, OverflowError):
        duration = 0
    if (
        candidate.source
        not in {
            MediaSource.YOUTUBE,
            MediaSource.URL,
            MediaSource.PODCAST,
            MediaSource.RECOMMENDATION,
        }
        or not candidate.capabilities.finite
        or candidate.capabilities.live
        or not math.isfinite(duration)
        or duration <= 0
    ):
        return LocalMatchResult(LocalMatchStatus.UNSUPPORTED)
    media_id = media.stable_id
    with _LOCAL_COPY_HINT_LOCK:
        if media_id in _LOCAL_COPY_HINTED_MEDIA_IDS:
            return None
    try:
        result = _local_match_in_library_view(candidate)
    except Exception:
        return None
    if result.status != LocalMatchStatus.MATCHED:
        return result
    with _LOCAL_COPY_HINT_LOCK:
        if media_id in _LOCAL_COPY_HINTED_MEDIA_IDS:
            return result
        _LOCAL_COPY_HINTED_MEDIA_IDS.add(media_id)
    if result.library_index is None:
        IPrint('Local copy found. Run "reload" to update library numbers.', visible=visible)
    else:
        IPrint(
            f'Local copy available: library item {result.library_index}. '
            'Run "media local-match current".',
            visible=visible,
        )
    return result


def _start_queue_item(item):
    media = _indexed_local_playback_media(item.media, queued=True)
    item.media = media
    _ensure_media_playable(media)
    items = QUEUE.items()
    position = next((index for index, queued in enumerate(items) if queued.queue_id == item.queue_id), -1)
    neighbors = [
        items[index].media
        for index in (position - 1, position + 1)
        if index in range(len(items))
    ]
    profile = LIBRARY.loudness.get(media.stable_id)
    media.resolver_data['album_context'] = bool(
        profile
        and profile.complete_album
        and media.album
        and any(neighbor.album == media.album and neighbor.artist == media.artist for neighbor in neighbors)
    )
    if media.source == MediaSource.LOCAL:
        play_local_default_player(media.original_uri, _songindex=None, is_queue=True, media=media)
    else:
        vas.supervisor.play(media, origin='automatic')
        _set_current_media_state(media)
        _record_queue_history(media)
        _show_local_copy_hint(media)


def _play_queue_item(item):
    skipped = set()
    while True:
        try:
            _start_queue_item(item)
        except PlaybackBlockedError:
            raise
        except Exception:
            playback_diagnostics.record(2, 'queue.play_failed')
            RECOMMENDER.record_event(item.media, 'failure')
            action = QUEUE.mark_failure(item.queue_id)
            if action == 'retry':
                playback_diagnostics.record(2, 'queue.retry')
                continue
            if action == 'skip':
                playback_diagnostics.record(2, 'queue.skip_failed')
                skipped.add(item.queue_id)
                next_item = _advance_queue_to_playable()
                if next_item is not None and next_item.queue_id not in skipped:
                    item = next_item
                    continue
            raise
        _record_successful_start(item.media)
        _prefetch_after(item)
        return


def _set_current_media_state(media):
    global currentsong, current_media_type, isplaying, currentsong_length, songindex
    currentsong = media.title or media.original_uri
    currentsong_length = media.duration or -1
    current_media_type = {
        MediaSource.YOUTUBE: 0,
        MediaSource.URL: 1,
        MediaSource.PODCAST: 1,
        MediaSource.RADIO: 2,
        MediaSource.RECOMMENDATION: 0,
        MediaSource.CATALOG: 1,
    }.get(media.source)
    songindex = _library_song_index(media.original_uri) if media.source == MediaSource.LOCAL else -1
    isplaying = True


_autofill_preview = None


def _lookahead_queue_medias(count=4, *, current=None):
    """Read upcoming queue items without advancing the cursor."""
    items = QUEUE.items()
    current = current if current is not None else QUEUE.current()
    position = next((i for i, item in enumerate(items) if item.queue_id == getattr(current, 'queue_id', None)), -1)
    return [item.media for item in items[position + 1:position + 1 + max(0, count)]]


def _prefetch_after(item):
    global _autofill_preview
    if _SESSION_REPLAY_ACTIVE.is_set() or not AUTOPLAY_ENABLED:
        return
    try:
        _autofill_preview = None
        if SETTINGS.get('playback', {}).get('online prefetch') is True:
            ONLINE_PREFETCH.warm([
                media for media in _lookahead_queue_medias(current=item) if not _is_media_blocked(media)
            ])
        candidate = _queue_candidate_after(item)
        if candidate is not None:
            media = candidate.media
            if media.stable_id == item.media.stable_id and (media.capabilities.live or not media.capabilities.finite):
                return
        elif QUEUE.state().get('autofill') and vas.controller.crossfade_seconds > 0:
            choices = RECOMMENDER.recommend(limit=1, recent=[Candidate(item.media)],
                                            exclude_ids={entry.media.stable_id for entry in QUEUE.items()})
            if not choices or _is_media_blocked(choices[0].media):
                return
            media = choices[0].media
            _autofill_preview = (item.queue_id, media.stable_id)
        else:
            return
        vas.controller.prefetch(_indexed_local_playback_media(media, queued=candidate is not None) or media)
    except Exception:
        playback_diagnostics.record(3, 'queue.prefetch_unavailable')


def _refresh_crossfade_prefetch():
    if _SESSION_REPLAY_ACTIVE.is_set() or vas.controller.crossfade_seconds <= 0:
        return
    snapshot = vas.controller.snapshot()
    media = snapshot.media
    if media is None or snapshot.state not in {PlaybackState.PLAYING, PlaybackState.PAUSED, PlaybackState.CROSSFADING}:
        return
    if _loop_status()['mode'] != 'off':
        try:
            _ensure_media_playable(media)
            if ONLINE_PREFETCH.pending_for(media.stable_id):
                return
            vas.controller.prefetch(media)
        except Exception:
            playback_diagnostics.record(3, 'queue.prefetch_unavailable')
    else:
        current = QUEUE.current()
        if current is not None and current.media.stable_id == media.stable_id:
            _prefetch_after(current)


def _queue_candidate_after(item):
    """Return the next unblocked item without moving the persistent cursor."""
    items = QUEUE.items()
    if not items:
        return None
    try:
        start = next(index for index, candidate in enumerate(items) if candidate.queue_id == item.queue_id)
    except StopIteration:
        return None
    state = QUEUE.state()
    if state.get('repeat_mode') == 'one':
        return item if not _is_media_blocked(item.media) else None
    positions = list(range(start + 1, len(items)))
    if state.get('repeat_mode') == 'all':
        positions.extend(range(start + 1))
    return next((items[index] for index in positions if not _is_media_blocked(items[index].media)), None)


def _advance_queue_to_playable(*, previous=False):
    """Move the queue cursor until one playable item is found, without looping."""
    items = QUEUE.items()
    if not items:
        return None
    initial = QUEUE.current()
    for _ in items:
        item = QUEUE.previous() if previous else QUEUE.next()
        if item is None:
            return None
        if not _is_media_blocked(item.media):
            return item
        if initial is not None and item.queue_id == initial.queue_id:
            return None
    return None


def _record_queue_history(media):
    """Record a committed automatic start, not a prefetch, retry, or seek."""
    projection = project_playback_status(PlaybackSnapshot(PlaybackState.PLAYING, media=media))
    try:
        SAY(
            visible=False, log_priority=3, format_style=0,
            out_file=RUNTIME_PATHS.logs / 'history.log',
            log_message=projection.title or 'Media',
        )
    except OSError:
        playback_diagnostics.record(2, 'history.write_failed')


def _record_successful_start(media):
    """Record one successful start with enough identity for durable history actions."""
    try:
        PREFERENCES.remember(media)
    except Exception:
        playback_diagnostics.record(2, 'history.identity_write_failed')
    RECOMMENDER.record_event(media, 'start')
    if QUEUE.state().get('repeat_mode') == 'one':
        ONLINE_PREFETCH.retain(media)


def _set_loop_override(mode='off', media=None):
    """Publish an identity-bound finite loop override without touching queue contents."""
    if mode not in {'off', 'once', 'infinite'}:
        raise ValueError(f'Unknown loop mode: {mode}')
    if mode != 'off' and media is None:
        raise ValueError('Looping requires current media')
    ONLINE_PREFETCH.retain(media if mode != 'off' else None)
    with _LOOP_LOCK:
        _LOOP_OVERRIDE.update(
            mode=mode,
            media_id=media.stable_id if media is not None else None,
            title=(media.title or 'Current media') if media is not None else None,
        )


def _consume_loop_override(media):
    """Return whether completion should replay, consuming a one-time override."""
    with _LOOP_LOCK:
        if _LOOP_OVERRIDE['media_id'] != media.stable_id:
            return False
        mode = _LOOP_OVERRIDE['mode']
        if mode == 'once':
            ONLINE_PREFETCH.retain(None)
            _LOOP_OVERRIDE.update(mode='off', media_id=None, title=None)
        return mode in {'once', 'infinite'}


def _loop_replay_requested(media):
    """Resolve explicit loop state and repeat-one for media outside the queue."""
    snapshot = vas.controller.snapshot()
    active = snapshot.media
    if (
        active is None or active.stable_id != media.stable_id
        or snapshot.state not in {PlaybackState.IDLE, PlaybackState.PLAYING, PlaybackState.CROSSFADING}
    ):
        return False
    if _consume_loop_override(media):
        return True
    if QUEUE.state().get('repeat_mode') != 'one':
        return False
    current = QUEUE.current()
    if current is not None and current.media.stable_id == media.stable_id:
        return False
    _set_loop_override('infinite', media)
    return True


def _loop_status():
    """Return a URL-free loop projection synchronized with queue repeat-one."""
    try:
        active = vas.controller.snapshot().media
    except Exception:
        active = None
    with _LOOP_LOCK:
        if (
            _LOOP_OVERRIDE['mode'] != 'off'
            and (active is None or active.stable_id != _LOOP_OVERRIDE['media_id'])
        ):
            ONLINE_PREFETCH.retain(None)
            _LOOP_OVERRIDE.update(mode='off', media_id=None, title=None)
        override = dict(_LOOP_OVERRIDE)
    queue_repeat = QUEUE.state().get('repeat_mode', 'off')
    mode = override['mode']
    if mode == 'off' and queue_repeat == 'one':
        mode = 'infinite'
    title = override['title'] or (active.title if active is not None else None) or 'Current media'
    return {
        'mode': mode,
        'remaining': 1 if mode == 'once' else None,
        'title': title if mode != 'off' else None,
        'queue_repeat': queue_repeat,
    }


def _replay_completed_media(media):
    """Replay one completed identity without changing or duplicating the queue."""
    _ensure_media_playable(media)
    current = QUEUE.current()
    snapshot = vas.controller.snapshot()
    if (snapshot.media is not None and snapshot.media.stable_id == media.stable_id
            and snapshot.state in {PlaybackState.PLAYING, PlaybackState.CROSSFADING}):
        _set_current_media_state(snapshot.media)
        _record_queue_history(snapshot.media)
        _record_successful_start(snapshot.media)
        if _loop_status()['mode'] != 'off' and vas.controller.crossfade_seconds > 0:
            _refresh_crossfade_prefetch()
        elif current is not None and current.media.stable_id == media.stable_id:
            _prefetch_after(current)
        return
    if current is not None and current.media.stable_id == media.stable_id:
        _play_queue_item(current)
        return
    vas.supervisor.play(media, origin='automatic')
    _set_current_media_state(media)
    _record_queue_history(media)
    _show_local_copy_hint(media)
    _record_successful_start(media)


def _on_queue_item_complete(media):
    if _SESSION_REPLAY_ACTIVE.is_set():
        return
    try:
        return _complete_queue_item(media)
    finally:
        _capture_session_queue()


def _complete_queue_item(media):
    playback_diagnostics.record(3, 'queue.item_completed')
    RECOMMENDER.record_event(media, 'completion')
    STATION.mark_played(media)
    if FOCUS_MODE.state.active:
        # Focus sessions never escape into the ordinary queue or recommendations.
        RECOMMENDER.retrain_if_due()
        return
    if _loop_replay_requested(media):
        _replay_completed_media(media)
        return
    current = QUEUE.current()
    if current is None or current.media.stable_id != media.stable_id:
        RECOMMENDER.retrain_if_due()
        return
    if not AUTOPLAY_ENABLED:
        RECOMMENDER.retrain_if_due()
        return
    next_item = _advance_queue_to_playable()
    if next_item is None and QUEUE.state().get('autofill'):
        snapshot = vas.controller.snapshot()
        if (snapshot.media is not None and snapshot.state in {PlaybackState.PLAYING, PlaybackState.CROSSFADING}
                and _autofill_preview == (current.queue_id, snapshot.media.stable_id)
                and not _is_media_blocked(snapshot.media)):
            selection = snapshot.media
        else:
            recommendations = RECOMMENDER.recommend(
                limit=1, recent=[Candidate(media)], exclude_ids={item.media.stable_id for item in QUEUE.items()},
            )
            selection = recommendations[0].media if recommendations else None
        if selection is not None:
            next_item = QUEUE.add(selection)
            QUEUE.jump(len(QUEUE.items()) - 1)
    if next_item is None:
        RECOMMENDER.retrain_if_due()
        return
    snapshot = vas.controller.snapshot()
    if snapshot.media and snapshot.media.stable_id == next_item.media.stable_id:
        _set_current_media_state(snapshot.media)
        _record_queue_history(snapshot.media)
        playback_diagnostics.record(3, 'queue.prefetched_started')
        _record_successful_start(snapshot.media)
        _prefetch_after(next_item)
    else:
        _play_queue_item(next_item)


vas.controller.on_complete = _on_queue_item_complete


def _command_option(arguments, name, *, required=False):
    values = list(arguments)
    if name not in values:
        if required:
            raise ValueError(f'Missing required option: {name}')
        return None, values
    index = values.index(name)
    if index + 1 >= len(values) or values[index + 1].startswith('--'):
        raise ValueError(f'Option {name} requires a value')
    value = values[index + 1]
    del values[index:index + 2]
    return value, values


def _command_flag(arguments, name):
    values = list(arguments)
    enabled = name in values
    if enabled:
        values.remove(name)
    return enabled, values


def _confirmation_bypass(arguments, *, preserve_single_bare=False):
    """Remove one command-scoped confirmation token without consuming data."""
    values = list(arguments)
    long_flags = [index for index, value in enumerate(values) if value.casefold() == '--yes']
    trailing_bare = bool(
        values
        and values[-1].casefold() in {'y', 'yes'}
        and not (preserve_single_bare and len(values) == 1)
    )
    if len(long_flags) > 1 or (long_flags and trailing_bare):
        raise ValueError('Use only one confirmation bypass token: y, yes, or --yes')
    if long_flags:
        del values[long_flags[0]]
        return True, values
    if trailing_bare:
        values.pop()
        return True, values
    return False, values


def _confirm_action(message, *, assume_yes=False):
    if assume_yes:
        return True
    return input(f'{message} (y/N): ').strip().casefold() in {'y', 'yes'}


def _one_based_position(value):
    if value is None:
        return None
    try:
        position = int(value)
    except ValueError as error:
        raise ValueError('Position must be a positive integer') from error
    if position < 1:
        raise ValueError('Position must be a positive integer')
    return position - 1


def _print_queue_tree(nodes, *, playlist=False):
    rows = []

    def visit(values, depth=0):
        for node in values:
            if node['type'] == 'group':
                group = node['group']
                if playlist:
                    name = group.get('name') or 'Group'
                    strategy = group.get('strategy', 'custom')
                    atomic = bool(group.get('atomic', True))
                    priority = int(group.get('priority', 0))
                else:
                    name = group.name
                    strategy = group.strategy.value
                    atomic = group.atomic
                    priority = group.priority
                rows.append((node['path'], '  ' * depth + f'[{name}]', strategy, priority, 'atomic' if atomic else 'open'))
                visit(node.get('children', []), depth + 1)
            else:
                item = node['item']
                media = MediaRef.from_dict(item['media']) if playlist else item.media
                priority = int(item.get('priority', 0)) if playlist else item.priority
                rows.append((node['path'], '  ' * depth + (media.title or media.original_uri), '', priority, 'media'))

    visit(nodes)
    IPrint(tbl(rows, headers=('Path', 'Node', 'Order', 'Priority', 'Policy'), tablefmt='plain') if rows else '(empty)', visible=visible)
    return rows


def _queue_node_payload(node, current_id):
    if node['type'] == 'group':
        group = node['group']
        return {
            'type': 'group',
            'id': group.group_id,
            'path': node['path'],
            'name': group.name,
            'kind': group.kind,
            'strategy': group.strategy.value,
            'priority': group.priority,
            'atomic': group.atomic,
            'children': [_queue_node_payload(child, current_id) for child in node.get('children', [])],
        }
    item = node['item']
    return {
        'type': 'item',
        'id': str(item.queue_id),
        'path': node['path'],
        'title': item.media.title or item.media.original_uri,
        'artist': item.media.artist,
        'source': item.media.source.value,
        'priority': item.priority,
        'active': current_id is not None and current_id == item.queue_id,
    }


def _emit_queue_desktop_state():
    _capture_session_queue()
    if not getattr(DESKTOP_CONTROL, 'enabled', False):
        return
    state = QUEUE.state()
    current_id = state.get('current_id')
    DESKTOP_CONTROL.emit(
        'queue',
        {
            'tree': [_queue_node_payload(node, current_id) for node in QUEUE.tree()],
            'state': state,
            'origin': QUEUE.origin(),
            'count': QUEUE.playback_position(None)[1],
        },
    )
    DESKTOP_CONTROL.emit(
        'playlist',
        {
            'playlists': [
                {
                    'id': playlist.playlist_id,
                    'name': playlist.name,
                    'description': playlist.description,
                    'revision': playlist.revision,
                    'tracks': len(QUEUE.playlists.flattened_media(playlist.tree)),
                }
                for playlist in QUEUE.playlists.list()
            ]
        },
    )


def _album_desktop_payload(album):
    return {
        'id': album.album_id,
        'title': album.title,
        'artist': album.album_artist,
        'release_mbid': album.release_mbid,
        'date': album.date,
        'country': album.country,
        'edition': album.disambiguation,
        'provenance': album.provenance,
        'tracks': [
            {
                'position': track.position,
                'disc': track.disc_number,
                'track': track.track_number,
                'title': track.title,
                'artist': track.artist,
                'duration': track.duration,
                'status': track.resolution_status.value,
            }
            for track in album.tracks
        ],
    }


def _queue_group_command(arguments):
    if not arguments:
        raise QueueError('Usage: queue group create|rename|move|remove|atomic ...')
    action, values = arguments[0].lower(), list(arguments[1:])
    if action == 'create':
        parent, values = _command_option(values, '--parent')
        at, values = _command_option(values, '--at')
        if len(values) != 1:
            raise QueueError('Usage: queue group create "<name>" [--parent <path>] [--at N]')
        group = QUEUE.create_group(values[0], parent=None if parent == 'root' else parent, position=_one_based_position(at))
        IPrint(f'Created queue group: {group.name} [{group.group_id}]', visible=visible)
    elif action == 'rename' and len(values) == 2:
        group = QUEUE.rename_group(values[0], values[1])
        IPrint(f'Renamed queue group: {group.name}', visible=visible)
    elif action == 'move':
        parent, values = _command_option(values, '--parent', required=True)
        at, values = _command_option(values, '--at')
        if len(values) != 1:
            raise QueueError('Usage: queue group move <path> --parent <path|root> [--at N]')
        group = QUEUE.move_group(values[0], parent=None if parent == 'root' else parent, position=_one_based_position(at))
        IPrint(f'Moved queue group: {group.name}', visible=visible)
    elif action == 'remove':
        flatten, values = _command_flag(values, '--flatten')
        recursive, values = _command_flag(values, '--recursive')
        if len(values) != 1 or flatten == recursive:
            raise QueueError('Usage: queue group remove <path> [--flatten|--recursive]')
        group = QUEUE.remove_group(values[0], flatten=flatten, recursive=recursive)
        IPrint(f'Removed queue group: {group.name}', visible=visible)
    elif action == 'atomic' and len(values) == 2 and values[1].lower() in {'on', 'off'}:
        group = QUEUE.set_group_atomic(values[0], values[1].lower() == 'on')
        IPrint(f'Queue group {group.name} is now {"atomic" if group.atomic else "open"}', visible=visible)
    else:
        raise QueueError(f'Invalid queue group command: {action}')


def _youtube_queue_request(arguments):
    values = list(arguments)
    result_count = 1
    if len(values) > 1 and values[-1].isdigit():
        result_count = int(values.pop())
    query = ' '.join(values).strip()
    if not query:
        raise QueueError('Usage: queue ys|youtube "<query>" [result-count]')
    if result_count < 1:
        raise QueueError('YouTube result count must be greater than zero')
    if result_count > max_yt_search_results_threshold:
        raise QueueError(f'YouTube result count must not exceed {max_yt_search_results_threshold}')
    return query, result_count


def _select_youtube_queue_result(choices):
    if len(choices) == 1:
        _, title, url = choices[0]
        return title, url
    selected = input(f'Choose video number between 1 and {len(choices)} (leave blank to cancel): ').strip()
    if not selected:
        IPrint('YouTube queue selection cancelled', visible=visible)
        return None
    if not selected.isdigit() or int(selected) not in range(1, len(choices) + 1):
        raise QueueError(f'YouTube selection must be a number between 1 and {len(choices)}')
    _, title, url = choices[int(selected) - 1]
    return title, url


def _queue_youtube_search(arguments):
    origin = paired_picture.browser()
    if origin is not None and len(arguments) == 3 and arguments[0] == 'pick':
        return _queue_youtube_choice(*origin.choose_video('queue ys', *arguments[1:]))
    query, result_count = _youtube_queue_request(arguments)
    try:
        if origin is None:
            result = YT_query.search_youtube(search=query, rescount=result_count)
        else:
            result = YT_query.search_youtube(search=query, rescount=result_count, display_results=False)
    except (OSError, YouTubeError) as error:
        if 'no youtube results found' in str(error).casefold():
            raise QueueError('YouTube search returned no results; no item was queued') from error
        browser_profile = SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile')
        message = youtube_error_message(error, browser_profile)
        raise QueueError(message or 'YouTube search failed; no item was queued') from error

    choices = [(1, result[0], result[1])] if result_count == 1 else list(result)
    if not choices:
        raise QueueError('YouTube search returned no results; no item was queued')
    if origin is not None and len(choices) > 1:
        origin.offer_videos('queue ys', choices)
        return None
    selected = _select_youtube_queue_result(choices)
    if selected is None:
        return None
    return _queue_youtube_choice(*selected)


def _queue_youtube_choice(title, result_url):
    durable_url = canonical_uri(MediaSource.YOUTUBE, result_url)
    if not id_if_url_is_of_yt_format(durable_url):
        raise QueueError('YouTube search returned an invalid canonical media reference')
    media = MediaRef(
        MediaSource.YOUTUBE,
        durable_url,
        title=title,
        resolver_data={'youtube': True},
        provenance='youtube-search',
    )
    item = QUEUE.add(media)
    RECOMMENDER.record_event(media, 'manual_queue', candidate=Candidate(media))
    IPrint(f'Queued YouTube result: {title}', visible=visible)
    snapshot = vas.controller.snapshot()
    if snapshot.media is None or snapshot.state in {PlaybackState.IDLE, PlaybackState.FAILED}:
        position = next(index for index, queued in enumerate(QUEUE.items(), 1) if queued.queue_id == item.queue_id)
        IPrint(f"No media is playing; use 'queue jump {position}' to start this item.", visible=visible)
    return item


def _step_queue_playback(operation, count=1):
    """Move queue playback using the same policy for CLI and typed desktop controls."""
    if operation not in {'next', 'previous'}:
        raise QueueError('Queue playback step must be next or previous')
    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        raise QueueError('Queue navigation count must be a positive integer')
    if count > _MAX_QUEUE_NAVIGATION_STEPS:
        raise QueueError(f'Queue navigation count must be between 1 and {_MAX_QUEUE_NAVIGATION_STEPS}')
    snapshot = vas.controller.snapshot()
    if operation == 'next' and snapshot.media:
        RECOMMENDER.record_event(
            snapshot.media,
            'early_skip',
            context={'position': snapshot.position, 'duration': snapshot.duration},
        )
        STATION.mark_played(snapshot.media)
    item = None
    for _ in range(count):
        item = _advance_queue_to_playable(previous=operation == 'previous')
        if item is None:
            break
    if item:
        _play_queue_item(item)
    return item


def queue_command(arguments):
    operation = arguments[0].lower() if arguments else 'list'
    if operation in {'list', 'tree'}:
        _refresh_scanned_library()
    if operation == 'list':
        values, search = _list_filter(arguments[1:])
        if values:
            raise QueueError('Usage: queue list [--filter text]')
        current = QUEUE.current()
        rows = []
        for index, item in enumerate(QUEUE.items()):
            label = _media_display_label(item.media)
            if not matches_filter(label, filt=search):
                continue
            size, media_type = _media_listing_fields(item.media)
            rows.append((
                index + 1,
                '*' if current and current.queue_id == item.queue_id else '',
                _active_media_marker(item.media),
                item.priority,
                _blocked_label(label, item.media),
                *_preference_markers(item.media),
                size,
                media_type,
            ))
        IPrint(
            tbl(
                rows,
                headers=('#', 'Queue', 'Now', 'Priority', 'Media', 'Fav', 'Rating', 'Size', 'Media format'),
                tablefmt='plain',
            ) if rows else '(queue empty)',
            visible=visible,
        )
        IPrint(f'Queue source: {QUEUE.origin() or "legacy/custom"}', visible=visible)
    elif operation == 'tree':
        _print_queue_tree(QUEUE.tree())
    elif operation == 'group':
        _queue_group_command(arguments[1:])
    elif operation == 'reset':
        QUEUE.sync_library_defaults(LIBRARY.media_refs(), force=True)
        IPrint(f'Queue reset to {len(QUEUE.items())} library item(s)', visible=visible)
    elif operation in {'ys', 'youtube'}:
        _queue_youtube_search(arguments[1:])
    elif operation in {'add', 'insert'}:
        if operation == 'insert':
            if len(arguments) < 3 or not arguments[1].isdigit():
                raise QueueError('Usage: queue insert <position> <media>')
            position, value = int(arguments[1]) - 1, ' '.join(arguments[2:])
        else:
            if len(arguments) < 2:
                raise QueueError('Usage: queue add <media>')
            position, value = None, ' '.join(arguments[1:])
        selected = _indexed_local_playback_media(_media_from_argument(value), queued=True)
        item = QUEUE.add(selected, position=position)
        RECOMMENDER.record_event(item.media, 'manual_queue', candidate=Candidate(item.media))
        IPrint(f'Queued: {item.media.title or item.media.original_uri}', visible=visible)
    elif operation == 'remove':
        QUEUE.remove(int(arguments[1]) - 1)
    elif operation == 'move':
        QUEUE.move(int(arguments[1]) - 1, int(arguments[2]) - 1)
    elif operation == 'swap':
        QUEUE.swap(int(arguments[1]) - 1, int(arguments[2]) - 1)
    elif operation == 'jump':
        position = int(arguments[1]) - 1
        items = QUEUE.items()
        if position not in range(len(items)):
            raise QueueError('Queue position is out of range')
        _ensure_media_playable(items[position].media)
        _play_queue_item(QUEUE.jump(position))
    elif operation in {'next', 'previous'}:
        values = arguments[1:]
        if len(values) > 1 or (values and (not values[0].isdigit() or int(values[0]) <= 0)):
            raise QueueError('Usage: queue next|previous [positive-count]')
        count = int(values[0]) if values else 1
        if _step_queue_playback(operation, count) is None:
            IPrint('(end of queue)', visible=visible)
    elif operation == 'clear':
        yes, values = _confirmation_bypass(arguments[1:])
        if values:
            raise QueueError('Usage: queue clear [y|yes|--yes]')
        if not _confirm_action('Clear every item from the queue?', assume_yes=yes):
            IPrint('Queue clear cancelled', visible=visible)
            return
        QUEUE.clear()
    elif operation == 'shuffle':
        seed = int(arguments[1]) if len(arguments) > 1 else None
        IPrint(f'Shuffle seed: {QUEUE.shuffle(seed)}', visible=visible)
    elif operation == 'order':
        group, values = _command_option(arguments[1:], '--group')
        seed, values = _command_option(values, '--seed')
        if len(values) != 1:
            raise QueueError('Usage: queue order <strategy> [--group <path>] [--seed N]')
        applied_seed = QUEUE.apply_strategy(
            QueueStrategy(values[0].lower()),
            group=group,
            seed=int(seed) if seed is not None else None,
            recommender=RECOMMENDER,
        )
        IPrint(f'Queue order: {values[0]}' + (f' (seed {applied_seed})' if applied_seed is not None else ''), visible=visible)
    elif operation == 'priority':
        if len(arguments) != 3:
            raise QueueError('Usage: queue priority <path> <integer>')
        QUEUE.set_priority(arguments[1], int(arguments[2]))
        IPrint(f'Queue priority set: {arguments[1]} = {arguments[2]}', visible=visible)
    elif operation == 'dedupe':
        if len(arguments) != 2:
            raise QueueError('Usage: queue dedupe identity|uri')
        IPrint(f'Removed {QUEUE.dedupe(arguments[1].lower())} duplicate queue item(s)', visible=visible)
    elif operation == 'repeat':
        if len(arguments) != 2:
            raise QueueError('Usage: queue repeat off|one|all')
        repeat_mode = arguments[1].lower()
        if repeat_mode not in {'off', 'one', 'all'}:
            raise QueueError(f'Unknown repeat mode: {repeat_mode}')
        _set_loop_override()
        QUEUE.set_repeat(repeat_mode)
        vas.controller.clear_prefetch()
        _refresh_crossfade_prefetch()
        IPrint(f'Queue repeat: {repeat_mode}', visible=visible)
    elif operation == 'consume':
        QUEUE.set_consume(arguments[1].lower() in {'on', 'true', '1'})
    elif operation == 'autofill':
        QUEUE.set_autofill(arguments[1].lower() in {'on', 'true', '1'})
    elif operation == 'save':
        QUEUE.save(' '.join(arguments[1:]))
    elif operation == 'load':
        QUEUE.load(' '.join(arguments[1:]))
    elif operation in {'undo', 'redo'}:
        changed = QUEUE.undo() if operation == 'undo' else QUEUE.redo()
        IPrint('Queue restored' if changed else 'No queue history available', visible=visible)
    else:
        raise QueueError(f'Unknown queue operation: {operation}')
    _emit_queue_desktop_state()


def _playlist_insertion(value):
    if value is None:
        return None, None
    parts = value.split('.')
    if not all(part.isdigit() and int(part) > 0 for part in parts):
        raise PlaylistError('Playlist insertion path must contain positive one-based positions')
    return ('.'.join(parts[:-1]) or None), int(parts[-1]) - 1


def _playlist_import(name, source):
    if source.lower().startswith(('https://www.youtube.com/', 'https://youtube.com/', 'https://youtu.be/')):
        from beta.youtube_media import playlist_entries

        result = playlist_entries(
            source,
            browser_profile=SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile'),
        )
        media = [
            MediaRef(
                MediaSource.YOUTUBE,
                entry['url'],
                title=entry['title'],
                artist=entry.get('artist'),
                duration=entry.get('duration'),
                resolver_data={
                    'youtube': True,
                    'video_id': entry['id'],
                    'playlist_id': result.get('id'),
                    'playlist_index': entry['playlist_index'],
                },
                provenance='youtube-playlist',
            )
            for entry in result['entries']
        ]
        return QUEUE.playlists.create(name, description=f"Snapshot of {result['title']}", tree=PlaylistStore.snapshot_from_media(media))
    return QUEUE.playlists.import_m3u(name, source)


def playlist_command(arguments):
    operation = arguments[0].lower() if arguments else 'list'
    values = list(arguments[1:])
    store = QUEUE.playlists
    if operation in {'next', 'prev', 'previous'}:
        direction = '.prev' if operation in {'prev', 'previous'} else '.next'
        return navigation_command(direction, [*values, '--in', 'playlist'])
    if operation == 'list':
        playlists = store.list()
        rows = [(item.name, item.revision, len(store.flattened_media(item.tree)), item.description or '') for item in playlists]
        IPrint(tbl(rows, headers=('Name', 'Revision', 'Tracks', 'Description'), tablefmt='plain') if rows else '(no playlists)', visible=visible)
    elif operation == 'create':
        description, values = _command_option(values, '--description')
        if len(values) != 1:
            raise PlaylistError('Usage: playlist create "<name>" [--description "<text>"]')
        playlist = store.create(values[0], description=description)
        IPrint(f'Created playlist: {playlist.name}', visible=visible)
    elif operation == 'show':
        tree, values = _command_flag(values, '--tree')
        if len(values) != 1:
            raise PlaylistError('Usage: playlist show "<name>" [--tree]')
        playlist = store.get(values[0])
        if tree:
            _print_queue_tree(store.nodes(playlist.playlist_id), playlist=True)
        else:
            rows = [(index + 1, media.artist or '', media.title or media.original_uri) for index, media in enumerate(store.flattened_media(playlist.tree))]
            IPrint(tbl(rows, headers=('#', 'Artist', 'Media'), tablefmt='plain') if rows else '(empty playlist)', visible=visible)
    elif operation == 'rename' and len(values) == 2:
        IPrint(f'Renamed playlist: {store.rename(values[0], values[1]).name}', visible=visible)
    elif operation == 'history' and len(values) == 1:
        playlist = store.get(values[0])
        IPrint(f'Playlist {playlist.name}: current revision {playlist.revision}; '
               f'available revisions: {", ".join(map(str, store.revisions(playlist.playlist_id)))}', visible=visible)
    elif operation == 'restore':
        yes, values = _confirmation_bypass(values, preserve_single_bare=True)
        try:
            if len(values) != 2 or not values[1].isdecimal():
                raise ValueError
            revision = int(values[1])
            if revision < 1:
                raise ValueError
        except ValueError:
            raise PlaylistError('Usage: playlist restore "<name>" <revision> [--yes]') from None
        target = store.bind_mutation(values[0])
        if revision not in store.revisions(target.playlist_id):
            raise PlaylistError(f'Unknown playlist revision: {revision}')
        if not _confirm_action(f'Restore playlist "{target.name}" to revision {revision}? '
                               'Current contents will remain in history.', assume_yes=yes):
            return None
        playlist = store.restore(target.playlist_id, revision, expected=target)
        IPrint(f'Restored playlist: {playlist.name}; new revision {playlist.revision}', visible=visible)
    elif operation == 'delete':
        yes, values = _confirmation_bypass(values, preserve_single_bare=True)
        if len(values) != 1:
            raise PlaylistError('Usage: playlist delete "<name>" [y|yes|--yes]')
        target = store.bind_mutation(values[0])
        if not _confirm_action(f'Delete playlist "{target.name}"?', assume_yes=yes):
            IPrint('Playlist deletion cancelled', visible=visible)
            return
        IPrint(f'Deleted playlist: {store.delete_bound(target).name}', visible=visible)
    elif operation == 'clear':
        yes, values = _confirmation_bypass(values, preserve_single_bare=True)
        if len(values) != 1:
            raise PlaylistError('Usage: playlist clear "<name>" [y|yes|--yes]')
        target = store.bind_mutation(values[0])
        if not _confirm_action(f'Clear every item from playlist "{target.name}"?', assume_yes=yes):
            IPrint('Playlist clear cancelled', visible=visible)
            return
        playlist = store.clear_bound(target)
        IPrint(f'Cleared playlist: {playlist.name}', visible=visible)
    elif operation == 'add':
        at, values = _command_option(values, '--at')
        if len(values) < 3:
            raise PlaylistError(
                'Usage: playlist add "<name>" media <reference> [<reference> ...] [--at <path>] '
                '| playlist add "<name>" album|playlist <reference> [--at <path>]'
            )
        parent, position = _playlist_insertion(at)
        if values[1].lower() == 'media':
            playlist = store.add_media_many(
                values[0], [_media_from_argument(value) for value in values[2:]],
                parent=parent, position=position,
            )
        elif values[1].lower() == 'album' and len(values) == 3:
            album = ALBUMS.fetch(_album_reference(values[2]))
            snapshot = PlaylistStore.snapshot_from_media(
                [track.media for track in album.tracks if track.media is not None]
            )
            playlist = store.add_snapshot(
                values[0], snapshot, group_name=album.title, parent=parent, position=position,
                kind='album', source_ref=album.album_id,
            )
        elif values[1].lower() == 'playlist' and len(values) == 3:
            source = store.get(values[2])
            playlist = store.add_snapshot(
                values[0], source.tree, group_name=source.name, parent=parent, position=position,
                kind='playlist', source_ref=source.playlist_id,
            )
        else:
            raise PlaylistError('Playlist additions must be media, album, or playlist')
        IPrint(f'Updated playlist: {playlist.name} (revision {playlist.revision})', visible=visible)
    elif operation == 'remove' and len(values) == 2:
        playlist = store.remove_node(values[0], values[1])
        IPrint(f'Updated playlist: {playlist.name} (revision {playlist.revision})', visible=visible)
    elif operation == 'move':
        parent, values = _command_option(values, '--parent', required=True)
        at, values = _command_option(values, '--at')
        if len(values) != 2:
            raise PlaylistError('Usage: playlist move "<name>" <path> --parent <path|root> [--at N]')
        playlist = store.move_node(values[0], values[1], parent=None if parent == 'root' else parent, position=_one_based_position(at))
        IPrint(f'Updated playlist: {playlist.name} (revision {playlist.revision})', visible=visible)
    elif operation == 'order':
        group, values = _command_option(values, '--group')
        seed, values = _command_option(values, '--seed')
        if len(values) != 2:
            raise PlaylistError('Usage: playlist order "<name>" <strategy> [--group <path>] [--seed N]')
        ranks = None
        if values[1].lower() == QueueStrategy.SMART.value:
            media = store.flattened_media(store.get(values[0]).tree)
            ranks = {
                recommendation.media.stable_id: index
                for index, recommendation in enumerate(
                    RECOMMENDER.recommend([Candidate(item) for item in media], limit=len(media))
                )
            }
        playlist = store.order(values[0], values[1], group=group, seed=int(seed) if seed else None, media_ranks=ranks)
        IPrint(f'Updated playlist: {playlist.name} (revision {playlist.revision})', visible=visible)
    elif operation == 'play' and len(values) == 1:
        playlist = store.get(values[0])
        QUEUE.restore_snapshot(playlist.tree, origin=f'playlist:{playlist.playlist_id}')
        item = QUEUE.jump(0) if QUEUE.items() else None
        if item:
            _play_queue_item(item)
        IPrint(f'Loaded playlist: {playlist.name}', visible=visible)
    elif operation == 'queue':
        at, values = _command_option(values, '--at')
        flatten, values = _command_flag(values, '--flatten')
        if len(values) != 1:
            raise PlaylistError('Usage: playlist queue "<name>" [--at next|end|N] [--flatten]')
        playlist = store.get(values[0])
        imported = QUEUE.import_snapshot(
            playlist.tree, name=playlist.name, kind='playlist', source_ref=playlist.playlist_id,
            position=QUEUE.root_insert_position(at), flatten=flatten,
        )
        IPrint(f'Queued {len(imported)} playlist item(s)', visible=visible)
    elif operation == 'import' and len(values) == 2:
        playlist = _playlist_import(values[0], values[1])
        IPrint(f'Imported playlist: {playlist.name} ({len(store.flattened_media(playlist.tree))} tracks)', visible=visible)
    elif operation == 'export':
        if values.count('--yes') > 1:
            raise PlaylistError('Use --yes only once for playlist export overwrite approval')
        yes, values = _command_flag(values, '--yes')
        if len(values) != 2:
            raise PlaylistError('Usage: playlist export "<name>" <path.m3u8> [--yes]')
        target = store.bind_export(values[0], values[1])
        if target.destination.existed and not _confirm_action(
            f'Overwrite existing playlist export "{target.destination.path}"?',
            assume_yes=yes,
        ):
            IPrint('Playlist export cancelled', visible=visible)
            return
        IPrint(f'Exported playlist: {store.export_bound(target)}', visible=visible)
    else:
        raise PlaylistError(f'Invalid playlist command: {operation}')
    _emit_queue_desktop_state()


def tag_command(arguments):
    """Use durable tag identities and the standard media-listing presentation."""
    global _LAST_TAG_CONTEXT

    def resolve_target(reference):
        if reference == 'current':
            media = vas.controller.snapshot().media
            return _preference_media(media) if media is not None else None
        return _library_media(int(reference))

    service = TagCommandService(
        TagStore(DATABASE), resolve_target=resolve_target,
        confirm=lambda message: _confirm_action(message),
    )
    if arguments and arguments[0].casefold() in {'play', 'queue'}:
        operation = arguments[0].casefold()
        if len(arguments) != 2 or not re.fullmatch(r'[0-9]{1,19}', arguments[1]) or int(arguments[1]) < 1:
            raise TagError(f'Usage: tag {operation} <tag-result-number>')
        position = int(arguments[1]) - 1
        context = _LAST_TAG_CONTEXT
        if context is None or position not in range(len(context.entries)):
            raise TagError('Tag result is unavailable; run tag find again')
        entry = service.resolve_result(context.entries[position])
        if entry.media is None:
            raise TagError('Tag result is missing or unavailable')
        _ensure_media_playable(entry.media)
        if operation == 'queue':
            QUEUE.extend([entry.media])
            _emit_queue_desktop_state()
            IPrint(f'Queued: {entry.label}', visible=visible)
        else:
            if entry.media.source == MediaSource.LOCAL:
                index = _library_song_index(entry.media.original_uri)
                if isinstance(index, int) and _library_media(index).stable_id != entry.stable_id:
                    raise TagError('Library identity changed; run tag find again')
            _play_navigation_entry(entry)
            _remember_navigation_context(context.at(position))
        return entry
    result = service.execute(arguments)
    IPrint(result.message, visible=visible)
    if result.operation == 'find':
        context = NavigationContext(NavigationScope.RESULTS, result.entries, -1, 'tag results')
        _LAST_TAG_CONTEXT = context
        _remember_navigation_context(context, search=True)
        rows = [(
            entry.position, _active_media_marker(entry.media),
            _blocked_label(entry.label, entry.media) if entry.media is not None else entry.label,
            *_preference_markers(entry.media), *_media_listing_fields(entry.media),
        ) for entry in result.entries]
        IPrint(tbl(rows, tablefmt='mysql', headers=('#', 'Now', 'Media', 'Fav', 'Rating', 'Size', 'Media format')), visible=visible)
        if rows:
            IPrint('Use tag play N or tag queue N to select one of these bound results.', visible=visible)
    elif result.media_tags:
        IPrint(tbl([(item.tag.name, item.assignment_source, item.tag.description or '') for item in result.media_tags],
                   headers=('Tag', 'Assigned by', 'Description'), tablefmt='mysql'), visible=visible)
    elif result.tags:
        IPrint(tbl([(item.name, item.description or '') for item in result.tags],
                   headers=('Tag', 'Description'), tablefmt='mysql'), visible=visible)
    if result.groups:
        IPrint(tbl([(item.name, item.description or '') for item in result.groups],
                   headers=('Group', 'Description'), tablefmt='mysql'), visible=visible)
    return result


def _bind_transfer_favourite(media):
    bound = _preference_media(media)
    status = _favorite_status_projection(bound)
    if bound is None or not status.available or not status.toggle_enabled:
        return None, status.unavailable_reason or 'Favourite is unavailable'
    return bound, None


def transfer_command(arguments):
    """Copy or move ordered selections across playlists and favourites."""
    request = parse_transfer_request(arguments)
    service = CollectionTransferService(
        QUEUE.playlists,
        PREFERENCES,
        favourite_binder=_bind_transfer_favourite,
    )
    plan = service.plan(request)
    rows = [
        (
            item.source.label,
            item.source_index,
            item.media.artist or '',
            _media_display_label(item.media),
        )
        for item in plan.items
    ]
    IPrint(
        tbl(rows, headers=('Source', '#', 'Artist', 'Media'), tablefmt='plain'),
        visible=visible,
    )
    action = request.operation.value.title()
    summary = (
        f'{action} {plan.selected_count} item(s) to {request.destination.label}'
    )
    if request.dry_run:
        IPrint(f'Dry run: {summary}; no collections changed.', visible=visible)
        return plan
    if request.operation == TransferOperation.MOVE and not _confirm_action(
        f'{summary} and remove them from their source collections?',
        assume_yes=request.assume_yes,
    ):
        IPrint('Transfer cancelled', visible=visible)
        return None
    result = service.apply(plan)
    revisions = ', '.join(
        f'{name} revision {revision}' for name, revision in result.playlist_revisions
    )
    IPrint(
        f'{action} complete: {result.selected_count} item(s) -> {result.destination.label}'
        + (f' ({revisions})' if revisions else ''),
        visible=visible,
    )
    _emit_queue_desktop_state()
    return result


def _album_reference(value):
    if value != 'current':
        return value
    media = vas.controller.snapshot().media
    if media is None:
        raise AlbumError('No media is currently active')
    reference = media.resolver_data.get('album_id') or media.resolver_data.get('release_mbid')
    if not reference:
        raise AlbumError('The active media has no established album context')
    return str(reference)


def _album_snapshot(album, tracks, *, grouped=True):
    media = [track.media for track in tracks if track.media is not None]
    snapshot = PlaylistStore.snapshot_from_media(media)
    if not grouped:
        return snapshot
    group_id = f'album-{album.album_id}'
    snapshot['groups'] = [
        {
            'group_id': group_id,
            'parent_id': None,
            'name': album.title,
            'kind': 'album',
            'sibling_position': 0,
            'strategy': 'custom',
            'shuffle_seed': None,
            'priority': 0,
            'atomic': True,
            'source_ref': album.album_id,
            'metadata': {
                'release_mbid': album.release_mbid,
                'album_artist': album.album_artist,
                'date': album.date,
            },
        }
    ]
    for item in snapshot['items']:
        item['group_id'] = group_id
    return snapshot


def _album_tracks(reference, *, selector=None, order='release', seed=None, allow_partial=False):
    album = ALBUMS.fetch(_album_reference(reference))
    tracks = ALBUMS.select_tracks(album, selector)
    if order == 'custom' and not selector:
        raise AlbumError('Custom album order requires --tracks <selector>')
    unresolved = [track for track in tracks if track.media is None]
    if unresolved and not allow_partial:
        raise AlbumError(
            f'{len(unresolved)} album track(s) are unresolved; use --allow-partial to continue without them'
        )
    ordered, applied_seed = ALBUMS.order_tracks(
        tracks,
        order,
        seed=seed,
        recommender=RECOMMENDER,
    )
    return album, ordered, applied_seed


def _print_album(album):
    edition = ' / '.join(
        value for value in (album.date, album.country, album.disambiguation) if value
    ) or 'edition unspecified'
    IPrint(
        f'{album.title} — {album.album_artist or "Unknown artist"} ({edition})\n'
        f'Album ID: {album.album_id}; release MBID: {album.release_mbid or "none"}; '
        f'tracks: {len(album.tracks)}; unresolved: {len(album.unresolved_tracks)}',
        visible=visible,
    )


def album_command(arguments):
    operation = arguments[0].lower() if arguments else 'search'
    values = list(arguments[1:])
    if operation == 'search':
        scope, values = _command_option(values, '--scope')
        limit, values = _command_option(values, '--limit')
        query = ' '.join(values).strip()
        albums = ALBUMS.search(query, scope=scope or 'hybrid', limit=int(limit or 10))
        rows = [
            (
                index,
                album.album_artist or '',
                album.title,
                album.date or '',
                album.country or '',
                album.disambiguation or '',
                'local' if 'local-library' in album.provenance else 'online',
            )
            for index, album in enumerate(albums, 1)
        ]
        IPrint(
            tbl(rows, headers=('#', 'Artist', 'Album', 'Date', 'Country', 'Edition', 'Source'), tablefmt='plain')
            if rows else '(no albums found)',
            visible=visible,
        )
        DESKTOP_CONTROL.emit('album', {'view': 'search', 'results': [_album_desktop_payload(album) for album in albums]})
    elif operation == 'show' and len(values) == 1:
        album = ALBUMS.resolve_reference(_album_reference(values[0]))
        _print_album(album)
        DESKTOP_CONTROL.emit('album', {'view': 'album', 'album': _album_desktop_payload(album)})
    elif operation == 'tracks' and len(values) == 1:
        album = ALBUMS.fetch(_album_reference(values[0]))
        rows = [
            (
                f'{track.disc_number}.{track.track_number}',
                track.artist or '',
                track.title,
                round(track.duration) if track.duration is not None else '',
                track.resolution_status.value,
            )
            for track in album.tracks
        ]
        IPrint(tbl(rows, headers=('Track', 'Artist', 'Title', 'Seconds', 'Resolution'), tablefmt='plain'), visible=visible)
        DESKTOP_CONTROL.emit('album', {'view': 'album', 'album': _album_desktop_payload(album)})
    elif operation == 'fetch':
        refresh, values = _command_flag(values, '--refresh')
        if len(values) != 1:
            raise AlbumError('Usage: album fetch <album-ref> [--refresh]')
        album = ALBUMS.fetch(_album_reference(values[0]), refresh=refresh)
        _print_album(album)
        DESKTOP_CONTROL.emit('album', {'view': 'album', 'album': _album_desktop_payload(album)})
    elif operation in {'play', 'queue'}:
        order, values = _command_option(values, '--order')
        selector, values = _command_option(values, '--tracks')
        seed, values = _command_option(values, '--seed')
        allow_partial, values = _command_flag(values, '--allow-partial')
        flatten, values = _command_flag(values, '--flatten')
        at, values = _command_option(values, '--at')
        if len(values) != 1:
            raise AlbumError(
                f'Usage: album {operation} <album-ref> [--order release|shuffle|smart|custom] '
                '[--tracks <selector>] [--seed N] [--allow-partial]'
            )
        if operation == 'play' and (flatten or at is not None):
            raise AlbumError('Album play does not accept --flatten or --at')
        album, tracks, applied_seed = _album_tracks(
            values[0],
            selector=selector,
            order=(order or 'release').lower(),
            seed=int(seed) if seed is not None else None,
            allow_partial=allow_partial,
        )
        snapshot = _album_snapshot(album, tracks, grouped=operation == 'play')
        if operation == 'play':
            QUEUE.restore_snapshot(snapshot, origin=f'album:{album.album_id}')
            item = QUEUE.jump(0) if QUEUE.items() else None
            if item:
                _play_queue_item(item)
        else:
            QUEUE.import_snapshot(
                snapshot,
                name=album.title,
                kind='album',
                source_ref=album.album_id,
                position=QUEUE.root_insert_position(at),
                flatten=flatten,
            )
        IPrint(
            f'Album {operation}: {album.title} ({len([track for track in tracks if track.media])} track(s))'
            + (f'; seed {applied_seed}' if applied_seed is not None else ''),
            visible=visible,
        )
        DESKTOP_CONTROL.emit('album', {'view': 'album', 'album': _album_desktop_payload(album)})
        _emit_queue_desktop_state()
    elif operation == 'save' and len(values) == 2:
        album = ALBUMS.fetch(_album_reference(values[0]))
        playlist = QUEUE.playlists.create(
            values[1],
            description=f'Album snapshot: {album.album_artist or ""} — {album.title}',
            tree=_album_snapshot(album, album.tracks),
        )
        IPrint(f'Saved album as playlist: {playlist.name}', visible=visible)
        DESKTOP_CONTROL.emit('album', {'view': 'album', 'album': _album_desktop_payload(album)})
        _emit_queue_desktop_state()
    else:
        raise AlbumError(f'Invalid album command: {operation}')


_LIBRIVOX_DOWNLOAD_FORMATS = frozenset({'mp3', 'flac', 'wav', 'm4a', 'opus'})


def _librivox_duration(value):
    if value is None:
        return ''
    seconds = max(0, round(float(value)))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f'{hours:d}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes:d}:{seconds:02d}'


def _librivox_integer(value, *, name, minimum=0, maximum=None):
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        raise LibrivoxError(f'LibriVox {name} must be a whole number') from None
    if number < minimum or (maximum is not None and number > maximum):
        boundary = f'between {minimum} and {maximum}' if maximum is not None else f'at least {minimum}'
        raise LibrivoxError(f'LibriVox {name} must be {boundary}')
    return number


def _print_librivox_results(books):
    rows = [
        (
            index,
            book.catalog_id,
            book.author_label,
            book.title,
            book.language or '',
            book.section_count or '',
            book.total_time or _librivox_duration(book.total_seconds),
        )
        for index, book in enumerate(books, 1)
    ]
    IPrint(
        tbl(
            rows,
            headers=('#', 'Catalog ID', 'Author', 'Audiobook', 'Language', 'Sections', 'Duration'),
            tablefmt='plain',
        ) if rows else '(no LibriVox audiobooks found)',
        visible=visible,
    )
    if rows:
        IPrint('Use a result number below, or id:<catalog-id> at any time.', visible=visible)


def _print_librivox_book(book):
    rows = (
        ('Catalog ID', book.catalog_id),
        ('Title', book.title),
        ('Author', book.author_label),
        ('Translator', ', '.join(book.translators) or 'Not supplied'),
        ('Language', book.language or 'Unknown'),
        ('Copyright year', book.copyright_year or 'Not supplied'),
        ('Sections', book.section_count or len(book.sections)),
        ('Duration', book.total_time or _librivox_duration(book.total_seconds) or 'Unknown'),
        ('Genres', ', '.join(book.genres) or 'Not supplied'),
        ('Catalog', book.catalog_url or 'Unavailable'),
        ('Text source', book.text_url or 'Unavailable'),
        ('RSS', book.rss_url or 'Unavailable'),
        ('Whole-book ZIP', book.zip_url or 'Unavailable'),
        ('Internet Archive', book.archive_url or 'Unavailable'),
        ('Artwork', book.artwork_url or 'Unavailable'),
    )
    IPrint(tbl(rows, tablefmt='plain'), visible=visible)
    if book.description:
        IPrint(f'Description\n{book.description}', visible=visible)


def _print_librivox_chapters(book):
    rows = [
        (
            index,
            section.number,
            section.title,
            ', '.join(section.readers) or book.author_label,
            _librivox_duration(section.duration_seconds),
            section.language or book.language or '',
        )
        for index, section in enumerate(book.sections, 1)
    ]
    IPrint(
        tbl(
            rows,
            headers=('#', 'Feed section', 'Title', 'Reader', 'Duration', 'Language'),
            tablefmt='plain',
        ) if rows else '(no playable LibriVox sections found)',
        visible=visible,
    )


def _librivox_search(operation, arguments):
    limit, values = _command_option(arguments, '--limit')
    offset, values = _command_option(values, '--offset')
    result_limit = _librivox_integer(
        limit or LIBRIVOX_DEFAULT_LIMIT,
        name='result count',
        minimum=1,
        maximum=50,
    )
    result_offset = _librivox_integer(offset or 0, name='offset', minimum=0)
    if operation == 'recent':
        if len(values) > 1:
            raise LibrivoxError('Usage: librivox recent [days] [--limit N] [--offset N]')
        days = _librivox_integer(values[0] if values else 30, name='recent days', minimum=1, maximum=3660)
        books = LIBRIVOX.search('recent', limit=result_limit, offset=result_offset, days=days)
    else:
        query = ' '.join(values).strip()
        if not query:
            raise LibrivoxError(
                f'Usage: librivox {operation} <text> [--limit N] [--offset N]'
            )
        kind = 'title' if operation == 'search' else operation
        books = LIBRIVOX.search(kind, query, limit=result_limit, offset=result_offset)
    _print_librivox_results(books)
    return books


def _download_librivox_sections(book, sections, *, output_format, destination, assume_yes):
    if output_format not in _LIBRIVOX_DOWNLOAD_FORMATS:
        choices = ', '.join(sorted(_LIBRIVOX_DOWNLOAD_FORMATS))
        raise LibrivoxError(f'LibriVox download format must be one of: {choices}')
    output_directory = _download_destination(destination)
    downloads = []
    book_stem = clean_component(book.title, fallback=f'LibriVox {book.catalog_id}')[:80]
    for section in sections:
        media = LIBRIVOX.media(book, section)
        chapter_stem = clean_component(section.title, fallback='Section')[:80]
        filename = f'{book_stem} - {section.number:03d} - {chapter_stem}.{output_format}'
        downloads.append((media, output_directory / filename))
    existing = sum(path.exists() for _, path in downloads)
    overwrite = f'; {existing} existing file(s) will be overwritten' if existing else ''
    if not _confirm_action(
        f'Download {len(downloads)} section(s) from "{book.title}" as '
        f'{output_format.upper()} into "{output_directory}"{overwrite}?',
        assume_yes=assume_yes,
    ):
        IPrint('LibriVox download cancelled', visible=visible)
        return ()
    completed = []
    for media, path in downloads:
        completed.append(
            _download_media_link(
                media.original_uri,
                output_format=output_format,
                destination=path,
                bound_media=media,
                assume_yes=True,
            )
        )
    return tuple(completed)


def _librivox_media_coordinates(media):
    """Return stable book/section coordinates without exposing transport URLs."""
    if media is None:
        return None
    data = media.resolver_data
    book_id = str(data.get('librivox_book_id') or '').strip()
    section_id = str(data.get('librivox_section_id') or '').strip()
    if not book_id or not section_id:
        return None
    try:
        number = int(data.get('librivox_section_number'))
        count = int(data.get('librivox_section_count'))
    except (TypeError, ValueError, OverflowError):
        number = count = 0
    return book_id, section_id, number, count


def _librivox_book_queue(book_id):
    """Return this book's persistent queue entries in feed-section order."""
    rows = []
    for queue_position, item in enumerate(QUEUE.items()):
        coordinates = _librivox_media_coordinates(item.media)
        if coordinates is None or coordinates[0] != book_id:
            continue
        rows.append((coordinates[2] or queue_position + 1, queue_position, item))
    rows.sort(key=lambda row: (row[0], row[1]))
    return [row[2] for row in rows]


def _queue_librivox_book(book):
    """Append missing book sections and return all sections in catalog order."""
    media_items = [LIBRIVOX.media(book, section) for section in book.sections]
    existing_ids = {item.media.stable_id for item in QUEUE.items()}
    added = QUEUE.extend(media for media in media_items if media.stable_id not in existing_ids)
    for item in added:
        RECOMMENDER.record_event(
            item.media,
            'manual_queue',
            candidate=Candidate(item.media),
        )
    queue_by_identity = {}
    for item in QUEUE.items():
        queue_by_identity.setdefault(item.media.stable_id, item)
    ordered = [queue_by_identity[media.stable_id] for media in media_items]
    return ordered, added


def _play_librivox_queue_item(item):
    items = QUEUE.items()
    position = next(
        (index for index, queued in enumerate(items) if queued.queue_id == item.queue_id),
        None,
    )
    if position is None:
        raise LibrivoxError('The selected LibriVox chapter is no longer queued')
    selected = QUEUE.jump(position)
    _play_queue_item(selected)
    _emit_queue_desktop_state()
    return selected.media


def _play_librivox_book_section(book, chapter):
    chapter_number = _librivox_integer(
        chapter,
        name='chapter',
        minimum=1,
        maximum=len(book.sections),
    )
    ordered, _added = _queue_librivox_book(book)
    return _play_librivox_queue_item(ordered[chapter_number - 1])


def _current_librivox_media():
    """Prefer authoritative active media, then the persistent queue cursor."""
    snapshot = vas.controller.snapshot()
    if snapshot.media is not None:
        if _librivox_media_coordinates(snapshot.media) is None:
            raise LibrivoxError('The active media is not a LibriVox audiobook chapter')
        return snapshot.media, snapshot
    queued = QUEUE.current()
    if queued is None or _librivox_media_coordinates(queued.media) is None:
        raise LibrivoxError('No LibriVox audiobook chapter is active or selected')
    return queued.media, snapshot


def _resolve_librivox_reference(reference):
    if reference.casefold() != 'current':
        return LIBRIVOX.resolve(reference)
    media, _snapshot = _current_librivox_media()
    coordinates = _librivox_media_coordinates(media)
    if coordinates is None:
        raise LibrivoxError('The current media has no LibriVox book identity')
    book_id, _section_id, _number, _count = coordinates
    return LIBRIVOX.resolve(f'id:{book_id}')


def _print_current_librivox_chapter():
    media, snapshot = _current_librivox_media()
    coordinates = _librivox_media_coordinates(media)
    if coordinates is None:
        raise LibrivoxError('The current media has no LibriVox chapter identity')
    book_id, section_id, number, count = coordinates
    if number <= 0:
        queued = _librivox_book_queue(book_id)
        number = next(
            (index for index, item in enumerate(queued, 1) if item.media.stable_id == media.stable_id),
            0,
        )
    if count <= 0:
        count = max(number, len(_librivox_book_queue(book_id)))
    active = snapshot.media is not None and snapshot.media.stable_id == media.stable_id
    state = snapshot.state.value if active else 'selected in queue'
    position = _librivox_duration(snapshot.position) if active else ''
    rows = (
        ('Audiobook', media.album or media.title or 'LibriVox audiobook'),
        ('Chapter', f'{number}/{count}' if number and count else str(number or 'Unknown')),
        ('Title', media.title or 'Untitled chapter'),
        ('Reader', media.artist or 'Not supplied'),
        ('State', state),
        ('Position', position or 'Not currently playing'),
        ('Catalog ID', book_id),
        ('Section ID', section_id),
    )
    IPrint(tbl(rows, tablefmt='plain'), visible=visible)
    return {
        'book_id': book_id,
        'section_id': section_id,
        'chapter': number,
        'chapter_count': count,
        'state': state,
        'media_id': media.stable_id,
    }


def _navigate_librivox_book(operation, amount=1):
    """Navigate separate chapter resources without treating them as one file."""
    media, _snapshot = _current_librivox_media()
    coordinates = _librivox_media_coordinates(media)
    if coordinates is None:
        raise LibrivoxError('The current media has no LibriVox chapter identity')
    book_id, section_id, current_number, section_count = coordinates
    queued = _librivox_book_queue(book_id)
    if current_number <= 0:
        current_number = next(
            (
                index
                for index, item in enumerate(queued, 1)
                if (_librivox_media_coordinates(item.media) or ('', '', 0, 0))[1] == section_id
            ),
            0,
        )
    if section_count <= 0:
        section_count = len(queued)
    if current_number <= 0 or section_count <= 0:
        book = LIBRIVOX.resolve(f'id:{book_id}')
        current_number = next(
            (
                index
                for index, section in enumerate(book.sections, 1)
                if section.section_id == section_id
            ),
            0,
        )
        section_count = len(book.sections)
        queued, _added = _queue_librivox_book(book)
    if current_number <= 0:
        raise LibrivoxError('The current LibriVox chapter is no longer in this audiobook')
    target = {
        'first': 1,
        'last': section_count,
        'next': current_number + amount,
        'previous': current_number - amount,
    }.get(operation, amount)
    if target not in range(1, section_count + 1):
        raise LibrivoxError('No LibriVox chapter in that direction; book navigation does not wrap')
    selected = next(
        (
            item
            for item in queued
            if (_librivox_media_coordinates(item.media) or ('', '', 0, 0))[2] == target
        ),
        None,
    )
    if selected is None:
        book = LIBRIVOX.resolve(f'id:{book_id}')
        queued, _added = _queue_librivox_book(book)
        selected = queued[target - 1]
        section_count = len(queued)
    result = _play_librivox_queue_item(selected)
    IPrint(
        f'LibriVox chapter {target}/{section_count}: {result.title or "Untitled chapter"}',
        visible=visible,
    )
    return result


def _librivox_help():
    IPrint(
        'LibriVox public-domain audiobook catalog\n'
        '  librivox status|help\n'
        '  librivox search <title> [--limit N] [--offset N]\n'
        '  librivox author <surname> [--limit N] [--offset N]\n'
        '  librivox genre <genre> [--limit N] [--offset N]\n'
        '  librivox recent [days] [--limit N] [--offset N]\n'
        '  librivox show|chapters <result-number|id:catalog-id|current>\n'
        '  librivox play <result-number|id:catalog-id|current> [chapter]\n'
        '  librivox current|resume\n'
        '  librivox goto <chapter>|next [count]|previous [count]|first|last|restart\n'
        '  librivox queue <result-number|id:catalog-id|current> [chapter|all]\n'
        '  librivox download <result-number|id:catalog-id|current> [chapter|all] '
        '[--format mp3|flac|wav|m4a|opus] [--to <folder>] [--yes]\n'
        '  librivox rss <result-number|id:catalog-id|current>\n'
        '  librivox open <result-number|id:catalog-id|current> '
        '[catalog|text|archive|download|rss]\n'
        'Aliases: lv, libri. Playing a chapter appends missing sections of that book to the '
        'persistent queue, enabling automatic, next/previous, and restart-safe navigation. '
        'Search result numbers last only until the next LibriVox search; id:<catalog-id> is '
        'explicit and reusable.',
        visible=visible,
    )


_podbean_shelf = None


def _use_spoken_item(media, play_now):
    items = QUEUE.items()
    position = next((i for i, item in enumerate(items) if item.media.stable_id == media.stable_id
                     and item.media.original_uri == media.original_uri), None)
    if position is None:
        item = QUEUE.add(media)
        RECOMMENDER.record_event(media, 'manual_queue', candidate=Candidate(media))
        position = next(i for i, queued in enumerate(QUEUE.items()) if queued.queue_id == item.queue_id)
    if play_now:
        selected = QUEUE.jump(position)
        snapshot = vas.controller.snapshot()
        active = snapshot.media and snapshot.media.stable_id == media.stable_id
        if active and snapshot.state == PlaybackState.PAUSED:
            vas.controller.resume(origin='cli')
            _set_current_media_state(media)
        elif not active or snapshot.state not in {PlaybackState.PLAYING, PlaybackState.CROSSFADING}:
            _play_queue_item(selected)
    _emit_queue_desktop_state()


def podbean_command(arguments):
    global _podbean_shelf
    from mariana.podbean import PodbeanShelf
    if _podbean_shelf is None:
        _podbean_shelf = PodbeanShelf(DATABASE)
    IPrint(_podbean_shelf.command(arguments, _use_spoken_item), visible=visible)


def archivebook_command(arguments):
    from mariana.archive_books import archivebook_command as browse_archive
    IPrint(browse_archive(arguments, _use_spoken_item), visible=visible)


def librivox_command(arguments):
    """Browse and play the official LibriVox public-domain audiobook catalog."""
    operation = arguments[0].casefold() if arguments else 'help'
    values = list(arguments[1:])
    if operation in {'help', '?'}:
        if values:
            raise LibrivoxError('Usage: librivox help')
        _librivox_help()
        return None
    if operation == 'status':
        if values:
            raise LibrivoxError('Usage: librivox status')
        IPrint(
            f'LibriVox catalog integration: ready for on-demand requests; '
            f'no account or API key required; '
            f'last results: {LIBRIVOX.result_count}; API reference: {LIBRIVOX_API_INFO_URL}',
            visible=visible,
        )
        return {'last_results': LIBRIVOX.result_count, 'api': LIBRIVOX_API_INFO_URL}
    if operation in {'search', 'author', 'genre', 'recent'}:
        return _librivox_search(operation, values)
    if operation in {'show', 'chapters'}:
        if len(values) != 1:
            raise LibrivoxError(f'Usage: librivox {operation} <result-number|id:catalog-id>')
        book = _resolve_librivox_reference(values[0])
        if operation == 'show':
            _print_librivox_book(book)
        else:
            _print_librivox_chapters(book)
        return book
    if operation == 'play':
        if len(values) not in {1, 2}:
            raise LibrivoxError('Usage: librivox play <result-number|id:catalog-id> [chapter]')
        book = _resolve_librivox_reference(values[0])
        selector = values[1] if len(values) == 2 else '1'
        if selector.casefold() == 'all':
            raise LibrivoxError('Use librivox queue <reference> all to add the complete audiobook')
        LIBRIVOX.select_sections(book, selector)
        return _play_librivox_book_section(book, selector)
    if operation == 'queue':
        if len(values) not in {1, 2}:
            raise LibrivoxError(
                'Usage: librivox queue <result-number|id:catalog-id> [chapter|all]'
            )
        book = _resolve_librivox_reference(values[0])
        sections = LIBRIVOX.select_sections(book, values[1] if len(values) == 2 else 'all')
        media_items = [LIBRIVOX.media(book, section) for section in sections]
        queued = QUEUE.extend(media_items)
        for item in queued:
            RECOMMENDER.record_event(
                item.media,
                'manual_queue',
                candidate=Candidate(item.media),
            )
        IPrint(f'Queued {len(queued)} LibriVox section(s): {book.title}', visible=visible)
        _emit_queue_desktop_state()
        return queued
    if operation == 'current':
        if values:
            raise LibrivoxError('Usage: librivox current')
        return _print_current_librivox_chapter()
    if operation in {'goto', 'next', 'previous', 'prev', 'first', 'last'}:
        normalized = 'previous' if operation == 'prev' else operation
        if normalized == 'goto':
            if len(values) != 1:
                raise LibrivoxError('Usage: librivox goto <chapter>')
            amount = _librivox_integer(values[0], name='chapter', minimum=1)
        elif normalized in {'next', 'previous'}:
            if len(values) > 1:
                raise LibrivoxError(f'Usage: librivox {normalized} [positive-count]')
            amount = _librivox_integer(
                values[0] if values else 1,
                name='chapter count',
                minimum=1,
            )
        else:
            if values:
                raise LibrivoxError(f'Usage: librivox {normalized}')
            amount = 1
        return _navigate_librivox_book(normalized, amount)
    if operation == 'restart':
        if values:
            raise LibrivoxError('Usage: librivox restart')
        media, snapshot = _current_librivox_media()
        if snapshot.media is not None and snapshot.media.stable_id == media.stable_id:
            try:
                vas.controller.seek(0, origin='cli')
            except Exception as error:
                raise LibrivoxError('Could not restart the current LibriVox chapter') from error
            DESKTOP_CONTROL.emit('playback', _playback_status_projection().to_dict())
            IPrint(f'Restarted LibriVox chapter: {media.title or "Untitled chapter"}', visible=visible)
            return media
        selected = next(
            (item for item in QUEUE.items() if item.media.stable_id == media.stable_id),
            None,
        )
        if selected is None:
            raise LibrivoxError('The selected LibriVox chapter is no longer queued')
        return _play_librivox_queue_item(selected)
    if operation == 'resume':
        if values:
            raise LibrivoxError('Usage: librivox resume')
        media, snapshot = _current_librivox_media()
        if snapshot.media is not None and snapshot.media.stable_id == media.stable_id:
            if snapshot.state == PlaybackState.PAUSED:
                try:
                    vas.controller.resume(origin='cli')
                except Exception as error:
                    raise LibrivoxError('Could not resume the current LibriVox chapter') from error
                _set_current_media_state(media)
                DESKTOP_CONTROL.emit('playback', _playback_status_projection().to_dict())
                IPrint(f'Resumed LibriVox chapter: {media.title or "Untitled chapter"}', visible=visible)
                return media
            if snapshot.state in {PlaybackState.PLAYING, PlaybackState.CROSSFADING}:
                IPrint(f'LibriVox chapter is already playing: {media.title or "Untitled chapter"}', visible=visible)
                return media
        selected = next(
            (item for item in QUEUE.items() if item.media.stable_id == media.stable_id),
            None,
        )
        if selected is None:
            raise LibrivoxError('The selected LibriVox chapter is no longer queued')
        return _play_librivox_queue_item(selected)
    if operation == 'download':
        if values.count('--yes') > 1:
            raise LibrivoxError('Use --yes only once for a LibriVox download')
        assume_yes, values = _command_flag(values, '--yes')
        output_format, values = _command_option(values, '--format')
        destination, values = _command_option(values, '--to')
        if len(values) not in {1, 2}:
            raise LibrivoxError(
                'Usage: librivox download <result-number|id:catalog-id> [chapter|all] '
                '[--format mp3|flac|wav|m4a|opus] [--to <folder>] [--yes]'
            )
        book = _resolve_librivox_reference(values[0])
        sections = LIBRIVOX.select_sections(book, values[1] if len(values) == 2 else 'all')
        return _download_librivox_sections(
            book,
            sections,
            output_format=(output_format or 'mp3').casefold(),
            destination=destination,
            assume_yes=assume_yes,
        )
    if operation in {'rss', 'open'}:
        if operation == 'rss':
            if len(values) != 1:
                raise LibrivoxError('Usage: librivox rss <result-number|id:catalog-id>')
            reference, destination_name = values[0], 'rss'
        else:
            if len(values) not in {1, 2}:
                raise LibrivoxError(
                    'Usage: librivox open <result-number|id:catalog-id> '
                    '[catalog|text|archive|download|rss]'
                )
            reference = values[0]
            destination_name = values[1].casefold() if len(values) == 2 else 'catalog'
        book = _resolve_librivox_reference(reference)
        destinations = {
            'catalog': book.catalog_url,
            'text': book.text_url,
            'archive': book.archive_url,
            'download': book.zip_url,
            'rss': book.rss_url,
        }
        if destination_name not in destinations:
            raise LibrivoxError('LibriVox link must be catalog, text, archive, download, or rss')
        target = destinations[destination_name]
        if not target:
            raise LibrivoxError(f'This audiobook has no {destination_name} link')
        if not webbrowser.open(target):
            raise LibrivoxError(f'Could not open the LibriVox {destination_name} link')
        IPrint(f'Opened LibriVox {destination_name}: {book.title}', visible=visible)
        return target
    raise LibrivoxError(f'Unknown LibriVox operation: {operation}; use librivox help')


def _download_destination(value=None):
    if value:
        return Path(value).expanduser()
    configured = (SETTINGS.get('download') or {}).get('downloads folder')
    destination = Path(configured).expanduser() if configured else Path.home() / 'Music'
    if (SETTINGS.get('download') or {}).get('make a separate mariana folder within "downloads folder"', True):
        folder = ((SYSTEM_SETTINGS.get('system_settings') or {}).get('mariana_dl_dir') or 'Mariana Player')
        destination /= str(folder)
    return destination


def _default_download_media():
    """Prefer active playback, then restore the latest successful durable history identity."""
    snapshot = vas.controller.snapshot()
    if snapshot.media is not None and snapshot.state in {
        PlaybackState.BUFFERING,
        PlaybackState.PLAYING,
        PlaybackState.PAUSED,
        PlaybackState.SEEKING,
        PlaybackState.CROSSFADING,
    }:
        return _require_downloadable_online_media(snapshot.media), 'current media'
    row = DATABASE.fetchone(
        "SELECT e.stable_id FROM interaction_events e "
        "INNER JOIN media_items m ON m.stable_id=e.stable_id "
        "WHERE e.event_type='start' AND e.stable_id IS NOT NULL "
        "ORDER BY e.created_at DESC, e.id DESC LIMIT 1"
    )
    if not row:
        raise DownloadError('No active or recently played media is available')
    media = PREFERENCES.media(str(row['stable_id']))
    if media is None:
        raise DownloadError('The most recently played media identity is no longer available')
    return _require_downloadable_online_media(media, subject='most recently played media'), 'most recently played media'


def _download_media_link(
    media_url,
    *,
    output_format='mp3',
    destination=None,
    bound_media=None,
    assume_yes=False,
    confirm_subject=None,
):
    """Download through the existing generic path with one bound target and optional confirmation."""
    downloads = Path(SETTINGS['download']['downloads folder']).expanduser()
    default_stem = f'mariana-download-{int(time.time())}'
    if bound_media is not None:
        default_stem = clean_component(bound_media.title, fallback=default_stem)[:160]
    destination = Path(destination).expanduser() if destination is not None else downloads / f'{default_stem}.{output_format}'
    target = prepare_download_target(destination, output_format=output_format)
    if confirm_subject is not None:
        title = bound_media.title if bound_media is not None else None
        artist = bound_media.artist if bound_media is not None else None
        identity = f'{artist} — {title}' if artist and title else title or artist or 'Online media'
        overwrite = ' This will overwrite the existing file.' if target.existed else ''
        if not _confirm_action(
            f'Download {confirm_subject} "{identity}" as {output_format.upper()} to "{target.path}"?{overwrite}',
            assume_yes=assume_yes,
        ):
            IPrint('Download cancelled', visible=visible)
            return None
    elif target.existed and not _confirm_action(
        f'Overwrite existing download file "{target.path}"?',
        assume_yes=assume_yes,
    ):
        IPrint('Download cancelled', visible=visible)
        return None
    result = download_media(
        media_url,
        destination,
        output_format=output_format,
        ffmpeg_bin=MEDIA_TOOLS.get('ffmpeg bin'),
        output_target=target,
        media=bound_media or MediaRef(MediaSource.URL, media_url),
        artwork_lookup=ARTWORK.for_download,
    )
    IPrint(f'Downloaded: {result}', visible=visible)
    return result


def download_shortcut_command(arguments):
    """Confirm and download active or most-recent finite online media as MP3."""
    assume_yes, values = _confirmation_bypass(arguments)
    if values:
        raise DownloadError('Usage: dl [y|yes|--yes]')
    media, subject = _default_download_media()
    return _download_media_link(
        media.original_uri,
        bound_media=media,
        assume_yes=assume_yes,
        confirm_subject=subject,
    )


def download_media_link_command(arguments):
    """Parse the existing generic media-link download command."""
    values = list(arguments)
    if values.count('--yes') > 1:
        raise DownloadError('Use --yes only once for download overwrite approval')
    yes, values = _command_flag(values, '--yes')
    if len(values) not in (1, 2, 3):
        raise DownloadError(
            'Usage: download-ml <current|URL> [mp3|flac|wav|m4a|opus|mp4|mkv] [output path] [--yes]'
        )
    media_url = values[0]
    output_format = values[1].lower() if len(values) >= 2 else 'mp3'
    current_media = None
    if media_url.casefold() == 'current':
        current_media = _current_downloadable_media()
        media_url = current_media.original_uri
    destination = Path(values[2]).expanduser() if len(values) == 3 else None
    return _download_media_link(
        media_url,
        output_format=output_format,
        destination=destination,
        bound_media=current_media,
        assume_yes=yes,
    )


def _current_youtube_media():
    media = vas.controller.snapshot().media
    if media is None:
        # Older backends can expose a (title, page URL, stream URL) tuple only.
        if current_media_type == 0 and isinstance(currentsong, (tuple, list)) and len(currentsong) > 1:
            return MediaRef(MediaSource.YOUTUBE, str(currentsong[1]), title=str(currentsong[0]))
        raise DownloadJobError('No media is currently active')
    if media.source == MediaSource.LOCAL:
        raise DownloadJobError('The active track is already stored locally and will not be downloaded again')
    if media.source != MediaSource.YOUTUBE:
        raise DownloadJobError(
            'The active media is not a YouTube track; use "download-ml current" '
            'for downloadable online media'
        )
    return media


def _require_downloadable_online_media(media, *, subject='active media'):
    """Validate one already-bound media identity without resolving or exposing its URL."""
    if media.source == MediaSource.LOCAL:
        raise DownloadError(f'The {subject} is already stored locally and will not be downloaded again')
    if (
        media.source == MediaSource.RADIO
        or media.capabilities.live
        or not media.capabilities.finite
        or not media.capabilities.downloadable
    ):
        raise DownloadError(f'The {subject} is not downloadable')
    return media


def _current_downloadable_media():
    """Bind the active finite online item for the general media downloader."""
    media = vas.controller.snapshot().media
    if media is None:
        raise DownloadError('No media is currently active')
    return _require_downloadable_online_media(media)


def _confirm_download(message, *, assume_yes=False):
    return _confirm_action(message, assume_yes=assume_yes)


def _download_overwrite_message(targets):
    existing = [target.path for target in targets if target.existed]
    if not existing:
        return ''
    destinations = '\n'.join(f'  - {path}' for path in existing)
    return f'\nOverwrite {len(existing)} existing download file(s):\n{destinations}'


def _download_album_job(reference, values, *, quality, destination, yes):
    selector, values = _command_option(values, '--tracks')
    missing_only, values = _command_flag(values, '--missing-only')
    allow_partial, values = _command_flag(values, '--allow-partial')
    if values:
        raise DownloadJobError(f'Unknown album download option(s): {" ".join(values)}')
    album = ALBUMS.fetch(_album_reference(reference))
    tracks = ALBUMS.select_tracks(album, selector)
    unresolved = [track for track in tracks if track.media is None]
    if unresolved and not allow_partial:
        raise DownloadJobError(
            f'{len(unresolved)} selected album track(s) are unresolved; use --allow-partial to skip them'
        )
    downloadable = [
        track for track in tracks
        if track.media is not None and track.media.source == MediaSource.YOUTUBE
    ]
    if not downloadable:
        raise DownloadJobError('No selected album tracks require a YouTube download')
    edition = ' / '.join(
        value for value in (album.date, album.country, album.disambiguation) if value
    ) or 'edition unspecified'
    metadata = [
        {
            'title': track.title,
            'artist': track.artist,
            'album': album.title,
            'album_artist': album.album_artist,
            'disc_number': track.disc_number,
            'track_number': track.track_number,
            'position': track.position,
            'recording_mbid': track.recording_mbid,
            'release_mbid': track.release_mbid or album.release_mbid,
        }
        for track in downloadable
    ]
    media_items = [track.media for track in downloadable if track.media is not None]
    output_targets = DOWNLOADS.bind_output_targets(
        media_items,
        destination=destination,
        metadata=metadata,
        missing_only=missing_only,
    )
    if not _confirm_download(
        f'Download album {album.album_artist or "Unknown artist"} — {album.title} '
        f'({edition}); {len(downloadable)} track(s), {len(unresolved)} unresolved; '
        f'destination {destination}?{_download_overwrite_message(output_targets)}',
        assume_yes=yes,
    ):
        IPrint('Album download cancelled', visible=visible)
        return None
    return DOWNLOADS.create(
        media_items,
        kind='album',
        quality=quality,
        destination=destination,
        album_id=album.album_id,
        metadata=metadata,
        missing_only=missing_only,
        output_targets=output_targets,
    )


def download_video_command(arguments):
    assume_yes, values = _confirmation_bypass(arguments)
    if len(values) > 1:
        raise DownloadJobError('Usage: download-yv [YouTube URL] [y|yes|--yes]')

    media = None if values else _current_youtube_media()
    page = media.original_uri if media is not None else values[0]
    video_id = id_if_url_is_of_yt_format(page)
    if not video_id or not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        raise DownloadJobError('Invalid YouTube URL for video download. Use a YouTube recording link.')
    url = f'https://www.youtube.com/watch?v={video_id}'
    label = media.title if media is not None and media.title else url
    if not assume_yes:
        answer = input(f'Download YouTube video "{label}"? (y/N): ').strip().casefold()
        while answer not in {'', 'y', 'yes', 'n', 'no'}:
            answer = input('Please enter yes or no: ').strip().casefold()
        if answer not in {'y', 'yes'}:
            IPrint('Video download cancelled.', visible=visible)
            return

    SAY(visible=visible, display_message='YouTube video download started in this Mariana session.',
        log_message='Download confirmed and initiated', log_priority=3)
    start_youtube_download({
        'SETTINGS': SETTINGS, 'SYSTEM_SETTINGS': SYSTEM_SETTINGS, 'media_urls': url,
        'typ': 1, 'quality': None, 'make_separate_mariana_dl_dir': None, 'dry_run': False,
    })


def download_audio_command(arguments):
    values = list(arguments)
    if values and values[0].lower() == 'status':
        if len(values) > 2:
            raise DownloadJobError('Usage: download-ya status [job-id]')
        jobs = DOWNLOADS.status(values[1] if len(values) > 1 else None)
        rows = [
            (
                job['job_id'],
                job['kind'],
                job['state'],
                f"{job['completed_items']}/{job['total_items']}",
                job.get('current_position') or '',
                job.get('error') or '',
            )
            for job in jobs
        ]
        IPrint(
            tbl(rows, headers=('Job', 'Kind', 'State', 'Done', 'Current', 'Error'), tablefmt='plain')
            if rows else '(no download jobs)',
            visible=visible,
        )
        return jobs
    if values and values[0].lower() in {'pause', 'resume', 'cancel'}:
        if len(values) != 2:
            raise DownloadJobError(f'Usage: download-ya {values[0].lower()} <job-id>')
        action = values[0].lower()
        job = getattr(DOWNLOADS, action)(values[1])
        IPrint(f'Download job {job.job_id}: {job.state.value}', visible=visible)
        return job

    album_mode, values = _command_flag(values, '--album')
    track_mode, values = _command_flag(values, '--track')
    quality, values = _command_option(values, '--quality')
    destination_value, values = _command_option(values, '--to')
    yes, values = _confirmation_bypass(values, preserve_single_bare=album_mode)
    quality = (quality or 'best').lower()
    destination = _download_destination(destination_value)
    if quality not in {'best', 'worst'}:
        raise DownloadJobError('Download quality must be best or worst')
    if destination.exists() and not destination.is_dir():
        raise DownloadJobError('Download destination must be a directory')
    if album_mode and track_mode:
        raise DownloadJobError('Choose either --album or --track, not both')
    if album_mode:
        reference = values.pop(0) if values and not values[0].startswith('--') else 'current'
        job = _download_album_job(
            reference,
            values,
            quality=quality,
            destination=destination,
            yes=yes,
        )
    else:
        if any(value.startswith('--') for value in values):
            raise DownloadJobError(f'Unknown track download option(s): {" ".join(values)}')
        if len(values) > 1:
            raise DownloadJobError('Usage: download-ya [current|<YouTube-video-URL>] [--track] [options]')
        target = values[0] if values else 'current'
        media = _current_youtube_media() if target == 'current' else MediaRef(MediaSource.YOUTUBE, target)
        metadata = [{'title': media.title, 'artist': media.artist}]
        output_targets = DOWNLOADS.bind_output_targets(
            [media], destination=destination, metadata=metadata
        )
        if not _confirm_download(
            f'Download YouTube audio {media.title or media.original_uri} to {destination}?'
            f'{_download_overwrite_message(output_targets)}',
            assume_yes=yes,
        ):
            IPrint('Audio download cancelled', visible=visible)
            return None
        job = DOWNLOADS.create(
            [media],
            kind='track',
            quality=quality,
            destination=destination,
            metadata=metadata,
            output_targets=output_targets,
        )
    del track_mode
    if job:
        IPrint(f'Download job queued: {job.job_id}', visible=visible)
    return job


def library_command(arguments):
    operation = arguments[0].lower() if arguments else 'status'
    if operation == 'roots':
        rows = [
            (
                root['path'],
                root.get('origin', 'library-file'),
                root['kind'],
                'online' if root['available'] else 'offline',
                root['error'] or '',
            )
            for root in LIBRARY.sync_roots()
        ]
        IPrint(
            tbl(rows, headers=('Path', 'Origin', 'Kind', 'State', 'Error'), tablefmt='plain')
            if rows else '(no roots)',
            visible=visible,
        )
    elif operation == 'scan':
        mode = arguments[1].lower() if len(arguments) > 1 else 'changed'
        result = LIBRARY.scan(mode)
        reload_sounds(quick_load=True)
        IPrint(
            f'Library scan complete: {result.discovered} discovered, {result.changed} changed, '
            f'{result.unavailable_roots} unavailable roots, {result.errors} errors',
            visible=visible,
        )
    elif operation == 'status':
        _refresh_scanned_library()
        status = LIBRARY_SERVICE.status()
        files = status['files']
        service = status['service']
        IPrint(
            f"Library: {files.get('available') or 0} available, {files.get('missing') or 0} missing; "
            f"profiler={'paused' if service['paused'] else 'running' if service['running'] else 'stopped'}",
            visible=visible,
        )
        IPrint(f"Numbered library: {len(_sound_files)}", visible=visible)
        if readers := status.get('metadata_readers'):
            IPrint(
                f"Library profiles this session · Mutagen only {readers['mutagen']} · FFprobe {readers['ffprobe']}",
                visible=visible,
            )
        if status['jobs']:
            IPrint(tbl(
                [(job['stage'], job['status'], job['count']) for job in status['jobs']],
                headers=('Stage', 'State', 'Count'),
                tablefmt='plain',
            ), visible=visible)
    elif operation in {'pause', 'resume'}:
        LIBRARY_SERVICE.pause() if operation == 'pause' else LIBRARY_SERVICE.resume()
        IPrint(f'Library profiler {operation}d', visible=visible)
    elif operation == 'errors':
        errors = LIBRARY.errors()
        IPrint(tbl(
            [(error['library_id'], error['stage'], error['attempts'], error['canonical_path'], error['error_text']) for error in errors],
            headers=('ID', 'Stage', 'Attempts', 'Path', 'Error'),
            tablefmt='plain',
        ) if errors else '(no profiling errors)', visible=visible)
    elif operation == 'jobs':
        if len(arguments) < 2:
            raise LibraryError('Usage: library jobs <index|path|library-id>')
        info = LIBRARY.info(' '.join(arguments[1:]))
        if not info:
            raise LibraryError('Unknown library item')
        jobs = LIBRARY.jobs_for(info['library_id'])
        now = time.time()
        rows = [
            (job['stage'], job['status'], job['attempts'],
             f"{math.ceil(job['next_retry'] - now)}s" if job['status'] == 'failed' and job['next_retry'] > now else '',
             job['error_text'] or '')
            for job in jobs
        ]
        IPrint(tbl(rows, headers=('Stage', 'State', 'Attempts', 'Retry in', 'Error'), tablefmt='plain')
               if rows else '(no profiling jobs for this track)', visible=visible)
        return jobs
    elif operation == 'retry':
        target = None
        if len(arguments) > 1 and arguments[1].lower() != 'all':
            info = LIBRARY.info(' '.join(arguments[1:]))
            if not info:
                raise LibraryError('Unknown library item')
            target = info['library_id']
        IPrint(f'Reset {LIBRARY.retry(target)} failed profiling jobs', visible=visible)
    elif operation == 'verify':
        result = LIBRARY.verify()
        IPrint(f"Database: {result['database']}; unavailable indexed paths: {len(result['unavailable_paths'])}", visible=visible)
    elif operation == 'clean':
        yes, values = _confirmation_bypass(arguments[1:])
        if values != ['--missing']:
            raise LibraryError('Usage: library clean --missing [y|yes|--yes]')
        if not _confirm_action('Permanently remove every missing-file tombstone?', assume_yes=yes):
            IPrint('Library cleanup cancelled', visible=visible)
            return None
        IPrint(f'Removed {LIBRARY.clean_missing()} missing library records; media files were not deleted', visible=visible)
    elif operation == 'info' and len(arguments) > 1:
        result = LIBRARY.info(' '.join(arguments[1:]))
        if not result:
            raise LibraryError('Unknown library item')
        IPrint(json.dumps(result, indent=2, ensure_ascii=False, default=str), visible=visible)
    else:
        raise LibraryError(f'Unknown library operation: {operation}')


def _format_sleep_duration(seconds):
    total = max(0, int(round(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}'


def sleep_command(arguments):
    if not arguments or arguments[0].lower() == 'status':
        status = SLEEP_TIMER.status()
        if not status.active:
            IPrint('Sleep timer is inactive', visible=visible)
        else:
            IPrint(
                f'Sleep timer: {_format_sleep_duration(status.remaining_seconds)} remaining; '
                f'action={status.action.value}; fade={_format_sleep_duration(status.fade_seconds)}',
                visible=visible,
            )
        return status
    if arguments[0].lower() == 'cancel':
        cancelled = SLEEP_TIMER.cancel()
        IPrint('Sleep timer cancelled' if cancelled else 'Sleep timer was not active', visible=visible)
        return SLEEP_TIMER.status()

    duration = parse_duration(arguments[0])
    action = SleepAction.PAUSE
    fade = None
    index = 1
    if index < len(arguments) and arguments[index].lower() in {'pause', 'stop'}:
        action = SleepAction(arguments[index].lower())
        index += 1
    if index < len(arguments):
        if arguments[index].lower() != 'fade' or index + 2 != len(arguments):
            raise ValueError('Usage: sleep <duration> [pause|stop] [fade <duration>]')
        fade = parse_duration(arguments[index + 1])
    status = SLEEP_TIMER.start(duration, action=action, fade_seconds=fade)
    IPrint(
        f'Sleep timer set for {_format_sleep_duration(duration)}; action={action.value}; '
        f'fade={_format_sleep_duration(status.fade_seconds)}',
        visible=visible,
    )
    return status


def _install_rsgain_and_resume(resume):
    def use_installed(path):
        analyzer = RSGainAnalyzer(str(path))
        try:
            verified = analyzer.verify()
        except LoudnessError as error:
            raise ValueError(str(error)) from None
        with _SETTINGS_WRITE_LOCK:
            configured = {**SETTINGS.get('media tools', {}), 'rsgain bin': str(path.parent)}
            save_user_settings({**SETTINGS, 'media tools': configured}, RUNTIME_PATHS.settings)
            SETTINGS['media tools'] = configured
            MEDIA_TOOLS.update(configured)
            LIBRARY.rsgain = analyzer
        return resume(verified)

    result = _install_and_resume('rsgain', 'rsgain', use_installed)
    if isinstance(result, str):
        IPrint(result, visible=visible)
    return result


def _verify_replaygain(verified):
    path, version = verified
    IPrint(f'ReplayGain analyzer verified: available ({version}; {path}). Scans are read-only and never modify media.',
           visible=visible)
    return verified


def _schedule_replaygain(mode, info=None):
    library_id = info['library_id'] if info else None

    def schedule():
        if info:
            LIBRARY.loudness.delete(library_id)
        LIBRARY_SERVICE.enable_loudness()
        if info:
            LIBRARY.schedule_loudness(mode, library_id)
            IPrint(f"Scheduled loudness rescan for {info['canonical_path']}", visible=visible)
        else:
            count = LIBRARY.schedule_loudness(mode)
            IPrint(f'Scheduled loudness analysis for {count} track(s)', visible=visible)

    try:
        LIBRARY.rsgain.resolve()
    except MissingRSGain:
        if LIBRARY.loudness_scan_needs_analyzer(mode, library_id):
            return _install_rsgain_and_resume(lambda _verified: schedule())
    return schedule()


def replaygain_command(arguments):
    operation = arguments[0].lower() if arguments else 'status'
    if operation in {'status', 'verify'}:
        snapshot = vas.controller.snapshot()
        media = snapshot.media
        profile = LIBRARY.loudness.get(media.stable_id) if media else None
        analyzer = getattr(LIBRARY, 'rsgain', RSGainAnalyzer(MEDIA_TOOLS.get('rsgain bin')))
        try:
            analyzer_path, analyzer_version = analyzer.verify()
            analyzer_status = f'available ({analyzer_version}; {analyzer_path})'
        except LoudnessError as error:
            if operation == 'verify' and isinstance(error, MissingRSGain):
                return _install_rsgain_and_resume(_verify_replaygain)
            analyzer_status = f'unavailable ({error})'
        if operation == 'verify':
            if analyzer_status.startswith('unavailable'):
                raise LoudnessError(analyzer_status)
            return _verify_replaygain((analyzer_path, analyzer_version))
        state = 'on' if vas.controller.replaygain_enabled else 'off'
        profile_status = profile.source if profile else ('not analyzed for current track' if media else 'no active track')
        IPrint(
            f'ReplayGain: {state}; mode={vas.controller.replaygain_mode}; '
            f'preamp={vas.controller.replaygain_preamp_db:g} dB; applied={snapshot.replaygain_db:g} dB; '
            f'profile={profile_status}; analyzer={analyzer_status}',
            visible=visible,
        )
        return snapshot
    if operation == 'on':
        mode = arguments[1].lower() if len(arguments) > 1 else vas.controller.replaygain_mode
        vas.controller.configure_replaygain(enabled=True, mode=mode)
        REPLAYGAIN_SETTINGS.update({'enabled': True, 'mode': mode})
        DATABASE.set_state('replaygain', REPLAYGAIN_SETTINGS)
        LIBRARY_SERVICE.enable_loudness()
        scheduled = LIBRARY.schedule_loudness('changed')
        IPrint(f'ReplayGain enabled in {mode} mode; {scheduled} track(s) scheduled for analysis', visible=visible)
    elif operation == 'off':
        vas.controller.configure_replaygain(enabled=False)
        REPLAYGAIN_SETTINGS['enabled'] = False
        DATABASE.set_state('replaygain', REPLAYGAIN_SETTINGS)
        IPrint('ReplayGain disabled', visible=visible)
    elif operation == 'mode' and len(arguments) == 2:
        mode = arguments[1].lower()
        vas.controller.configure_replaygain(mode=mode)
        REPLAYGAIN_SETTINGS['mode'] = mode
        DATABASE.set_state('replaygain', REPLAYGAIN_SETTINGS)
        IPrint(f'ReplayGain mode: {mode}', visible=visible)
    elif operation == 'preamp' and len(arguments) == 2:
        value = float(arguments[1])
        vas.controller.configure_replaygain(preamp_db=value)
        REPLAYGAIN_SETTINGS['preamp db'] = value
        DATABASE.set_state('replaygain', REPLAYGAIN_SETTINGS)
        IPrint(f'ReplayGain preamp: {value:g} dB', visible=visible)
    elif operation == 'scan':
        mode = arguments[1].lower() if len(arguments) > 1 else 'changed'
        return _schedule_replaygain(mode)
    elif operation == 'rescan' and len(arguments) > 1:
        info = LIBRARY.info(' '.join(arguments[1:]))
        if not info:
            raise LibraryError('Unknown library item')
        return _schedule_replaygain('full', info)
    else:
        raise ValueError(
            'Usage: replaygain [on [track|album|auto]|off|status|mode <mode>|preamp <dB>|'
            'scan [changed|full]|rescan <library-id|path>|verify]'
        )


def broadcast_command(arguments):
    operation = arguments[0].lower() if arguments else 'status'
    if operation == 'profiles':
        rows = [
            (profile.name, profile.codec, f'{profile.bitrate_kbps} kbps', profile.station_name)
            for profile in BROADCASTER.profiles.values()
        ]
        IPrint(tbl(rows, headers=('Profile', 'Codec', 'Bitrate', 'Station'), tablefmt='plain') if rows else '(no broadcast profiles)', visible=visible)
    elif operation == 'credentials' and len(arguments) >= 3:
        action = arguments[1].lower()
        values = list(arguments[2:])
        yes = False
        if action == 'delete':
            yes, values = _confirmation_bypass(values, preserve_single_bare=True)
        if len(values) != 1:
            raise BroadcastError(
                'Usage: broadcast credentials set|status <profile> | '
                'broadcast credentials delete <profile> [y|yes|--yes]'
            )
        name = values[0]
        if name not in BROADCASTER.profiles:
            raise BroadcastError(f'Unknown broadcast profile: {name}')
        reference = BROADCASTER.profiles[name].reference
        if action == 'set':
            BROADCASTER.credentials.set(reference, getpass(f'Icecast password for {name}: '))
            IPrint(f'Credential stored in the operating-system keychain for {name}', visible=visible)
        elif action == 'delete':
            if not _confirm_action(f'Delete the stored broadcast credential for "{name}"?', assume_yes=yes):
                IPrint('Broadcast credential deletion cancelled', visible=visible)
                return None
            deleted = BROADCASTER.credentials.delete(reference)
            IPrint('Credential deleted' if deleted else 'No keychain credential was stored', visible=visible)
        elif action == 'status':
            status = BROADCASTER.credentials.status(reference)
            IPrint(
                f'Credential for {name}: {"available" if status["available"] else "missing"}; '
                f'source={status["source"]}; headless override={status["environment"]}',
                visible=visible,
            )
        else:
            raise BroadcastError('Usage: broadcast credentials set|delete|status <profile>')
    elif operation in {'start', 'test'} and len(arguments) == 2:
        if operation == 'start':
            BROADCASTER.start(arguments[1])
            media = vas.controller.snapshot().media
            if media:
                BROADCASTER.metadata(' - '.join(value for value in (media.artist, media.title) if value) or media.title)
            IPrint(f'Broadcast connecting with profile {arguments[1]}', visible=visible)
        else:
            IPrint(
                'Broadcast connection test passed' if BROADCASTER.test(arguments[1]) else 'Broadcast connection test failed',
                visible=visible,
            )
    elif operation == 'stop':
        BROADCASTER.stop()
        IPrint('Broadcast stopped', visible=visible)
    elif operation == 'status':
        status = BROADCASTER.snapshot()
        IPrint(
            f'Broadcast: {status.state.value}; profile={status.profile or "none"}; codec={status.codec or "none"}; '
            f'reconnects={status.reconnects}; dropped blocks={status.dropped_blocks}; '
            f'title={status.title or "none"}; error={status.error or "none"}',
            visible=visible,
        )
        return status
    else:
        raise BroadcastError(
            'Usage: broadcast [profiles|credentials set|delete|status <profile>|test <profile>|'
            'start <profile>|stop|status]'
        )


def prepare_update():
    backup_root = RUNTIME_PATHS.state('backups', f'pre-{__version__}-{int(time.time())}')
    backup_root.mkdir(parents=True, exist_ok=False)
    database_backup = DATABASE.backup(backup_root / 'mariana.db')
    copied = []
    for source in (RUNTIME_PATHS.settings, RUNTIME_PATHS.library_file, RUNTIME_PATHS.user_data):
        if source.is_file():
            destination = backup_root / source.name
            shutil.copy2(source, destination)
            copied.append(destination.name)
    manifest = backup_root / 'manifest.json'
    manifest.write_text(
        json.dumps({'version': __version__, 'database': database_backup.name, 'files': copied}, indent=2),
        encoding='utf-8',
    )
    DESKTOP_CONTROL.emit('update-prepared', {'backup': str(backup_root)})
    IPrint(f'Update backup prepared at {backup_root}', visible=visible)
    return backup_root


def youtube_browser_profile():
    return SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile') or None


def _offer_youtube_signin(error, *, native_terminal):
    """Ask once inside a local command, and keep retry tied to that command."""
    if not native_terminal or not visible or sys.platform not in ('win32', 'darwin', 'linux'):
        return False
    detail = str(getattr(error, 'cause', None) or error).casefold()
    if any(marker in detail for marker in (
        '429', 'rate limit', 'rate-limit', 'too many requests', 'private video', 'age-restrict', 'confirm your age',
    )):
        return False
    if not any(marker in detail for marker in (
        'sign in to confirm', 'not a bot', 'requires a signed-in browser session', 'login required',
    )):
        return False
    if not FOCUS_MODE.allows_command(['youtube', 'auth', 'signin']):
        return False

    reference = youtube_browser_profile()
    try:
        if reference:
            browser = reference.partition(':')[0].casefold()
            if browser != 'firefox' and (browser != 'edge' or sys.platform != 'win32' or os.getenv('MARIANA_REVIEW_FIREFOX')):
                return False
            if not _confirm_action(f'YouTube needs sign-in. Open the selected {browser.title()} profile?'):
                return False
        else:
            choices = {'f': 'firefox'}
            if sys.platform == 'win32' and not os.getenv('MARIANA_REVIEW_FIREFOX'):
                choices['e'] = 'edge:Default'
            options = '[F]irefox or [E]dge' if 'e' in choices else '[F]irefox'
            choice = input(f'YouTube needs sign-in. Open {options} (Enter cancels): ').strip().casefold()
            reference = choices.get(choice)
            if not reference:
                return False
        youtube_auth_command(['signin', reference], for_retry=True)
        return _confirm_action('Finished signing in and closed the browser window? Retry this YouTube request?')
    except (EOFError, KeyboardInterrupt):
        return False
    except (OSError, ValueError, YouTubeError) as signin_error:
        report_youtube_error(signin_error, 'sign-in')
        return False


def report_youtube_error(error, operation='operation'):
    profile = youtube_browser_profile()
    message = youtube_error_message(error, profile)
    if message is None:
        message = str(error) if isinstance(error, MediaFailure) else f'YouTube {operation} failed: {error}'
    message = display_media_error(message)
    SAY(
        visible=visible,
        display_message=message,
        log_message=f'YouTube {operation} failed: {display_media_error(str(error))}',
        log_priority=2,
    )
    return message


_YOUTUBE_AUTH_USAGE = (
    'Usage: youtube auth [status|set <browser[:profile]>|signin <browser[:profile]>|clear|test <YouTube URL>]'
)


def _firefox_signin_profile(root, requested):
    """Resolve an explicit Firefox profile to the same path for launch and yt-dlp."""
    import configparser

    if requested and Path(requested).is_absolute():
        profile = Path(requested)
    else:
        config = configparser.ConfigParser(interpolation=None)
        try:
            config.read(root / 'profiles.ini', encoding='utf-8-sig')
        except configparser.Error as error:
            raise ValueError('Firefox profiles could not be read. Use the folder shown in about:profiles.') from error
        sections = [section for section in config.sections() if section.startswith('Profile')]
        if requested:
            matches = {
                root / path for section in sections
                if (path := config.get(section, 'Path', fallback=''))
                and requested in {config.get(section, 'Name', fallback=''), Path(path).name}
            }
        else:
            matches = {
                root / path for section in config.sections() if section.startswith('Install')
                if (path := config.get(section, 'Default', fallback=''))
            }
            if not matches:
                matches = {
                    root / path for section in sections
                    if (path := config.get(section, 'Path', fallback=''))
                    and (config.get(section, 'Default', fallback='') == '1' or len(sections) == 1)
                }
        if len(matches) != 1:
            raise ValueError(
                'Choose one Firefox profile from about:profiles, then run '
                'youtube auth signin "firefox:<profile folder or name>".'
            )
        profile = matches.pop()
    if not profile.is_dir():
        raise ValueError('That Firefox profile folder does not exist.')
    return profile.resolve()


def _open_youtube_signin(reference):
    from mariana.browser_signin import firefox_locations

    browser, _, requested = reference.partition(':')
    browser = browser.casefold()
    private = os.getenv('MARIANA_REVIEW_FIREFOX')
    if private and browser != 'firefox':
        raise ValueError('Only the isolated Firefox profile is available during review.')
    if sys.platform != 'win32':
        if browser != 'firefox' or sys.platform not in ('linux', 'darwin'):
            raise ValueError('Use Firefox for guided sign-in or select a browser with youtube auth set.')
        executable, root = firefox_locations(sys.platform)
        profile = _firefox_signin_profile(root, requested)
        if private and profile != Path(private).resolve():
            raise ValueError('Select the isolated Firefox profile.')
        sp.Popen([executable, '--no-remote', '--profile', str(profile), '--new-window', 'https://www.youtube.com/'])
        return f'firefox:{profile}'
    branches = {
        'firefox': Path('Mozilla Firefox/firefox.exe'),
        'edge': Path('Microsoft/Edge/Application/msedge.exe'),
    }
    if browser not in branches:
        raise ValueError('Choose Firefox or Edge for guided sign-in. For other browsers, use youtube auth set.')

    branch = branches[browser]
    candidates = [
        Path(root) / branch for var in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA')
        if (root := os.environ.get(var))
    ]
    executable = next((str(path) for path in candidates if path.is_file()), None) or shutil.which(branch.name)
    if executable is None:
        raise ValueError(f'{browser.title()} was not found. Open YouTube in that browser and use youtube auth set.')

    if browser == 'firefox':
        root = os.environ.get('APPDATA')
        if not root:
            raise ValueError('Firefox profile location is unavailable. Use youtube auth set.')
        profile = _firefox_signin_profile(Path(root) / 'Mozilla/Firefox', requested)
        if private and profile != Path(private).resolve():
            raise ValueError('Select the isolated Firefox profile.')
        options = ['--profile', str(profile), '--new-window']
        if private:
            options.insert(0, '--no-remote')
    else:
        profile = requested or 'Default'
        if not re.fullmatch(r'Default|Profile [0-9]+', profile):
            raise ValueError('Choose an Edge profile folder such as Default or Profile 1. See edge://version.')
        root = os.environ.get('LOCALAPPDATA')
        if not root or not (Path(root) / 'Microsoft/Edge/User Data' / profile).is_dir():
            raise ValueError('That Edge profile does not exist. Create or select one in Edge first.')
        options = [f'--profile-directory={profile}', '--new-window']

    # The browser owns sign-in and its cookie store. Launch a regular window.
    sp.Popen([executable, *options, 'https://www.youtube.com/'])
    return f'{browser}:{profile}'


def youtube_auth_command(arguments, *, for_retry=False):
    operation = arguments[0].lower() if arguments else 'status'
    current = youtube_browser_profile()
    if operation == 'status':
        message = ('YouTube browser profile configured.' if current else
                   'YouTube browser profile not configured (anonymous access).')
        IPrint(message, visible=visible)
        return current
    if operation in {'set', 'signin'}:
        if len(arguments) < 2:
            raise ValueError(f'Usage: youtube auth {operation} <browser[:profile]>')
        profile = ' '.join(arguments[1:]).strip().strip('"\'')
        if not parse_browser_profile(profile):
            raise ValueError('Choose a browser profile.')
        if operation == 'signin':
            profile = _open_youtube_signin(profile)
    elif operation in {'clear', 'off', 'unset'}:
        if len(arguments) != 1:
            raise ValueError('Usage: youtube auth clear')
        profile = None
    elif operation == 'test':
        recording = youtube_recording_id(arguments[1]) if len(arguments) == 2 else None
        if not recording:
            raise ValueError('Usage: youtube auth test <YouTube recording URL>')
        result = resolve_stream(f'https://www.youtube.com/watch?v={recording}', browser_profile=current)
        IPrint(f'YouTube access test passed: {result.get("title") or "media resolved"}', visible=visible)
        return result
    else:
        raise ValueError(
            _YOUTUBE_AUTH_USAGE
        )

    sources = SETTINGS.setdefault('sources', {})
    youtube_settings = sources.setdefault('youtube', {})
    previous = youtube_settings.get('browser profile')
    youtube_settings['browser profile'] = profile
    try:
        save_user_settings(SETTINGS, RUNTIME_PATHS.settings)
    except Exception:
        youtube_settings['browser profile'] = previous
        raise
    YT_query.configure(browser_profile=profile)
    vas.set_youtube_browser_profile(profile)
    if operation == 'signin':
        if not for_retry:
            IPrint(
                'Finish signing in in the browser. Close that window when ready, then run '
                'youtube auth test <YouTube URL> and retry your request.',
                visible=visible,
            )
    elif profile:
        IPrint(
            'YouTube browser profile configured. Cookies are read by yt-dlp only during YouTube commands.',
            visible=visible,
        )
    else:
        IPrint('YouTube browser authentication cleared; anonymous access is active.', visible=visible)
    return profile


def _offer_public_relay(*, retry=False):
    from mariana.live_rooms import PUBLIC_ROUTES
    from mariana.relay_setup import offer

    if visible and paired_picture.browser() is None and (retry or PUBLIC_ROUTES.tunnel is None):
        offer(ask=input, report=lambda text: IPrint(text, visible=visible), retry=retry)


def _live_host_command(args, native):
    if native and args and args[0].casefold() == 'start' and not os.environ.get('MARIANA_LIVE_ORIGIN'):
        _offer_public_relay()
    return IPrint(LIVE_ROOMS.command(args), visible=visible)


def tools_command(arguments):
    operation = arguments[0].lower() if arguments else 'status'
    if operation == 'status':
        status = discover_media_tools(SETTINGS)
        rows = []
        for name in ('ffmpeg', 'ffprobe', 'ffplay', 'fpcalc', 'rsgain'):
            rows.append((name, status.executables.get(name) or 'not found', status.versions.get(name) or 'unavailable'))
        javascript = find_javascript_runtime()
        rows.append((javascript[0] if javascript else 'JavaScript', javascript[1] if javascript else 'not found', 'available' if javascript else 'unavailable'))
        IPrint(tbl(rows, headers=('Tool', 'Resolved path', 'Version'), tablefmt='plain'), visible=visible)
        return rows
    if operation == 'setup':
        status = setup_media_tools(SETTINGS, paths=RUNTIME_PATHS, manager=TOOLCHAIN)
        _offer_public_relay(retry=True)
        MEDIA_TOOLS.update(load_user_settings().get('media tools', {}))
        IPrint(
            'Media tools are configured. Restart Mariana if you selected manually installed paths.',
            visible=visible,
        )
        return status
    if operation in {'install', 'repair'}:
        root = TOOLCHAIN.install_recommended(progress=lambda message: IPrint(message, visible=visible))
        IPrint(f'Managed media tools are ready at {root}', visible=visible)
        return root
    raise ValueError('Usage: tools [status|setup|install|repair]')


def setup_command(arguments):
    operation = arguments[0].lower() if arguments else 'status'
    if operation == 'status':
        try:
            state = SETUP_STORE.load()
            IPrint(
                f'Setup: {state.status}; current={state.current_step or "none"}; '
                f'completed={", ".join(state.completed_steps) or "none"}',
                visible=visible,
            )
            return state
        except SetupStateError as error:
            IPrint(f'Setup state is corrupt: {error}', visible=visible)
            return None
    if operation == 'repair':
        backup = SETUP_STORE.repair()
        IPrint(f'Setup state repaired; backup={backup or "none"}. Run "setup resume".', visible=visible)
        return SETUP_STORE.load()
    if operation == 'restart':
        yes, values = _confirmation_bypass(arguments[1:])
        if values:
            raise ValueError('Usage: setup restart [y|yes|--yes]')
        if not _confirm_action('Restart first-run setup progress?', assume_yes=yes):
            IPrint('Setup restart cancelled', visible=visible)
            return SETUP_STORE.load()
        SETUP_STORE.reset()
    elif operation != 'resume':
        raise ValueError('Usage: setup status|resume|restart|repair')
    import first_boot_setup

    skipped = first_boot_setup.fbs(SYSTEM_SETTINGS, SETUP_STORE)
    reload_sounds(quick_load=False)
    if skipped:
        IPrint('Setup completed; playback was not started', visible=visible)
    return SETUP_STORE.load()


def radio_command(arguments):
    operation = arguments[0].lower() if arguments else 'list'
    if operation == 'list':
        stations = RADIO.list(favorites=len(arguments) > 1 and arguments[1] == 'favorites')
        IPrint(tbl([(station.slug, station.name, station.provider) for station in stations], headers=('ID', 'Station', 'Source'), tablefmt='plain'), visible=visible)
    elif operation == 'search':
        stations = RADIO.search(' '.join(arguments[1:]))
        IPrint(tbl([(station.slug, station.name, station.country or '') for station in stations], headers=('ID', 'Station', 'Country'), tablefmt='plain'), visible=visible)
    elif operation == 'play':
        station = RADIO.get(arguments[1])
        endpoint = RADIO.endpoints(station)[0]
        credential = RADIO.credential(station.station_id) or {}
        item = QUEUE.add(
            MediaRef(
                MediaSource.RADIO,
                endpoint,
                title=station.name,
                resolver_data={
                    'station_id': station.station_id,
                    'station_slug': station.slug,
                    'endpoints': RADIO.endpoints(station),
                    'credential_ref': credential.get('reference'),
                    'credential_username': credential.get('username'),
                },
                capabilities=MediaCapabilities(
                    finite=False,
                    live=True,
                    seekable=False,
                    downloadable=False,
                ),
            ),
            allow_duplicate=True,
        )
        QUEUE.jump(len(QUEUE.items()) - 1)
        _play_queue_item(item)
    elif operation == 'add' and len(arguments) > 1:
        station = RADIO.add(arguments[1], ' '.join(arguments[2:]) or None)
        IPrint(f'Added radio station: {station.name} ({station.slug})', visible=visible)
    elif operation == 'info' and len(arguments) == 2:
        station = RADIO.get(arguments[1])
        IPrint(json.dumps({
            'id': station.slug,
            'name': station.name,
            'provider': station.provider,
            'homepage': station.homepage,
            'country': station.country,
            'language': station.language,
            'tags': station.tags,
            'endpoints': RADIO.endpoints(station),
            'last healthy endpoint': station.last_healthy_endpoint,
            'failure count': station.failure_count,
        }, indent=2, ensure_ascii=False), visible=visible)
    elif operation == 'metadata':
        metadata = vas.controller.snapshot().stream_metadata
        IPrint(json.dumps(metadata, indent=2, ensure_ascii=False) if metadata else '(no ICY metadata)', visible=visible)
    elif operation == 'resync':
        vas.controller.restart_live()
        IPrint('Radio resynchronized at the live edge', visible=visible)
    elif operation == 'leveling':
        action = arguments[1].lower() if len(arguments) > 1 else 'status'
        if action in {'on', 'off'}:
            enabled = action == 'on'
            vas.controller.set_live_leveling(enabled)
            LIVE_LEVELING_SETTINGS['enabled'] = enabled
            DATABASE.set_state('radio_live_leveling', LIVE_LEVELING_SETTINGS)
        elif action != 'status':
            raise RadioError('Usage: radio leveling [on|off|status]')
        IPrint(
            f'Radio live leveling: {"on" if vas.controller.live_leveling else "off"}; '
            f'target={vas.controller.live_target_lufs:g} LUFS; '
            f'peak={vas.controller.live_true_peak_dbtp:g} dBTP; LRA={vas.controller.live_lra:g}',
            visible=visible,
        )
    elif operation == 'credentials':
        action = arguments[1].lower() if len(arguments) > 1 else ''
        values = list(arguments[2:])
        yes = False
        if action == 'delete':
            yes, values = _confirmation_bypass(values, preserve_single_bare=True)
        expected = {1, 2} if action == 'set' else {1}
        if len(values) not in expected:
            raise RadioError(
                'Usage: radio credentials set <station> [username] | '
                'radio credentials status <station> | '
                'radio credentials delete <station> [y|yes|--yes]'
            )
        station_name = values[0]
        station = RADIO.get(station_name)
        reference = f'radio:{station.station_id}'
        if action == 'set':
            username = values[1] if len(values) > 1 else 'source'
            CredentialStore().set(reference, getpass(f'Private-stream password for {station.name}: '))
            RADIO.set_credential(station.station_id, reference, username)
            IPrint(f'Private-stream credential stored for {station.name}', visible=visible)
        elif action == 'delete':
            if not _confirm_action(f'Delete the stored radio credential for "{station.name}"?', assume_yes=yes):
                IPrint('Radio credential deletion cancelled', visible=visible)
                return None
            deleted = CredentialStore().delete(reference)
            IPrint('Credential deleted' if deleted else 'No keychain credential was stored', visible=visible)
        elif action == 'status':
            status = CredentialStore().status(reference)
            IPrint(f'Private-stream credential: {"available" if status["available"] else "missing"}', visible=visible)
        else:
            raise RadioError('Usage: radio credentials set|delete|status <station> [username]')
    elif operation == 'favorite':
        station = RADIO.favorite(arguments[1], not (len(arguments) > 2 and arguments[2].lower() == 'off'))
        IPrint(f'Favorite updated: {station.name}', visible=visible)
    elif operation in {'health', 'refresh'}:
        stations = [RADIO.get(arguments[1])] if len(arguments) > 1 else RADIO.list()
        for station in stations:
            IPrint(RADIO.health(station.station_id, ffmpeg_bin=MEDIA_TOOLS.get('ffmpeg bin'), force=operation == 'refresh'), visible=visible)
    else:
        raise RadioError(f'Unknown radio operation: {operation}')


def recommendation_command(arguments):
    operation = arguments[0].lower() if arguments else 'list'
    if operation in MIXES:
        if len(arguments) != 1:
            raise ValueError('Use recommend daily, weekly or trending.')
        rows = SCHEDULE.picks(operation, _sound_files)
        IPrint(tbl(rows, headers=('#', 'Song'), tablefmt='plain') if rows else
               f'No saved picks yet. Use schedule run {operation}. Trending needs recent plays.', visible=visible)
        return rows
    snapshot_media = _preference_media(vas.controller.snapshot().media)
    recent = [Candidate(snapshot_media)] if snapshot_media else []
    if operation in {'list', 'show', 'related'}:
        count = int(arguments[1]) if len(arguments) > 1 else 10
        excluded = {snapshot_media.stable_id} if operation == 'related' and snapshot_media else set()
        if operation == 'related' and not snapshot_media:
            raise QueueError('No active media is available for related recommendations')
        results = RECOMMENDER.recommend(limit=count, recent=recent, exclude_ids=excluded)
        IPrint(tbl([(index + 1, result.media.title or result.media.original_uri, '; '.join(result.reasons)) for index, result in enumerate(results)], headers=('#', 'Track', 'Why'), tablefmt='plain'), visible=visible)
    elif operation == 'autofill':
        count = int(arguments[1]) if len(arguments) > 1 else 10
        for result in RECOMMENDER.recommend(
            limit=count,
            recent=recent,
            exclude_ids={item.media.stable_id for item in QUEUE.items()},
        ):
            QUEUE.add(result.media)
    elif operation == 'train':
        model = RECOMMENDER.retrain_if_due(force=True)
        IPrint(f'Active model: {model}', visible=visible)
    else:
        raise QueueError(f'Unknown recommendation operation: {operation}')


def similarity_command(arguments):
    from mariana.media_similarity import find_similar, scan_library
    from mariana.terminal_io import current_session

    usage = (
        'similar [current|<library index>] [--mode hybrid|audio|tags|fingerprint] [--limit 1–50]\n'
        'similar scan [current|<library index>] [--limit 1–50] [--retry]'
    )
    if arguments in (['help'], ['--help']):
        IPrint(usage, visible=visible)
        return

    def local_id(target):
        if target.casefold() == 'current':
            media = _preference_media(vas.controller.snapshot().media)
        elif target.isascii() and target.isdecimal():
            media = _library_media(int(target))
        else:
            raise ValueError(usage)
        if media is None or media.source != MediaSource.LOCAL:
            raise ValueError('Start an indexed local item or enter its library number.')
        return media.stable_id

    limit_value, args = _command_option(arguments, '--limit')
    if args and args[0].casefold() == 'scan':
        retry, args = _command_flag(args[1:], '--retry')
        if len(args) > 1:
            raise ValueError(usage)
        host = current_session()
        result = scan_library(
            DATABASE,
            find_executable('ffmpeg', MEDIA_TOOLS.get('ffmpeg bin')),
            int(limit_value) if limit_value is not None else 12,
            library_id=local_id(args[0]) if args else None,
            retry=retry,
            cancelled=host.cancelled.is_set if host else lambda: False,
        )
        continuation = ' Use similar scan again to continue.' if result.stopped else ''
        IPrint(
            f'Acoustic profiles: {result.analyzed} ready, {result.unavailable} unavailable.'
            f'{continuation}',
            visible=visible,
        )
        return

    mode, args = _command_option(args, '--mode')
    if len(args) > 1:
        raise ValueError(usage)
    reference, results = find_similar(
        DATABASE, local_id(args[0] if args else 'current'), mode.casefold() if mode else 'hybrid',
        int(limit_value) if limit_value is not None else 10,
    )
    if not results:
        IPrint(f'No similar local items found for {reference.title}.', visible=visible)
        return
    IPrint(
        tbl(
            [(_library_song_index(item.track.path), item.track.title, item.track.metadata.get('artist') or '',
              f'{item.score:.2f}', ', '.join(item.reasons)) for item in results],
            headers=('Library #', 'Track', 'Artist', 'Score', 'Why'), tablefmt='plain',
        ),
        visible=visible,
    )


def _station_seed(value):
    if value in {None, '', 'current'}:
        media = _preference_media(vas.controller.snapshot().media)
        if not media:
            raise StationError('No current media is available to seed a station')
        return media
    media = _preference_media(_media_from_argument(value))
    if media.source == MediaSource.YOUTUBE:
        profile = SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile')
        details = media_info(media.original_uri, detailed=True, browser_profile=profile)
        categories = [str(item) for item in details.get('categories', [])]
        media.title = details.get('title')
        media.artist = details.get('artist')
        media.album = details.get('album')
        media.duration = details.get('duration')
        media.capabilities = MediaCapabilities(
            finite=not details.get('is_live'),
            live=bool(details.get('is_live')),
            seekable=not details.get('is_live'),
            metadata_available=True,
        )
        media.resolver_data.update({
            'youtube': True,
            'categories': categories,
            'track': details.get('track'),
            'artist': details.get('artist'),
            'is_music': bool(details.get('track') and details.get('artist'))
            or any(item.casefold() == 'music' for item in categories),
        })
    return media


def _station_rows(count=10):
    return [
        (
            index + 1,
            item['media'].title or item['media'].original_uri,
            item['media'].artist or '',
            '; '.join(item['reasons']),
        )
        for index, item in enumerate(STATION.items(count))
    ]


def _wait_for_station_initial(timeout=5.0):
    from mariana.terminal_io import current_session

    host = current_session()
    last_message = None
    frames = ('|', '/', '-', '\\')
    deadline = time.monotonic() + timeout
    index = 0
    while time.monotonic() < deadline:
        session = STATION.session()
        if not session or session.state.value != 'loading':
            break
        message = session.progress_message or "loading"
        if host is not None:
            if visible and message != last_message:
                IPrint(f'Station: {message}', visible=True)
                last_message = message
            if host.cancelled.wait(0.1):
                raise KeyboardInterrupt
        else:
            if visible:
                print(f'\r{frames[index % len(frames)]} Station: {message}', end='', flush=True)
            index += 1
            time.sleep(0.1)
    if visible and host is None:
        print('\r' + (' ' * 80) + '\r', end='', flush=True)
    return STATION.wait_initial(0)


def station_command(arguments):
    operation = arguments[0].casefold() if arguments else 'status'
    if operation == 'start':
        scope = 'hybrid'
        limit = 50
        target_parts = []
        index = 1
        while index < len(arguments):
            token = arguments[index]
            if token == '--scope' and index + 1 < len(arguments):
                scope = arguments[index + 1].casefold()
                index += 2
            elif token == '--limit' and index + 1 < len(arguments):
                limit = int(arguments[index + 1])
                index += 2
            elif token == '--unlimited':
                limit = None
                index += 1
            elif token.startswith('--'):
                raise StationError(f'Unknown station option: {token}')
            else:
                target_parts.append(token)
                index += 1
        seed = _station_seed(' '.join(target_parts) if target_parts else 'current')
        current = vas.controller.snapshot().media
        STATION.start(seed, scope=scope, limit=limit)
        if not current or current.stable_id != seed.stable_id:
            _play_queue_item(QUEUE.current())
        try:
            session = _wait_for_station_initial()
        except KeyboardInterrupt:
            STATION.stop()
            IPrint('\nStation start cancelled; previous queue restored.', visible=visible)
            return None
        IPrint(
            f'Station: {session.state.value}; {session.ready_ahead}/10 ready; '
            f'{session.generated_count}/{session.limit if session.limit is not None else "unlimited"} generated',
            visible=visible,
        )
        rows = _station_rows()
        IPrint(
            tbl(rows, headers=('#', 'Track', 'Artist', 'Why'), tablefmt='plain')
            if rows else '(no recommendations yet)',
            visible=visible,
        )
        return session
    if operation == 'status':
        session = STATION.session()
        if not session:
            IPrint('Station: stopped', visible=visible)
            return None
        IPrint(
            f'Station: {session.state.value}; scope={session.scope}; ready={session.ready_ahead}/10; '
            f'generated={session.generated_count}; limit={session.limit if session.limit is not None else "unlimited"}; '
            f'{session.progress_message or ""}',
            visible=visible,
        )
        return session
    if operation == 'list':
        count = int(arguments[1]) if len(arguments) > 1 else 10
        rows = _station_rows(count)
        IPrint(
            tbl(rows, headers=('#', 'Track', 'Artist', 'Why'), tablefmt='plain') if rows else '(none)',
            visible=visible,
        )
        return rows
    if operation == 'more':
        count = int(arguments[1]) if len(arguments) > 1 else 10
        STATION.more(count)
        try:
            session = _wait_for_station_initial()
        except KeyboardInterrupt:
            STATION.cancel_generation()
            IPrint('\nStation refill cancelled; validated tracks retained.', visible=visible)
            return STATION.session()
        IPrint(f'Station: {session.state.value}; {session.ready_ahead}/10 ready', visible=visible)
        return session
    if operation == 'pause':
        STATION.pause()
    elif operation == 'resume':
        STATION.resume()
        if vas.controller.snapshot().state not in {
            PlaybackState.PLAYING,
            PlaybackState.BUFFERING,
            PlaybackState.CROSSFADING,
        } and QUEUE.current():
            _play_queue_item(QUEUE.current())
    elif operation == 'stop':
        STATION.stop()
    else:
        raise StationError(
            'Usage: station start [current|index|path|youtube-url] [--scope hybrid|local|online] '
            '[--limit N|--unlimited] | status | list [count] | more [count] | pause | resume | stop'
        )
    IPrint({'pause': 'Station paused', 'resume': 'Station resumed', 'stop': 'Station stopped'}[operation], visible=visible)
    return STATION.session()


def preference_command(arguments, state):
    media = _preference_media(vas.controller.snapshot().media)
    if not media:
        raise ValueError('No active media')
    state = PreferenceState(state)
    if state == PreferenceState.BLOCKED:
        operation = arguments[0] if arguments else None
        if operation is None:
            blocked = PREFERENCES.is_blocked(media)
        elif operation == '!':
            blocked = PREFERENCES.toggle_blocked(media)
        elif operation in {'+', '-'}:
            blocked = operation == '+'
            PREFERENCES.set_blocked(media, blocked)
        else:
            raise ValueError('Usage: bl [!|+|-]')
        if blocked and operation in {'!', '+'}:
            _remove_blocked_dj_source(media)
        current = PreferenceState.BLOCKED if blocked else PreferenceState.NEUTRAL
        IPrint(f'Preference: {current.value}', visible=visible)
        return current
    operation = arguments[0] if arguments else None
    if state == PreferenceState.FAVORITE and media.source != MediaSource.LOCAL and operation in {None, '!', '+', '-'}:
        status = _favorite_status_projection(media)
        if not status.available or not status.toggle_enabled:
            if operation is None:
                current = PREFERENCES.get(media)
            elif operation == '-' or (operation == '!' and _is_media_favorite(media)):
                # Older builds could save transient online identities. Permit
                # removal without persisting their current transport again.
                PREFERENCES.set(media.stable_id, PreferenceState.NEUTRAL)
                current = PreferenceState.NEUTRAL
            else:
                raise ValueError(status.unavailable_reason or 'Favourite is unavailable')
            IPrint(f'Preference: {current.value}', visible=visible)
            return current
    if operation is None:
        current = PREFERENCES.get(media)
    elif operation == '!':
        current = PREFERENCES.toggle(media, state)
    elif operation in {'+', '-'}:
        current = state if operation == '+' else PreferenceState.NEUTRAL
        PREFERENCES.set(media, current)
    else:
        raise ValueError('Usage: fav|bl [!|+|-]')
    if state == PreferenceState.FAVORITE and current == PreferenceState.FAVORITE and operation in {'!', '+'}:
        for position, title, source in find_duplicate_favorites(PREFERENCES, media):
            IPrint(
                f'Note: also favorited as #{position}: {title} ({source}). '
                'Replayed media reuses the same favorite entry.',
                visible=visible,
            )
    IPrint(f'Preference: {current.value}', visible=visible)
    return current


def block_command(arguments, *, unblock=False):
    """Bind a block mutation to current media or an immutable library item."""
    usage = 'unblock <library-index|current>' if unblock else 'block <current|library-index>'
    if len(arguments) != 1:
        raise ValueError(f'Usage: {usage}')
    target = arguments[0].casefold()
    library_index = None
    if target == 'current':
        media = _preference_media(vas.controller.snapshot().media)
        if media is None:
            raise ValueError('No current media to block' if not unblock else 'No current media to unblock')
    elif target.isdigit() and int(target) > 0:
        library_index = int(target)
        media = _library_media(library_index)
    else:
        raise ValueError(f'Usage: {usage}')
    blocked = not unblock
    changed = PREFERENCES.set_blocked(media, blocked)
    if blocked:
        _remove_blocked_dj_source(media)
    label = sanitize_presence_text(media.title)
    if not label and media.source == MediaSource.LOCAL:
        label = sanitize_presence_text(media.resolver_data.get('library_display_title'))
    label = label or {
        MediaSource.LOCAL: 'Local media',
        MediaSource.YOUTUBE: 'YouTube media',
        MediaSource.URL: 'Online media',
        MediaSource.PODCAST: 'Podcast',
        MediaSource.RADIO: 'Internet radio',
        MediaSource.RECOMMENDATION: 'Recommended media',
        MediaSource.CATALOG: 'Mariana catalog',
    }[media.source]
    prefix = f'Library #{library_index}: ' if library_index is not None else ''
    state = 'Playback blocked' if blocked else 'Playback unblocked'
    IPrint(f'{state}: {prefix}{label}' if changed else f'{state} already set: {prefix}{label}', visible=visible)
    return blocked


def blocked_command(arguments):
    if arguments not in ([], ['list']) and not (len(arguments) == 1 and arguments[0].isdigit()):
        raise ValueError('Usage: blocked [list|count]')
    values = [] if arguments == ['list'] else arguments
    return list_preferences(PreferenceState.BLOCKED, values, default_limit=None)


def _region_target(value, *, require_finite=True):
    """Bind one region command target to current identity or library index."""
    snapshot = vas.controller.snapshot()
    library_index = None
    if value.casefold() in {'current', 'now'}:
        media = _preference_media(snapshot.media)
        if media is None:
            raise PlayRegionError('No current media is available')
        duration = snapshot.duration or media.duration
    elif value.isdigit() and int(value) > 0:
        library_index = int(value)
        media = _library_media(library_index)
        info = LIBRARY.info(media.stable_id) or {}
        duration = media.duration or (info.get('metadata') or {}).get('duration')
    else:
        raise PlayRegionError('Region target must be current or a library index')
    if require_finite and (
        media.capabilities.live or not media.capabilities.finite or media.source == MediaSource.RADIO
    ):
        raise PlayRegionError('Live or non-finite media cannot have preferred playback bounds')
    try:
        duration_value = float(duration) if duration is not None else None
    except (TypeError, ValueError, OverflowError):
        duration_value = None
    if require_finite and (
        duration_value is None or not math.isfinite(duration_value) or duration_value <= 0
    ):
        raise PlayRegionError('A finite known media duration is required for playback bounds')
    if media.duration is None and duration_value is not None:
        media.duration = duration_value
    return media, duration_value, library_index


def _region_label(media, library_index=None):
    label = sanitize_presence_text(media.title)
    if not label and media.source == MediaSource.LOCAL:
        label = sanitize_presence_text(media.resolver_data.get('library_display_title'))
    label = label or {
        MediaSource.LOCAL: 'Local media',
        MediaSource.YOUTUBE: 'YouTube media',
        MediaSource.URL: 'Online media',
        MediaSource.PODCAST: 'Podcast',
        MediaSource.RADIO: 'Internet radio',
        MediaSource.RECOMMENDATION: 'Recommended media',
        MediaSource.CATALOG: 'Mariana catalog',
    }[media.source]
    return f'Library #{library_index}: {label}' if library_index is not None else label


def _region_description(region):
    if region is None or not region.active:
        return 'full media (no preferred bounds)'
    return f'{format_region_time(region.start_seconds)} -> {format_region_time(region.end_seconds)}'


def region_command(arguments):
    """Inspect or mutate non-destructive preferred playback bounds."""
    forms = (
        'region <current|library-index> start <time>',
        'region <current|library-index> end <time>',
        'region <current|library-index> <start> <end>',
        'region show <current|library-index>',
        'region clear|clear-start|clear-end <current|library-index>',
    )
    usage = ' | '.join(forms)
    if len(arguments) == 1 and arguments[0].casefold() in {'help', '--help', '-h'}:
        IPrint('\n'.join(forms), visible=visible)
        IPrint(
            'start changes only the starting bound; end changes only the ending bound. '
            'The other saved bound is preserved. An unset start means the beginning; '
            'an unset end means the natural end of the media.\n'
            'Examples: region current start 0:30 | region current end 3:45 | region 12 start 5.180\n'
            'Times are absolute (seconds, clock notation, or d/h/m/s/ms units). '
            'The start must be before the end and duration; the end cannot exceed duration.\n'
            'Changes are saved for the next playback start; they do not seek, pause, or trim media. '
            'Use regions to list saved bounds.',
            visible=visible,
        )
        return forms
    if not arguments:
        raise PlayRegionError(f'Usage: {usage}')
    operation = arguments[0].casefold()
    if operation in {'show', 'clear', 'clear-start', 'clear-end'}:
        if len(arguments) != 2:
            raise PlayRegionError(f'Usage: region {operation} <current|library-index>')
        media, _duration, library_index = _region_target(arguments[1], require_finite=False)
        if operation == 'clear':
            PLAY_REGIONS.clear(media)
        elif operation in {'clear-start', 'clear-end'}:
            PLAY_REGIONS.clear_bound(media, operation.removeprefix('clear-'))
        region = PLAY_REGIONS.get(media)
        IPrint(f'Play region for {_region_label(media, library_index)}: {_region_description(region)}', visible=visible)
        return region

    media, duration, library_index = _region_target(arguments[0])
    current = PLAY_REGIONS.get(media)
    values = arguments[1:]
    if len(values) >= 2 and values[0].casefold() in {'start', 'end'}:
        bound = values[0].casefold()
        timestamp = parse_region_time(' '.join(values[1:]))
        start = timestamp if bound == 'start' else current.start_seconds if current else None
        end = timestamp if bound == 'end' else current.end_seconds if current else None
    elif len(values) == 2:
        start = parse_region_time(values[0])
        end = parse_region_time(values[1])
    else:
        raise PlayRegionError(f'Usage: {usage}')
    region = PLAY_REGIONS.set(
        media,
        start_seconds=start,
        end_seconds=end,
        duration=duration,
    )
    IPrint(
        f'Preferred play region saved for {_region_label(media, library_index)}: '
        f'{_region_description(region)}. It applies on the next playback start.',
        visible=visible,
    )
    return region


def regions_command(arguments):
    if arguments:
        raise PlayRegionError('Usage: regions')
    rows = []
    for index, entry in enumerate(PLAY_REGIONS.list(), 1):
        media = PREFERENCES.media(entry.stable_id)
        if media is None:
            info = LIBRARY.info(entry.stable_id)
            if info:
                metadata = info.get('metadata') or {}
                media = MediaRef(
                    MediaSource.LOCAL,
                    '',
                    stable_id=entry.stable_id,
                    title=metadata.get('title'),
                    provenance='library',
                )
        label = _region_label(media) if media is not None else 'Saved media'
        rows.append((index, label, _region_description(entry)))
    IPrint(tbl(rows, headers=('#', 'Media', 'Preferred play region'), tablefmt='plain') if rows else '(no preferred play regions)', visible=visible)
    return rows


def _favorite_selection(index, *, rated=False):
    """Bind an index in the requested collection to one durable identity."""
    entries = PREFERENCES.list_rated() if rated else PREFERENCES.list(PreferenceState.FAVORITE)
    collection_label = 'Rated media' if rated else 'Favourite'
    if not entries:
        raise ValueError(f'No {collection_label.lower()} entries are saved')
    if index not in range(1, len(entries) + 1):
        raise ValueError(f'{collection_label} number must be between 1 and {len(entries)}')
    entry = entries[index - 1]
    stored = PREFERENCES.media(entry.stable_id)
    source = entry.source or (stored.source if stored else None)
    if source == MediaSource.LOCAL:
        info = LIBRARY.info(entry.stable_id)
        if not info or info.get('state') != 'available':
            raise ValueError(f'{collection_label} #{index} is missing or unavailable in the indexed library')
        canonical_path = info.get('canonical_path')
        if not isinstance(canonical_path, str) or not Path(canonical_path).is_file():
            raise ValueError(f'{collection_label} #{index} is missing or unavailable in the indexed library')
        metadata = info.get('metadata') or {}
        media = MediaRef(
            MediaSource.LOCAL,
            canonical_path,
            stable_id=entry.stable_id,
            title=metadata.get('title') or (stored.title if stored else None),
            artist=metadata.get('artist') or (stored.artist if stored else None),
            album=metadata.get('album') or (stored.album if stored else None),
            duration=metadata.get('duration') or (stored.duration if stored else None),
            resolver_data=dict(stored.resolver_data) if stored else {},
            provenance='library',
            capabilities=stored.capabilities if stored else MediaCapabilities(downloadable=False),
            chapters=list(stored.chapters) if stored else [],
        )
        media = _indexed_local_playback_media(media)
        library_index = _library_song_index(canonical_path)
        return entry, media, library_index if isinstance(library_index, int) else None
    if stored is None:
        raise ValueError(f'{collection_label} #{index} is unavailable')
    return entry, stored, None


def _favorite_display_label(entry: PreferenceEntry, media: MediaRef | None = None) -> str:
    """Return path- and URL-free text for favourite list and detail surfaces."""
    candidates = [media.title] if media else []
    if media and media.source == MediaSource.LOCAL and media.provenance == 'library':
        candidates.append(media.resolver_data.get('library_display_title'))
    candidates.append(entry.label)
    for candidate in candidates:
        if title := sanitize_presence_text(candidate):
            return title
    return {
        MediaSource.LOCAL: 'Local media',
        MediaSource.YOUTUBE: 'YouTube media',
        MediaSource.URL: 'Online media',
        MediaSource.PODCAST: 'Podcast',
        MediaSource.RADIO: 'Internet radio',
        MediaSource.RECOMMENDATION: 'Recommended media',
        MediaSource.CATALOG: 'Mariana catalog',
    }.get((media.source if media else entry.source), 'Media')


def _show_favorite_selection(index, entry, media, library_index, *, rated=False):
    source = media.source.value.replace('_', ' ').title()
    label = _blocked_label(_favorite_display_label(entry, media), media)
    collection_label = 'Rated' if rated else 'Favourite'
    IPrint(f'{collection_label} #{index}: {label}', visible=visible)
    IPrint(f'Favourite: {"yes" if _is_media_favorite(media) else "no"}', visible=visible)
    IPrint(f'Rating: {entry.rating}/5', visible=visible)
    IPrint(f'Source: {source}', visible=visible)
    if media.source == MediaSource.LOCAL:
        IPrint(
            f'Library: #{library_index}' if library_index is not None else 'Library: indexed item',
            visible=visible,
        )
        size, media_type = _media_listing_fields(media)
        IPrint(f'File: {size} · {media_type}', visible=visible)


def _play_favorite_selection(index, entry, media, library_index):
    """Play exactly the immutable media bound by ``_favorite_selection``."""
    _ensure_media_playable(media)
    try:
        if media.source == MediaSource.LOCAL:
            play_local_default_player(
                media.original_uri,
                _songindex=str(library_index) if library_index is not None else None,
                media=media,
            )
        else:
            _before_media_selection()
            vas.supervisor.play(media, origin='cli')
            _set_current_media_state(media)
            _show_local_copy_hint(media)
    except (MediaFailure, OSError) as error:
        raise ValueError(f'Selected media #{index} could not be played') from error
    IPrint(f'Playing selected media #{index}: {_favorite_display_label(entry, media)}', visible=visible)
    return media


def favorite_command(arguments, *, play=False):
    """Inspect and change binary favourites without changing star assessments."""
    if play:
        if len(arguments) != 1 or not arguments[0].isdigit() or int(arguments[0]) <= 0:
            raise ValueError('Usage: .fav <favorite-index>')
        index = int(arguments[0])
        media = _play_favorite_selection(index, *_favorite_selection(index))
        _remember_navigation_context(_favorite_navigation_context(media))
        return media
    if arguments and arguments[0].casefold() in {'next', 'prev', 'previous'}:
        direction = '.prev' if arguments[0].casefold() in {'prev', 'previous'} else '.next'
        return navigation_command(direction, [*arguments[1:], '--in', 'favorites'])
    if not arguments or arguments == ['current']:
        media = _preference_media(vas.controller.snapshot().media)
        if media is None:
            raise ValueError('No current media to favorite/check')
        current = PREFERENCES.get(media)
        IPrint(
            f'Current media favourite: {"yes" if _is_media_favorite(media) else "no"}',
            visible=visible,
        )
        return current
    if arguments[:1] == ['list']:
        return list_preferences(PreferenceState.FAVORITE, arguments[1:], default_limit=None)
    if len(arguments) == 1 and arguments[0] in {'!', '+', '-'}:
        return preference_command(arguments, PreferenceState.FAVORITE)
    if len(arguments) == 1 and arguments[0].isdigit() and int(arguments[0]) > 0:
        index = int(arguments[0])
        selection = _favorite_selection(index)
        _show_favorite_selection(index, *selection)
        return selection
    raise ValueError(
        'Usage: fav [list|favorite-index|current|!|+|-|next [N]|prev [N]] | '
        '.fav <favorite-index>'
    )


def _rating_value(value):
    normalized = value.casefold()
    if normalized in {'clear', 'none', 'unrated'}:
        return 0
    if not value.isdigit():
        raise ValueError('Rating must be a whole number from 1 to 5, or clear')
    rating = int(value)
    if not 1 <= rating <= 5:
        raise ValueError('Rating must be a whole number from 1 to 5, or clear')
    return rating


def rating_command(arguments, *, play=False):
    """Inspect or set the durable zero-to-five rating for current/library media."""
    usage = (
        'rating [current] | rating <1-5|clear> | '
        'rating <current|library-index> <1-5|clear> | rating show <rated-index> | '
        '.rating <rated-index>'
    )
    if play:
        if len(arguments) != 1 or not arguments[0].isdigit() or int(arguments[0]) <= 0:
            raise ValueError('Usage: .rating <rated-index>')
        index = int(arguments[0])
        return _play_favorite_selection(index, *_favorite_selection(index, rated=True))
    if len(arguments) == 2 and arguments[0].casefold() == 'show':
        if not arguments[1].isdigit() or int(arguments[1]) <= 0:
            raise ValueError(f'Usage: {usage}')
        index = int(arguments[1])
        selection = _favorite_selection(index, rated=True)
        _show_favorite_selection(index, *selection, rated=True)
        return selection
    snapshot_media = _preference_media(vas.controller.snapshot().media)
    if not arguments or arguments == ['current']:
        if snapshot_media is None:
            raise ValueError('No current media to rate')
        rating = _media_rating(snapshot_media)
        IPrint(f'Rating: {rating}/5' if rating else 'Rating: unrated', visible=visible)
        return rating

    if len(arguments) == 1:
        media = snapshot_media
        value = arguments[0]
    elif len(arguments) == 2:
        target, value = arguments
        if target.casefold() == 'current':
            media = snapshot_media
        elif target.isdigit() and int(target) > 0:
            media = _library_media(int(target))
        else:
            raise ValueError(f'Usage: {usage}')
    else:
        raise ValueError(f'Usage: {usage}')
    if media is None:
        raise ValueError('No current media to rate')
    status = _favorite_status_projection(media)
    if not status.available or not status.toggle_enabled:
        raise ValueError(status.unavailable_reason or 'Rating is unavailable')
    rating = _rating_value(value)
    changed = PREFERENCES.set_rating(media, rating)
    label = 'unrated' if rating == 0 else f'{rating}/5'
    IPrint(f'Rating: {label}' if changed else f'Rating already set: {label}', visible=visible)
    return rating


def ratings_command(arguments):
    """List all positively rated media, highest rating first within recency order."""
    return list_preferences(PreferenceState.FAVORITE, arguments, default_limit=None, rated=True)


def _list_filter(arguments):
    if '--filter' not in arguments:
        return arguments, None
    index = arguments.index('--filter')
    if index + 1 != len(arguments) - 1 or not arguments[-1].strip():
        raise ValueError('--filter accepts one search string')
    return arguments[:index], arguments[-1]


def list_preferences(state, arguments, *, default_limit=MAX_RESULT_COUNT, rated=False):
    arguments, search = _list_filter(arguments)
    stars = None
    if rated and '--stars' in arguments:
        import re

        position = arguments.index('--stars')
        value = arguments[position + 1] if position + 1 < len(arguments) else ''
        match = re.fullmatch(r'([1-5])(?:-([1-5]))?', value)
        if not match or arguments.count('--stars') != 1:
            raise ValueError('Use --stars 5 for an exact rating or --stars 4-5 for an inclusive range.')
        low, high = int(match[1]), int(match[2] or match[1])
        if low > high:
            raise ValueError('Give the lower star rating first, for example --stars 4-5.')
        stars = range(low, high + 1)
        arguments = arguments[:position] + arguments[position + 2:]
    if len(arguments) > 1 or (arguments and not arguments[0].isdigit()):
        raise ValueError('Preference list accepts an optional numeric limit')
    limit = int(arguments[0]) if arguments else default_limit
    entries = PREFERENCES.list_rated(None if stars is not None else limit) if rated else PREFERENCES.list(state, limit)
    show_hearts = rated or PreferenceState(state) != PreferenceState.FAVORITE

    def reference(entry):
        if entry.source == MediaSource.LOCAL:
            if entry.availability != 'available' or not entry.uri:
                return 'Unavailable library item'
            target = str(Path(entry.uri).expanduser().resolve()).casefold()
            library_index = next(
                (
                    index
                    for index, path in enumerate(_sound_files, start=1)
                    if str(Path(path).expanduser().resolve()).casefold() == target
                ),
                None,
            )
            origin = f'Library #{library_index}' if library_index is not None else 'Indexed library item'
        elif entry.source == MediaSource.YOUTUBE:
            origin = 'YouTube'
        elif entry.source == MediaSource.URL:
            origin = 'Online media'
        elif entry.source is not None:
            origin = entry.source.value.replace('_', ' ').title()
        else:
            origin = 'Media'
        return origin

    rows = []
    matched_entries = []
    for index, entry in enumerate(entries):
        if stars is not None:
            if limit is not None and len(matched_entries) >= limit:
                break
            if entry.rating not in stars:
                continue
        media = PREFERENCES.media(entry.stable_id)
        listing_media = media
        if listing_media is None and entry.source == MediaSource.LOCAL and entry.uri:
            listing_media = MediaRef(
                MediaSource.LOCAL,
                entry.uri,
                stable_id=entry.stable_id,
                provenance='library',
            )
        label = _favorite_display_label(entry, listing_media)
        if not matches_filter(label, filt=search):
            continue
        size, media_type = _media_listing_fields(listing_media)
        row = (
            index + 1,
            _active_media_marker(listing_media),
            _blocked_label(label, listing_media),
            *((_favorite_marker(listing_media),) if show_hearts else ()),
            '★' * entry.rating,
            reference(entry),
            size,
            media_type,
        )
        rows.append(row)
        if stars is not None:
            matched_entries.append(entry)
    headers = ('#', 'Now', 'Title', *(('Fav',) if show_hearts else ()), 'Rating', 'Source', 'Size', 'Media format')
    IPrint(
        tbl(
            rows,
            headers=headers,
            tablefmt='plain',
        ) if rows else '(none)',
        visible=visible,
    )
    return matched_entries if stars is not None else entries


def set_download_library_inclusion(enabled):
    global paths
    DATABASE.set_state('library_include_downloads', bool(enabled))
    result = LIBRARY.scan('changed')
    paths = [root['path'] for root in LIBRARY.roots() if root['available']]
    reload_sounds(quick_load=True)
    IPrint(
        f'Download directory {"included in" if enabled else "excluded from"} the library; '
        f'{result.changed} files changed',
        visible=visible,
    )
    return result


def _scoped_search_entries(request):
    """Return stable, one-based search entries for one explicit collection."""
    if request.scope in {SearchScope.FAVORITES, SearchScope.BLOCKED}:
        state = (
            PreferenceState.FAVORITE
            if request.scope == SearchScope.FAVORITES
            else PreferenceState.BLOCKED
        )
        entries = []
        for position, preference in enumerate(PREFERENCES.list(state), 1):
            media = _preference_search_media(preference)
            label = _favorite_display_label(preference, media)
            entries.append({
                'position': position,
                'media': media,
                'stable_id': preference.stable_id,
                'label': label,
                'search': ' '.join(filter(None, (
                    label,
                    getattr(media, 'artist', None),
                    getattr(media, 'album', None),
                    getattr(media, 'provenance', None),
                ))),
            })
        return entries
    if request.scope == SearchScope.QUEUE:
        return [
            {
                'position': position,
                'media': item.media,
                'stable_id': item.media.stable_id,
                'label': _scoped_search_media_label(item.media),
                'search': ' '.join(filter(None, (
                    _scoped_search_media_label(item.media),
                    item.media.artist,
                    item.media.album,
                    item.media.provenance,
                ))),
                'queue_id': item.queue_id,
            }
            for position, item in enumerate(QUEUE.items(), 1)
        ]
    if request.scope == SearchScope.PLAYLIST:
        try:
            playlist = QUEUE.playlists.get(request.scope_name or '')
        except PlaylistError as error:
            raise ValueError(str(error)) from error
        return [
            {
                'position': position,
                'media': media,
                'stable_id': media.stable_id,
                'label': _scoped_search_media_label(media),
                'search': ' '.join(filter(None, (
                    _scoped_search_media_label(media),
                    media.artist,
                    media.album,
                    media.provenance,
                ))),
                'playlist': playlist.name,
            }
            for position, media in enumerate(QUEUE.playlists.flattened_media(playlist.tree), 1)
        ]
    raise ValueError(f'Unsupported search scope: {request.scope.value}')


def _search_scope_description(request):
    if request.scope == SearchScope.FAVORITES:
        return 'favorites'
    if request.scope == SearchScope.BLOCKED:
        return 'blocked media'
    if request.scope == SearchScope.QUEUE:
        return 'queue'
    if request.scope == SearchScope.PLAYLIST:
        return f'playlist "{request.scope_name}"'
    return 'library'


def _play_scoped_search_entry(entry, request):
    """Play the bound scoped result without converting it into a library index."""
    media = entry['media']
    if media is None:
        raise ValueError(f'Search result #{entry["position"]} is unavailable')
    _ensure_media_playable(media)
    if request.scope == SearchScope.QUEUE:
        items = QUEUE.items()
        position = next(
            (index for index, item in enumerate(items) if item.queue_id == entry['queue_id']),
            None,
        )
        if position is None:
            raise ValueError('The selected queue result is no longer available')
        return _play_queue_item(QUEUE.jump(position))
    if request.scope == SearchScope.FAVORITES:
        return _play_favorite_selection(entry['position'], *_favorite_selection(entry['position']))
    if media.source == MediaSource.LOCAL:
        library_index = _library_song_index(media.original_uri)
        if isinstance(library_index, int):
            return local_play_commands([None, str(library_index)])
        if not Path(media.original_uri).is_file():
            raise ValueError(f'Search result #{entry["position"]} is missing or unavailable')
        return play_local_default_player(media.original_uri, _songindex=None, media=media)
    _before_media_selection()
    vas.supervisor.play(media, origin='cli')
    _set_current_media_state(media)
    _show_local_copy_hint(media)
    return media


def _scoped_search_matches(request, entries):
    from mariana.search_rank import SearchDocument

    documents = {
        entry['position']: SearchDocument(
            entry['position'], entry['search'], getattr(entry['media'], 'title', None) or entry['label'],
            getattr(entry['media'], 'artist', None) or '', getattr(entry['media'], 'album', None) or '',
        ) for entry in entries
    }
    return search_rows(((e['position'], e['search']) for e in entries), request, documents=documents)


@lru_cache(maxsize=1)
def _find_library_signals(database, revision, interval):
    row = database.fetchone("SELECT COUNT(*), MAX(updated_at) FROM library_files WHERE state='available'")
    return tuple(row) if row else ()


@lru_cache(maxsize=1)
def _find_index(database, paths, revision, stamp):
    from mariana.search_rank import LibrarySearch

    return LibrarySearch(paths, database)


def _find_library_matches(request):
    if request.mode not in {SearchMode.ALL, SearchMode.FUZZY} and request.sort == 'index':
        return search_rows(_sound_files_names_enumerated, request)
    stamp = _find_library_signals(DATABASE, _FIND_LIBRARY_REVISION, int(time.monotonic()) // 15)
    index = _find_index(DATABASE, tuple(_sound_files), _FIND_LIBRARY_REVISION, stamp)
    return index.find(request)


@lru_cache(maxsize=32)
def _find_preview_rows(tokens, _interval, _library_revision):
    request = parse_search(list(tokens))
    preview_limit = min(request.limit, 3) if request.limit is not None else 3
    request = replace(request, limit=preview_limit)
    if request.scope == SearchScope.LIBRARY:
        return tuple(_find_library_matches(request))
    entries = _scoped_search_entries(request)
    labels = {entry['position']: entry['label'] for entry in entries}
    return tuple((index, labels[index]) for index, _ in _scoped_search_matches(request, entries))


def _preview_find(tokens):
    if not FOCUS_MODE.allows_command(tokens):
        return ()
    try:
        rows = _find_preview_rows(tuple(tokens), int(time.monotonic()) // 5, _FIND_LIBRARY_REVISION)
    except (ValueError, ImportError):
        # Partial flags and incomplete regexes are ordinary while editing.
        return ()
    return tuple(
        f'#{index} {"".join(char if char.isprintable() else " " for char in label)[:26]}'
        for index, label in rows
    ) or ('No matches',)


def _advanced_scoped_search(request):
    entries = _scoped_search_entries(request)
    by_position = {entry['position']: entry for entry in entries}
    results = _scoped_search_matches(request, entries)
    if not results:
        IPrint(colored.fg('hot_pink_1a') + '-- No results found --' + colored.attr('reset'), visible=visible)
        return []
    source_scope = {
        SearchScope.FAVORITES: NavigationScope.FAVORITES,
        SearchScope.QUEUE: NavigationScope.QUEUE,
        SearchScope.PLAYLIST: NavigationScope.PLAYLIST,
    }.get(request.scope, NavigationScope.RESULTS)
    navigation_entries = tuple(
        NavigationEntry(
            media=by_position[position]['media'],
            stable_id=by_position[position]['stable_id'],
            position=position,
            label=by_position[position]['label'],
            source_scope=source_scope,
            occurrence_id=by_position[position].get('queue_id'),
        )
        for position, _search_text in results
    )
    search_context = NavigationContext(
        NavigationScope.RESULTS,
        navigation_entries,
        -1,
        f'{_search_scope_description(request)} results',
    )
    _remember_navigation_context(search_context, search=True)
    if request.action in {SearchAction.FIRST, SearchAction.INDEXED}:
        result_index = request.result_index or 1
        if len(results) < result_index:
            raise ValueError(
                f'Search found only {len(results)} match{("es" if len(results) != 1 else "")}; '
                f'result {result_index} is unavailable'
            )
        _play_scoped_search_entry(by_position[results[result_index - 1][0]], request)
        selected_context = search_context.at(result_index - 1)
        _remember_navigation_context(selected_context, search=True)
        _remember_navigation_context(selected_context)
    elif request.action == SearchAction.RANDOM:
        playable = [
            result
            for result in results
            if by_position[result[0]]['media'] is not None
            and not _is_media_blocked(by_position[result[0]]['media'])
        ]
        if not playable:
            raise ValueError('No playable search result is available; unblock an item first')
        selected = rand.choice(playable)
        _play_scoped_search_entry(by_position[selected[0]], request)
        selected_context = search_context.at(results.index(selected))
        _remember_navigation_context(selected_context, search=True)
        _remember_navigation_context(selected_context)
    else:
        marked_results = []
        for position, _search_text in results:
            entry = by_position[position]
            media = entry['media']
            size, media_type = _media_listing_fields(media)
            marked_results.append((
                position,
                _active_media_marker(media),
                _blocked_label(entry['label'], media) if media is not None else entry['label'],
                *_preference_markers(media),
                size,
                media_type,
            ))
        IPrint(
            f'Found {len(results)} match{("es" if len(results) != 1 else "")} in '
            f'{_search_scope_description(request)}: {" ".join(request.query)}',
            visible=visible,
        )
        IPrint(
            tbl(
                marked_results,
                tablefmt='mysql',
                headers=('#', 'Now', 'Media', 'Fav', 'Rating', 'Size', 'Media format'),
            ),
            visible=visible,
        )
    return [(position, by_position[position]['label']) for position, _search_text in results]


def advanced_search_command(tokens):
    request = parse_search(tokens)
    if request.scope == SearchScope.CATALOGUE:
        if request.action != SearchAction.LIST or request.mode != SearchMode.ALL:
            raise ValueError('Use find --in catalogue to list sources. Choose playback separately.')
        return _search_entertainment_catalogue(list(request.query), request.limit)
    if request.scope != SearchScope.LIBRARY:
        return _advanced_scoped_search(request)
    _refresh_scanned_library()
    with _LIBRARY_VIEW_LOCK:
        results = _find_library_matches(request)
        files = _sound_files
    if not results:
        IPrint(colored.fg('hot_pink_1a') + '-- No results found --' + colored.attr('reset'), visible=visible)
        return []
    from mariana.search_rank import listing_records
    indexed = listing_records(DATABASE, files, results)
    entries = []
    marked_results = []
    for index, title in results:
        info = indexed.get(index)
        if info:
            tags = info['metadata']
            media = MediaRef(
                MediaSource.LOCAL, info['canonical_path'], stable_id=info['library_id'],
                title=tags.get('title'), artist=tags.get('artist'), album=tags.get('album'),
                duration=tags.get('duration'), provenance='library',
            )
        else:
            media = _library_media(index)
        entries.append(NavigationEntry(
            media=media, stable_id=media.stable_id, position=index, label=title,
            source_scope=NavigationScope.LIBRARY, occurrence_id=index,
        ))
        if request.action != SearchAction.LIST:
            continue
        if info:
            name = f'{title} [Blocked]' if info['blocked'] else title
            markers = ('♥' if info['favorite'] else '', '★' * min(5, max(0, int(info['rating'] or 0))))
            size = format_file_size(info['size'])
            media_type = format_probed_media_type(info['metadata'].get('format'), info['metadata'].get('codec'))
        else:
            name = _blocked_label(title, media)
            markers = _preference_markers(media)
            size, media_type = _media_listing_fields(media)
        marked_results.append((index, _active_media_marker(media), name, *markers, size, media_type))
    navigation_entries = tuple(entries)
    search_context = NavigationContext(NavigationScope.RESULTS, navigation_entries, -1, 'library results')
    _remember_navigation_context(search_context, search=True)
    if request.action in {SearchAction.FIRST, SearchAction.INDEXED}:
        result_index = request.result_index or 1
        if len(results) < result_index:
            raise ValueError(
                f'Search found only {len(results)} match{("es" if len(results) != 1 else "")}; '
                f'result {result_index} is unavailable'
            )
        _play_navigation_entry(navigation_entries[result_index - 1])
        selected_context = search_context.at(result_index - 1)
        _remember_navigation_context(selected_context, search=True)
        _remember_navigation_context(selected_context)
    elif request.action == SearchAction.RANDOM:
        playable = [result for result in results if not _is_media_blocked(_library_media(result[0]))]
        if not playable:
            raise ValueError('No playable search result is available; unblock an item first')
        selected = rand.choice(playable)
        local_play_commands([None, str(selected[0])])
        selected_context = search_context.at(results.index(selected))
        _remember_navigation_context(selected_context, search=True)
        _remember_navigation_context(selected_context)
    else:
        IPrint(
            f'Found {len(results)} match{("es" if len(results) != 1 else "")}: '
            f'{" ".join(request.query)}',
            visible=visible,
        )
        IPrint(
            tbl(
                marked_results,
                tablefmt='mysql',
                headers=('#', 'Now', 'Song', 'Fav', 'Rating', 'Size', 'Media format'),
            ),
            visible=visible,
        )
    return results


def _restore_cli_editor():
    global DEFAULT_EDITOR
    from mariana.terminal_io import current_session

    if not DEFAULT_EDITOR and current_session() is None:
        restore_default.restore('editor path', SETTINGS)
        DEFAULT_EDITOR = SETTINGS.get('editor path')


def _open_text_document(path, title, *, read_only=False):
    from mariana.terminal_io import current_session

    if current_session() is not None:
        from mariana.terminal_text import open_text_file

        try:
            open_text_file(path, title=title, read_only=read_only)
        except (OSError, ValueError, OutputTargetError) as error:
            IPrint(f'Could not open {title}: {error}', visible=visible)
        return
    if DEFAULT_EDITOR:
        sp.Popen([DEFAULT_EDITOR, str(path)], shell=False)
    else:
        open_path(path)


def edit_current_lyrics(*, assume_yes=False):
    media = _preference_media(vas.controller.snapshot().media)
    if not media or media.source != MediaSource.LOCAL:
        raise ValueError('Lyrics can be edited only for a currently loaded local file')
    source = Path(media.original_uri)
    if not source.is_file():
        raise ValueError('The current local media file is unavailable')
    sidecar = source.with_suffix('.lrc')
    if not sidecar.exists():
        try:
            output_target = bind_output_target(sidecar)
        except OutputTargetError as error:
            raise ValueError('Lyrics sidecar destination is unsafe') from error
        if output_target.existed:
            raise ValueError('Lyrics sidecar appeared while preparing the edit; retry the command')
        identity = IDENTITY.identify(media, pcm=vas.controller.fingerprint_pcm())
        result = IDENTITY.lyrics(media, identity)
        content = result.synced or result.plain
        if not content:
            raise ValueError('No lyrics are available to create an LRC sidecar')
        if not _confirm_action(f'Create adjacent lyrics file "{sidecar}"?', assume_yes=assume_yes):
            IPrint('Lyrics edit cancelled', visible=visible)
            return None
        descriptor, temporary_name = tempfile.mkstemp(prefix=f'.{sidecar.name}.', dir=sidecar.parent)
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                stream.write(content.rstrip() + '\n')
                stream.flush()
                os.fsync(stream.fileno())
            try:
                output_target.activate(temporary)
            except OutputTargetError as error:
                raise ValueError(str(error)) from error
        finally:
            temporary.unlink(missing_ok=True)
    _open_text_document(sidecar, 'Lyrics sidecar')
    return sidecar


def recycle_library_media(arguments):
    if not arguments:
        raise MediaRemovalError('Usage: rm|del <library-index|indexed-path> [y|yes|--yes]')
    yes, values = _confirmation_bypass(arguments, preserve_single_bare=True)
    if not values:
        raise MediaRemovalError('Usage: rm|del <library-index|indexed-path> [y|yes|--yes]')
    reference = ' '.join(values)
    if reference.isdigit():
        display_index = int(reference)
        if display_index < 1 or display_index > len(_sound_files):
            raise MediaRemovalError(f'Library index must be between 1 and {len(_sound_files)}')
        target = MEDIA_REMOVAL.resolve(_sound_files[display_index - 1])
        if target.display_index != display_index:
            raise MediaRemovalError('Library index changed; run the numeric lookup again')
    else:
        target = MEDIA_REMOVAL.resolve(reference)
    position = f'Library #{target.display_index}' if target.display_index is not None else 'Indexed library item'
    if not _confirm_action(
        f'Move {position} | "{target.title}" to the operating-system trash?\n'
        f'Library ID: {target.library_id}\nPath: "{target.path}"',
        assume_yes=yes,
    ):
        IPrint('Media removal cancelled', visible=visible)
        return None
    removed = MEDIA_REMOVAL.remove(target)
    reload_sounds(quick_load=True)
    IPrint(f'Moved to trash: {removed.path}', visible=visible)
    return removed


HELP_GROUPS = (
    ('Getting started', 'help <topic>, tui, web session, all, ls, <number>, now, progress'),
    ('Playback', 'play <number>, pause, stop, next, prev, mute, volume, autonext, loop status/once/infinite/off, reset, .reset, restart, .., play @name, forward help'),
    ('Private catalog', 'catalog play <recording-id>/<edition-id>'),
    ('Seek and fade', 'seek <time>, fade in/out, fade to <volume>, fade from <v1> to <v2>'),
    ('Video and captions', 'play <number|path|current> --audio|--video|--auto, captions status/tracks/select/auto/language/load/replace/on/off/clear/offset/shift, avsync status/set/shift/reset, chapters list/current/show/find/goto/next/prev/first/last/restart/help'),
    ('Queue', 'queue list/tree/add/insert/remove/move/jump/order/repeat/reset, queue ys|youtube'),
    ('Search and online sources', 'find/rfind/lfind, /ys, /yl, /ml, album, station, pod/pods, /rss'),
    ('Music wall', 'wall profile/add/review/take/feed/matches/quiz; fanroom help for live artist rooms'),
    ('Downloads', 'dl [y|yes|--yes], download-yv|dl-yv, download-ya|dl-ya, download-ml|dl-ml'),
    (
        'Library',
        'library roots/status/scan/info/verify, reload, rename short, block/unblock, region/regions',
    ),
    ('Playlists', 'playlist list/create/show/add/remove/move/order/play/queue/import/export; transfer copy/move'),
    ('Tags', 'tag help/list/create/attach/detach/show/rename/delete/find/play/queue/group'),
    ('Sound design', 'fx presets/preset/set/save/load/pulse/mic/tempo/plugin/off, soundbank list/play/export/export-all, speed <rate>'),
    ('Listener profiles', 'profile list/current/create/use/rename, accounts setup'),
    ('Composition', 'dj help/load/play/crossfade/record/share, strudel open/list/new/show/export/import/play/delete, tone help/sine/triangle/square/sawtooth/harmony/sweep/procedure/voices/synth/sfx/keys'),
    ('Session recipes', 'session record/list/status/stop/inspect/play/seek; verified sources and two-source crossfades'),
    ('Paired desktops', 'room status/host/stop/invite/requests/approve/reject/devices/revoke/connect/poll/now/cancel/disconnect'),
    ('Lyrics', 'lyrics|lyr, lyrics edit|lyr edit, open lyrics'),
    ('Artists', 'artist discover/emerging/search/follow/unfollow/list/releases/tracks/news/refresh/inbox/read'),
    ('Radio', 'radio search/list/play/add/info/metadata/resync/health/leveling'),
    ('Discord Presence', 'discord presence off/app/track/session/status/refresh'),
    ('Settings', 'theme, desktop open/close, autoplay|autonext, sleep, youtube auth, replaygain, output device, eq status/on/off/band/preamp/reset/preset, hotspots status/enable/disable/retention/logging/clear/current'),
    (
        'Diagnostics',
        'now, progress, media info/probe/fingerprint/identify/local-match/stream-url, tools/setup/library status, check_dev',
    ),
    (
        'Dangerous/destructive commands',
        'rm|del, playlist delete/clear, queue clear, library clean, setup restart [y|yes|--yes]',
    ),
)

HELP_EXAMPLES = {
    'Sound design': ('fx preset choir', 'soundbank play glass-opal 330', 'speed 0.8'),
    'Listener profiles': ('profile list', 'accounts setup karaoke'),
    'Getting started': ('all', '1', 'now', 'help playback', 'web session'),
    'Playback': ('play 4', 'p', '+', 'autonext on', 'loop once', 'reset', '.reset', 'restart', '..', 'forward resolve evening'),
    'Session recipes': ('session record evening', 'session stop', 'session inspect evening',
                        'session play evening', 'session seek 01:30'),
    'Music wall': ('wall help', 'wall add track "Artist" "Title"', 'fanroom help'),
    'Artists': ('artist discover indie', 'artist search "Suggahunny"', 'artist refresh', 'artist inbox'),
    'Paired desktops': ('room status', 'room host 192.168.1.10 8765', 'room invite "desktop-invitation.json"',
                       'room requests', 'room devices', 'room stop'),
    'Seek and fade': ('seek +30s', 'seek 50%', 'fade out 10', 'fade from 20 to 80 in 6'),
    'Video and captions': ('play current --audio', '/ys "concert" 5 --video', 'captions tracks', 'captions select 2', 'captions load "movie.srt"', 'captions shift +250', 'avsync shift -100', 'chapters next', '.chapter 3'),
    'Queue': ('queue add 4', 'queue ys "artist title" 5', '/ysq "artist title"', 'queue next'),
    'Search and online sources': ('find artist title 10', '/ys artist title 5', '/yl <YouTube URL>', '/ml <URL>'),
    'Downloads': ('dl', 'dl --yes', 'download-ya current --yes', 'download-ml <URL> mp3', 'download-ya status'),
    'Library': ('library status', 'library scan changed', 'block 4', 'region show 4', 'regions'),
    'Playlists': (
        'playlist list', 'playlist create "Road trip"', 'playlist add "Road trip" media 4 7',
        'transfer copy to playlist "Road trip" from favs items 1-3 --dry-run',
        'transfer move to favs from playlist "Road trip" items all',
    ),
    'Tags': (
        'tag help', 'tag attach current "Late night"', 'tag find --all ambient --not live',
        'tag play 1', 'tag queue 2', 'tag group create Mood',
    ),
    'Composition': ('dj status', 'dj crossfade 100 4', 'strudel open', 'strudel new "Night pattern"', 'strudel list', 'strudel play "Night pattern"'),
    'Lyrics': ('lyrics', 'lyrics edit', 'open lyrics'),
    'Radio': ('radio search jazz', 'radio list', 'radio play 1', 'radio metadata'),
    'Discord Presence': ('discord presence status', 'discord presence track', 'discord presence off'),
    'Settings': ('theme list', 'desktop close status', 'autonext status', 'sleep 30m pause fade 5m', 'eq band 1khz 3', 'eq deesser gentle', 'eq preset save "Quiet listening"'),
    'Diagnostics': ('now', 'tools status', 'library verify', 'media probe current', 'media local-match current'),
    'Dangerous/destructive commands': ('rm 4', 'playlist delete "Road trip" --yes', 'exit y'),
}

HELP_TOPIC_ALIASES = {
    'wall': 'Music wall',
    'jam': 'Music wall',
    'fanroom': 'Music wall',
    'artist': 'Artists',
    'tag': 'Tags',
    'transfer': 'Playlists',
    'online': 'Search and online sources',
    'details': 'Diagnostics',
    'app': 'Settings',
    'hotspots': 'Settings',
    'room': 'Paired desktops',
}


def _crossfade_projection():
    seconds = float(vas.controller.crossfade_seconds)
    return {
        'schema_version': 1,
        'enabled': seconds > 0,
        'seconds': seconds,
        'curve': 'equal-power',
        'automatic_only': False,
    }


def _set_crossfade_seconds(value):
    if isinstance(value, bool):
        raise ValueError('Crossfade duration must be a number from 0 to 30 seconds')
    try:
        seconds = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError('Crossfade duration must be a number from 0 to 30 seconds') from error
    if not math.isfinite(seconds) or not 0 <= seconds <= CROSSFADE_MAX_SECONDS:
        raise ValueError('Crossfade duration must be a number from 0 to 30 seconds')
    with _SETTINGS_WRITE_LOCK:
        playback_settings = SETTINGS.setdefault('playback', {})
        missing = object()
        previous_setting = playback_settings.get('crossfade seconds', missing)
        previous_runtime = float(vas.controller.crossfade_seconds)
        playback_settings['crossfade seconds'] = seconds
        vas.controller.set_crossfade_seconds(seconds)
        try:
            save_user_settings(SETTINGS, RUNTIME_PATHS.settings)
        except Exception:
            vas.controller.set_crossfade_seconds(previous_runtime)
            if previous_setting is missing:
                playback_settings.pop('crossfade seconds', None)
            else:
                playback_settings['crossfade seconds'] = previous_setting
            raise
    if seconds > 0 and previous_runtime == 0:
        _refresh_crossfade_prefetch()
    projection = _crossfade_projection()
    DESKTOP_CONTROL.emit('crossfade', projection)
    return projection


def crossfade_command(arguments):
    operation = arguments[0].casefold() if arguments else 'status'
    if operation == 'status' and len(arguments) <= 1:
        projection = _crossfade_projection()
    elif len(arguments) == 1 and operation == 'on':
        current = float(vas.controller.crossfade_seconds)
        projection = _set_crossfade_seconds(current if current > 0 else CROSSFADE_DEFAULT_SECONDS)
    elif len(arguments) == 1 and operation == 'off':
        projection = _set_crossfade_seconds(0)
    elif len(arguments) == 1:
        projection = _set_crossfade_seconds(arguments[0])
    else:
        raise ValueError('Usage: crossfade [status|on|off|SECONDS]')
    state = 'on' if projection['enabled'] else 'off'
    duration = f"{projection['seconds']:g} seconds" if projection['enabled'] else '0 seconds'
    auto_next = 'on' if AUTOPLAY_ENABLED else 'off'
    IPrint(
        f'Crossfade: {state} ({duration}; equal-power; track selections and auto-next; '
        f'auto-next is {auto_next})',
        visible=visible,
    )
    return projection

def _current_stem_media():
    snapshot = vas.controller.snapshot()
    media = snapshot.media
    if media is None or snapshot.state not in {
        PlaybackState.BUFFERING,
        PlaybackState.PLAYING,
        PlaybackState.PAUSED,
        PlaybackState.SEEKING,
        PlaybackState.CROSSFADING,
    }:
        raise StemError('Stem controls require current media')
    if media.capabilities.live or not media.capabilities.finite:
        raise StemError('Stem separation is unavailable for live or unbounded media')
    return media


def _print_stem_status():
    status = STEMS.status()
    monitor = vas.controller.stem_monitor_status()
    selection = _STEM_SELECTION['names'] if monitor['active'] else ()
    monitor_label = ', '.join(selection) if selection else (
        'original mix (transitioning)' if monitor['transitioning'] else 'original mix'
    )
    rows = (
        ('Separator', 'available' if STEMS.separator_available() else 'not installed'),
        ('Preparation', status.state),
        ('Media', status.title or 'none'),
        ('Model', status.model or 'none'),
        ('Stage', status.stage or 'idle'),
        ('Progress', f'{status.progress * 100:.0f}%'),
        ('Available stems', ', '.join(status.available_stems) or 'none'),
        ('Local monitor', monitor_label),
    )
    IPrint(tbl(rows, tablefmt='plain'), visible=visible)
    if status.error:
        IPrint(f'Stem preparation error: {status.error}', visible=visible)
    if not STEMS.separator_available():
        IPrint('Install the optional local separator with: python -m pip install demucs', visible=visible)
    return {'job': status.public(), 'monitor': monitor, 'selection': selection}


def stems_command(arguments):
    """Prepare, monitor, combine, export, or clear identity-bound local stems."""
    global _STEM_SELECTION
    if not arguments or arguments == ['status']:
        return _print_stem_status()
    operation = arguments[0].casefold()
    if operation == 'help':
        IPrint(
            'stems status | prepare [4|6] [--yes] | solo <stem|acapella|karaoke> | '
            'mix <stem> [stem ...] | original | cancel | export <directory> [--yes] | clear [--yes]',
            visible=visible,
        )
        IPrint('Stable 4-stem model: vocals, drums, bass, other. '
               'The 6-stem guitar/piano model is experimental.', visible=visible)
        return None
    if operation == 'prepare':
        yes, values = _confirmation_bypass(arguments[1:])
        if len(values) > 1 or (values and values[0] not in {'4', '6'}):
            raise StemError('Usage: stems prepare [4|6] [--yes]')
        if not STEMS.separator_available():
            raise StemError('The optional Demucs separator is not installed; run: python -m pip install demucs')
        media = _current_stem_media()
        stem_count = values[0] if values else '4'
        if not _confirm_action(
            f'Prepare {stem_count} local stems for "{media.title or "Current media"}"? '
            'This can use substantial CPU, disk space, and may download model weights once.',
            assume_yes=yes,
        ):
            IPrint('Stem preparation cancelled', visible=visible)
            return None
        uri, headers = vas.controller.stem_analysis_source(media.stable_id)
        status = STEMS.prepare(media, StemInput(uri, headers), stem_count=stem_count)
        IPrint(f'Stem preparation queued for "{status.title}"; use "stems status" for progress', visible=visible)
        return status.public()
    if operation == 'cancel':
        if len(arguments) != 1:
            raise StemError('Usage: stems cancel')
        IPrint('Stem preparation cancellation requested' if STEMS.cancel() else 'No stem preparation is running',
               visible=visible)
        return None
    if operation in {'solo', 'mix'}:
        media = _current_stem_media()
        requested = arguments[1:]
        if not requested or (operation == 'solo' and len(requested) != 1):
            raise StemError(f'Usage: stems {operation} <stem>' + (' [stem ...]' if operation == 'mix' else ''))
        manifest = STEMS.manifest(media.stable_id)
        if manifest is None:
            raise StemError('Prepare stems for the current media first')
        names = parse_stem_selection(requested, manifest.stems)
        if not names:
            raise StemError('Use "stems original" to restore the original mix')
        karaoke_aliases = {'karaoke', 'instrument', 'instrumental', 'instruments'}
        if operation == 'solo' and len(names) != 1 and requested[0].casefold() not in karaoke_aliases:
            raise StemError('Solo accepts one stem; use "stems mix" for combinations')
        lease = STEMS.acquire(media.stable_id, names)
        try:
            vas.controller.configure_stem_monitor(media.stable_id, lease.paths, lease=lease)
        except PlaybackError as error:
            lease.release()
            raise StemError(str(error)) from error
        except BaseException:
            lease.release()
            raise
        _STEM_SELECTION = {'media_id': media.stable_id, 'names': names}
        IPrint(f'Local stem monitor: {", ".join(names)}', visible=visible)
        return names
    if operation in {'original', 'off'}:
        if len(arguments) != 1:
            raise StemError('Usage: stems original')
        media = _current_stem_media()
        try:
            vas.controller.configure_stem_monitor(media.stable_id, ())
        except PlaybackError as error:
            raise StemError(str(error)) from error
        _STEM_SELECTION = {'media_id': None, 'names': ()}
        IPrint('Local stem monitor: original mix', visible=visible)
        return ()
    if operation == 'export':
        yes, values = _confirmation_bypass(arguments[1:])
        if len(values) != 1:
            raise StemError('Usage: stems export <directory> [--yes]')
        status = STEMS.status()
        manifest = STEMS.manifest(status.media_id)
        if manifest is None:
            raise StemError('No prepared stems are available to export')
        destination = Path(values[0]).expanduser()
        if not _confirm_action(
            f'Export {len(manifest.stems)} WAV stems for "{manifest.title}" beneath "{destination}"?',
            assume_yes=yes,
        ):
            IPrint('Stem export cancelled', visible=visible)
            return None
        exported = STEMS.export(manifest.media_id, destination, overwrite=yes)
        IPrint(f'Exported {len(exported)} stems to {exported[0].parent}', visible=visible)
        return exported
    if operation == 'clear':
        yes, values = _confirmation_bypass(arguments[1:])
        if values:
            raise StemError('Usage: stems clear [--yes]')
        status = STEMS.status()
        if status.media_id is None:
            raise StemError('No prepared stems are available to clear')
        if not _confirm_action(f'Clear cached stems for "{status.title or "Current media"}"?', assume_yes=yes):
            IPrint('Stem cache clear cancelled', visible=visible)
            return None
        monitor = vas.controller.stem_monitor_status()
        if monitor['active'] or monitor['transitioning']:
            raise StemError('Restore the original mix and let its short transition finish before clearing stems')
        cleared = STEMS.clear(status.media_id)
        _STEM_SELECTION = {'media_id': None, 'names': ()}
        IPrint('Cached stems cleared' if cleared else 'No cached stems were found', visible=visible)
        return cleared
    raise StemError('Unknown stems command; run "stems help"')

def eq_command(arguments):
    """Inspect or change local-listening EQ through the same service as desktop."""
    intent = equalizer_command_intent(arguments)
    try:
        status = EQUALIZER.apply(intent) if intent else EQUALIZER.status()
    except OSError:
        raise ValueError('Could not save equalizer settings') from None
    DESKTOP_CONTROL.emit('equalizer', status)
    IPrint(f'Equalizer: {"enabled" if status["enabled"] else "bypassed"}; '
           f'preamp {status["preamp"]:+g} dB; local output only', visible=visible)
    IPrint(f'Podcasts and audiobooks · soften S sounds: {status["deesser"]}', visible=visible)
    IPrint(tbl(zip(status['frequencies'], status['bands']), headers=('Hz', 'dB')), visible=visible)
    IPrint(f'Conservative preamp suggestion: {status["recommended_preamp"]:g} dB (not automatic); '
           f'overload blocks since reset: {status["overload_blocks"]}', visible=visible)
    if status['fault'] or status['warning']:
        IPrint(status['warning'] or 'EQ processing unavailable; playback bypassed', visible=visible)
    if arguments == ['preset', 'list']:
        IPrint(tbl([(row['name'], 'Factory' if row['factory'] else 'User') for row in status['presets']],
                   headers=('Preset', 'Origin')), visible=visible)
    return status


def _persist_playback_event_configuration(
    *,
    enabled: bool | None = None,
    retention_days: int | None = None,
    forward_to_log: bool | None = None,
):
    """Persist local event-capture controls before publishing live changes."""
    if enabled is not None and type(enabled) is not bool:
        raise ValueError('Hotspot capture setting must be true or false')
    if forward_to_log is not None and type(forward_to_log) is not bool:
        raise ValueError('Hotspot log forwarding must be true or false')
    if retention_days is not None and (
        isinstance(retention_days, bool)
        or not isinstance(retention_days, int)
        or not 1 <= retention_days <= 3650
    ):
        raise ValueError('Hotspot retention must be between 1 and 3650 days')
    with _SETTINGS_WRITE_LOCK:
        previous_present = 'playback events' in SETTINGS
        previous_section = SETTINGS.get('playback events')
        section = dict(previous_section) if isinstance(previous_section, dict) else {}
        if enabled is not None:
            section['enabled'] = enabled
        if retention_days is not None:
            section['retention days'] = retention_days
        if forward_to_log is not None:
            section['forward to log'] = forward_to_log
        SETTINGS['playback events'] = section
        try:
            save_user_settings(SETTINGS, RUNTIME_PATHS.settings)
        except Exception:
            if previous_present:
                SETTINGS['playback events'] = previous_section
            else:
                SETTINGS.pop('playback events', None)
            raise
        PLAYBACK_EVENTS.configure(
            enabled=enabled,
            retention_days=retention_days,
            forward_to_log=forward_to_log,
        )
    return PLAYBACK_EVENTS.status()


def player_volume_command(arguments, *, native_terminal=False):
    """Amplification requires an explicit decision at the standalone host prompt."""
    global cached_volume
    if not arguments:
        IPrint(f'}}}} {cached_volume * 100:g} %', visible=visible)
        return cached_volume
    if (len(arguments) != 1 or not re.fullmatch(r'[0-9]{1,3}', arguments[0])
            or int(arguments[0]) > 200):
        raise ValueError('Use volume with a whole percentage from 0 to 100, or up to 200 at the host prompt.')
    percent = int(arguments[0])
    if percent > 100:
        if (not native_terminal or not visible or DESKTOP_CONTROL.enabled or paired_picture.browser() is not None
                or _WEB_SESSION_GATE.locked()):
            raise ValueError('Volume above 100% requires the standalone host prompt.')
        if not _confirm_action(f'Amplifying to {percent}% can cause clipping or distortion. Continue?'):
            IPrint(f'Volume unchanged at {cached_volume * 100:g}%', visible=visible)
            return cached_volume
    try:
        rejected = vas.player.audio_set_volume(percent) == -1
    except Exception:
        raise ValueError('The playback device rejected this volume.') from None
    if rejected:
        raise ValueError('The playback device rejected this volume.')
    cached_volume = percent / 100
    return cached_volume


def streams_command(arguments):
    try:
        if arguments and arguments[0] in {'xp', 'artists'}:
            if len(arguments) == 1:
                scores = listening_xp.totals(STREAM_TIME)
            elif len(arguments) == 2 and arguments[1] in {'1d', '7d', '30d'}:
                scores = listening_xp.totals(STREAM_TIME, periods=True)['periods'][arguments[1]]
                duration = "24 hours" if arguments[1] == "1d" else arguments[1][:-1] + " days"
                IPrint(f"Plays started in the last {duration}", visible=visible)
            else:
                raise ValueError('Use streams xp or streams artists with optional 1d, 7d or 30d.')
            if scores.get('collaborationPlays', 0):
                IPrint(f"Collaborations · {scores['collaborationPlays']} plays · "
                       f"{scores['collaborationSeconds']/3600:.2f} h included in profile", visible=visible)
            IPrint(f"Profile · {scores['seconds']/3600:.2f} h · {scores['xp']} XP", visible=visible)
            if arguments[0] == 'artists':
                if scores.get('artistCount', 0) > len(scores['artists']):
                    IPrint(f"Top {len(scores['artists'])} of {scores['artistCount']} artists · "
                           f"{scores['identifiedArtistCount']} identified across all plays", visible=visible)
                for row in scores['artists']:
                    name = ''.join(c for c in row['name'] if c.isprintable())
                    plays = ""
                    if "plays" in row:
                        unit = "play" if row["plays"] == 1 else "plays"
                        plays = f" · {row['plays']} {unit}"
                    if row.get("collaborationPlays"):
                        plays += f" ({row['collaborationPlays']} with other artists)"
                    IPrint(f"{name} · {row['seconds']/3600:.2f} h · {row['xp']} XP{plays}", visible=visible)
            return
        if arguments and arguments[0] in {'share-xp', 'withdraw-xp', 'global', 'leaders', 'shared-xp', 'preview-plays', 'share-plays'}:
            if paired_picture.browser() is not None or _WEB_SESSION_GATE.locked():
                raise ValueError('Use the shared artist ledger from a standalone host terminal only.')
            if arguments == ['leaders']:
                result = listening_xp.leaders(STREAM_TIME)
            elif arguments == ['shared-xp']:
                result = listening_xp.shared_xp()
            elif arguments == ['preview-plays']:
                result = listening_xp.preview_plays(STREAM_TIME)
            elif arguments == ['share-plays', 'confirm']:
                result = listening_xp.share_plays(STREAM_TIME)
            elif arguments == ['share-xp', 'confirm']:
                result = listening_xp.contribute(STREAM_TIME)
            elif arguments == ['withdraw-xp', 'confirm']:
                result = listening_xp.withdraw()
            elif arguments[0] == 'global' and len(arguments) == 2:
                result = listening_xp.artist_total(arguments[1])
            else:
                raise ValueError('Use streams leaders, streams global ARTIST-UUID, streams shared-xp, streams preview-plays, streams share-plays confirm, streams share-xp confirm or streams withdraw-xp confirm.')
            IPrint(result, visible=visible)
            return
        if arguments == ['export-xp']:
            if paired_picture.browser() is not None:
                raise ValueError('Export from the host only.')
            path = listening_xp.export_xp(STREAM_TIME, RUNTIME_PATHS.state('artist-xp'))
            IPrint(f'Private artist totals saved to {path}. Nothing was sent.', visible=visible)
            return
        for line in describe_streams(STREAM_TIME, arguments, vas.controller.snapshot().media, _library_media):
            IPrint(line, visible=visible)
    except SQLiteError:
        IPrint('Listening history is unavailable right now.', visible=visible)


def hotspots_command(arguments):
    """Control and inspect local personal interaction hotspot capture."""
    normalized = [value.casefold() for value in arguments]
    operation = normalized[0] if normalized else 'status'
    if not normalized or normalized == ['status']:
        status = PLAYBACK_EVENTS.status()
        IPrint(
            f'Personal interaction hotspots: {"enabled" if status["enabled"] else "disabled"}; '
            f'retention {status["retention_days"]} days; stored {status["stored"]}; '
            f'pending {status["pending"]}/{status["capacity"]}; dropped {status["dropped"]}; '
            f'log forwarding {"on" if status["forward_to_log"] else "off"}',
            visible=visible,
        )
        return status
    if len(normalized) == 1 and operation in {'enable', 'disable'}:
        status = _persist_playback_event_configuration(enabled=operation == 'enable')
        IPrint(f'Personal interaction hotspot capture {operation}d.', visible=visible)
        return status
    if len(normalized) == 2 and operation == 'retention':
        try:
            days = int(normalized[1])
        except ValueError:
            raise ValueError('Hotspot retention must be a whole number of days') from None
        status = _persist_playback_event_configuration(retention_days=days)
        IPrint(f'Personal interaction hotspot retention set to {days} days.', visible=visible)
        return status
    if len(normalized) == 2 and operation == 'logging' and normalized[1] in {'on', 'off'}:
        status = _persist_playback_event_configuration(forward_to_log=normalized[1] == 'on')
        IPrint(f'Playback-event log forwarding {normalized[1]}.', visible=visible)
        return status
    if normalized == ['clear', '--yes']:
        if not PLAYBACK_EVENTS.clear():
            raise ValueError('Could not clear personal interaction hotspot history')
        IPrint('Personal interaction hotspot history cleared.', visible=visible)
        return PLAYBACK_EVENTS.status()
    if operation == 'clear':
        raise ValueError('Clearing personal interaction hotspot history requires: hotspots clear --yes')
    if operation == 'current':
        if len(normalized) > 3:
            raise ValueError('Usage: hotspots current [bin-seconds] [linear|log1p]')
        snapshot = vas.controller.snapshot()
        if snapshot.media is None:
            raise ValueError('No media is currently active')
        try:
            bin_seconds = float(normalized[1]) if len(normalized) >= 2 else 10.0
        except ValueError:
            raise ValueError('Hotspot bin width must be a positive number') from None
        raw_scaling = normalized[2] if len(normalized) == 3 else 'linear'
        if raw_scaling not in {'linear', 'log1p'}:
            raise ValueError('Hotspot scaling must be linear or log1p')
        scaling: Scaling = 'log1p' if raw_scaling == 'log1p' else 'linear'
        rows = PLAYBACK_EVENTS.aggregate(
            snapshot.media.stable_id,
            bin_seconds=bin_seconds,
            scaling=scaling,
            seeks_only=True,
        )
        IPrint('Personal interaction hotspots (deliberate seek destinations)', visible=visible)
        IPrint(
            tbl(
                [
                    (
                        _status_time(row['start_seconds']),
                        row['seek_destinations'],
                        f'{row["intensity"]:.3f}',
                    )
                    for row in rows
                ],
                headers=('Position', 'Seek destinations', 'Intensity'),
                tablefmt='plain',
            ),
            visible=visible,
        )
        return rows
    raise ValueError(
        'Usage: hotspots [status|enable|disable|retention DAYS|logging on|logging off|'
        'clear --yes|current [bin-seconds] [linear|log1p]]'
    )


def waveform_command(arguments):
    """Toggle the same inline waveform as the desktop shortcut."""
    if arguments:
        raise ValueError("Usage: waveform (or w)")
    if not DESKTOP_CONTROL.enabled:
        raise ValueError("Waveform view requires the Mariana desktop player.")
    state = _playback_status_projection()
    if not state.media_id or not state.seekable or state.live or not state.finite or not state.duration_seconds:
        raise ValueError("Play a seekable recording to view its waveform.")
    if not DESKTOP_CONTROL.emit("desktop-open", {"panel": "waveform", "media_id": state.media_id}):
        raise ValueError("The Mariana desktop control channel is unavailable.")
    IPrint("Requested a waveform toggle on the playback bar.", visible=visible)


def loop_command(arguments, *, announce=True, expected_id=None):
    """Inspect or configure finite current-media looping."""
    operation = arguments[0].casefold() if arguments else 'status'
    operation = {
        '1': 'once',
        'on': 'infinite',
        'forever': 'infinite',
    }.get(operation, operation)
    if len(arguments) > 1 or operation not in {'status', 'once', 'infinite', 'off'}:
        raise ValueError('Usage: loop [status|once|infinite|off]')

    if expected_id and getattr(vas.controller.snapshot().media, 'stable_id', None) != expected_id:
        raise ValueError('Recording changed')
    if operation == 'off':
        _set_loop_override()
        if QUEUE.state().get('repeat_mode') == 'one':
            QUEUE.set_repeat('off')
    elif operation in {'once', 'infinite'}:
        snapshot = vas.controller.snapshot()
        media = snapshot.media
        if media is None or snapshot.state in {PlaybackState.IDLE, PlaybackState.FAILED}:
            raise ValueError('No current media is available to loop')
        if not media.capabilities.finite or media.capabilities.live:
            raise ValueError('Looping requires finite media; live streams cannot be looped')
        if operation == 'once' and QUEUE.state().get('repeat_mode') == 'one':
            QUEUE.set_repeat('off')
        elif operation == 'infinite':
            QUEUE.set_repeat('one')
        _set_loop_override(operation, media)

    if operation != 'status':
        vas.controller.clear_prefetch()
        _refresh_crossfade_prefetch()
    status = _loop_status()
    if status['mode'] == 'once':
        message = f"Loop: once; one replay remaining for {status['title']}"
    elif status['mode'] == 'infinite':
        message = f"Loop: infinite for {status['title']}"
    else:
        suffix = ' (queue repeat-all remains active)' if status['queue_repeat'] == 'all' else ''
        message = f'Loop: off{suffix}'
    if announce:
        IPrint(message, visible=visible)
    _emit_queue_desktop_state()
    return status


def catalog_command(arguments):
    from mariana.catalog_playback import catalog_media

    if len(arguments) != 2 or arguments[0].casefold() != 'play':
        raise ValueError('Usage: catalog play <recording-id>/<edition-id>')
    media = _ensure_media_playable(catalog_media(arguments[1]))
    try:
        vas.supervisor.play(media, probe=False, origin='cli')
    except MediaFailure as error:
        raise ValueError(str(error)) from None
    _set_current_media_state(media)
    _record_successful_start(media)
    IPrint(f'Playing Mariana catalog edition {media.original_uri}', visible=visible)


def restart_command(arguments, *, start_playing=False, expected_media_id=None):
    """Seek to the preferred start and optionally play immediately."""
    if arguments:
        raise ValueError('Usage: ..' if start_playing else 'Usage: restart')
    snapshot = vas.controller.snapshot()
    if expected_media_id is not None:
        if snapshot.media is None or snapshot.media.stable_id != expected_media_id:
            raise ValueError('Current media changed; try again')
        _ensure_media_playable(snapshot.media)
    if snapshot.media is None:
        if not currentsong_length or currentsong_length == -1:
            raise ValueError('No finite audio is available to restart')
    elif (
        not snapshot.media.capabilities.finite or snapshot.media.capabilities.live
        or not snapshot.media.capabilities.seekable
    ):
        raise ValueError('No finite audio is available to restart')
    region = PLAY_REGIONS.get(snapshot.media) if snapshot.media is not None else None
    target = region.start_seconds if region is not None and region.start_seconds is not None else 0.0
    if not song_seek(timeval=target, start_playing=start_playing, respect_region_start=snapshot.media is None):
        raise ValueError('The current source rejected the restart seek')
    _sync_legacy_playback_state()
    return target


_DJ_SESSION = None


def _close_dj():
    if _DJ_SESSION is not None:
        return _DJ_SESSION.close()


def _remove_blocked_dj_source(media):
    if _DJ_SESSION is not None and media.source == MediaSource.LOCAL:
        _DJ_SESSION.unload_source(media.original_uri)


def _install_and_resume(app, label, resume):
    """Offer a missing application on the host and continue the original command once."""
    from mariana.external_app_setup import external_app_install_plan, install_reviewed_app
    from mariana.install_prompt_context import current_install_prompt, review_install
    from mariana.terminal_io import current_session

    hooks = current_install_prompt()
    host = current_session()
    completed = False

    def progress(message):
        if hooks:
            hooks.progress(message)
        else:
            print(message, flush=True)

    try:
        if hooks is None and (not visible or (host is None and not (sys.stdin and sys.stdin.isatty()))):
            raise ValueError(f'{label} is required. Run this command in an interactive Mariana terminal to set it up.')
        plan = external_app_install_plan(app)
        read = hooks.read if hooks else (host.prompt if host is not None else input)
        locations = review_install(plan, label, read)
        if app == 'mixxx' and locations is not None and not _MIX_FOREGROUND.get():
            def install():
                job = studio_jobs.mixxx
                job.checkpoint()
                job.phase('install')
                executable = install_reviewed_app(plan, job.progress, job.ask, locations)
                job.checkpoint()
                if executable is None:
                    return 'Mixxx setup cancelled.'
                return resume(executable)

            result = studio_jobs.mixxx.start(install, grace=0, cancellable=True)
            if hooks:
                hooks.finish('Mixxx setup submitted. Check dj mixxx jobs.', ok=True)
            return result
        executable = install_reviewed_app(plan, progress, read, locations) if locations is not None else None
        if executable is not None:
            progress(f'{label} is ready. Continuing the command…')
            result = resume(executable)
            completed = True
        else:
            result = f'{label} setup cancelled.'
    except (KeyboardInterrupt, EOFError):
        result = f'{label} setup cancelled.'
    except (OSError, ValueError):
        if hooks:
            hooks.finish(f'{label} setup could not finish. See the host terminal for details.', ok=False)
        raise
    if hooks:
        receipt = f'{label} is ready. The command completed.' if completed else result
        hooks.finish(receipt, ok=completed)
    return result


_MIX_FOREGROUND = ContextVar('mixxx_foreground', default=False)


def dj_command(arguments, *, native_terminal=False):
    global _DJ_SESSION
    mix_words = [word.casefold() for word in arguments]
    if mix_words == ['mixxx', 'jobs']:
        result = studio_jobs.mixxx.status(private=paired_picture.browser() is None)
        IPrint(result, visible=visible)
        return result
    if mix_words in (['mixxx', 'continue'], ['mixxx', 'cancel']):
        if not native_terminal or not visible or paired_picture.browser() is not None:
            raise ValueError('Review setup decisions at the native terminal.')
        result = studio_jobs.mixxx.respond(input if mix_words[1] == 'continue' else None)
        IPrint(result, visible=visible)
        return result
    if mix_words[:1] == ['mixxx'] and studio_jobs.mixxx.active():
        IPrint('A Mixxx operation is running. Try dj mixxx jobs.', visible=visible)
        return 'A Mixxx operation is running.'
    if mix_words == ['mixxx', 'external', 'foreground']:
        if not native_terminal or paired_picture.browser() is not None:
            raise ValueError('Use the native terminal for source review.')
        token = _MIX_FOREGROUND.set(True)
        try:
            return dj_command(['mixxx', 'external'], native_terminal=True)
        finally:
            _MIX_FOREGROUND.reset(token)
    if mix_words[:2] == ['mixxx', 'midi']:
        if not native_terminal or not visible or paired_picture.browser() is not None:
            raise ValueError('Run dj mixxx midi from the native terminal.')
        from mariana import mixxx_control as bridge
        from mariana import mixxx_setup
        from mariana.external_app_setup import find_external_app

        words = mix_words[2:]
        if words in (['setup'], ['setup', 'background']):
            job = studio_jobs.mixxx
            deferred = words == ['setup', 'background']
            approval = 'Start the Windows MIDI wizard and allow it to add the Mariana mapping?'

            def configure_midi():
                job.phase('midi')
                job.checkpoint()
                if deferred and not mixxx_setup._ask(job.ask, approval):
                    raise studio_jobs.SetupCancelled
                job.checkpoint()
                return mixxx_setup.setup(find_external_app('mixxx'), job.ask, job.progress)

            if deferred and sys.platform != 'win32':
                raise ValueError('The standalone MIDI wizard requires Windows.')
            if deferred:
                result = job.start(configure_midi, grace=0, cancellable=True)
            else:
                result = job.start(configure_midi) if mixxx_setup._ask(input, approval) else 'MIDI setup cancelled.'
        elif words == ['status']:
            def read_midi():
                studio_jobs.mixxx.phase('feedback')
                return bridge.midi_command(words)

            result = studio_jobs.mixxx.start(read_midi)
        else:
            result = bridge.midi_command(words)
        IPrint(result, visible=visible)
        return result
    external = [word.casefold() for word in arguments[:2]] == ['mixxx', 'external']
    background = mix_words == ['mixxx', 'external', 'background'] or (
        mix_words == ['mixxx', 'external'] and native_terminal and not _MIX_FOREGROUND.get()
    )
    if background and (not native_terminal or not visible or paired_picture.browser() is not None):
        raise ValueError('Use the native terminal for background Mixxx setup.')
    if external and len(arguments) != 2 and not background:
        raise ValueError('Use dj mixxx external with no additional arguments.')
    if not external and len(arguments) > 1 and arguments[0].casefold() == 'mixxx':
        from mariana.mixxx_companion import connect, ensure_ready, require_companion
        from mariana.mixxx_control import command as mixxx_control

        verb = arguments[1].casefold()
        origin = paired_picture.browser()
        if origin is not None and verb in {'state', 'status'}:
            if mix_words[1:] not in (['state'], ['status'], ['state', 'json']):
                raise ValueError('Use dj mixxx state [json] or dj mixxx status.')
            # Follow the same approval and revocation checks as the paired Studio tab.
            code, view = origin.request('studio-decks', origin.token, {}, [])
            if code != 200:
                raise ValueError('Deck state unavailable. Check Studio permissions or retry the request.')
            if mix_words[-1] == 'json':
                result = json.dumps(view, ensure_ascii=False, allow_nan=False)
            else:
                result = 'Mixxx · ' + view['setup']
                for row in view['decks']:
                    transport = 'playing' if row['playing'] else 'paused' if row['track_loaded'] else 'empty'
                    result += f"\nDeck {'ABCD'[row['deck'] - 1]} · {transport}"
            IPrint(result, visible=visible)
            return result
        live = verb in {'state', 'status', 'deck', 'mixer', 'fx', 'record', 'play', 'pause', 'cue', 'crossfader', 'volume'}
        if live:
            ensure_ready()
        if arguments[1].casefold() == 'receive':
            from mariana.mixxx_deck_controls import loaded_path

            if len(arguments) != 4 or arguments[3].casefold() not in ('a', 'b'):
                raise ValueError('Use dj mixxx receive <Mixxx deck A–D> <Mariana deck A|B>.')
            ensure_ready()
            return dj_command(['load', arguments[3], str(loaded_path(arguments[2]))])

        if arguments[1].casefold() == 'load':
            from mariana.mixxx_live_load import load

            if len(arguments) < 4 or arguments[2].casefold() not in ('a', 'b', 'c', 'd'):
                raise ValueError('Use dj mixxx load A|B|C|D <local track index, path, or current>.')
            target = ' '.join(arguments[3:])
            try:
                media = vas.controller.snapshot().media if target.casefold() == 'current' else _media_from_argument(target)
            except QueueError as error:
                raise ValueError(str(error)) from error
            if media is None or media.source != MediaSource.LOCAL:
                raise ValueError('Choose a local audio file, the current local track, or a local library index.')
            _ensure_media_playable(media)
            ensure_ready()
            result = load(arguments[2], Path(media.original_uri))
            IPrint(result, visible=visible)
            return result

        mixxx_arguments = [word.casefold() for word in arguments[1:]]
        if mixxx_arguments in (['setup'], ['setup', 'companion']):
            result = studio_jobs.mixxx.start(connect, grace=0, cancellable=True)
        elif mixxx_arguments in (['audio', 'repair'], ['audio', 'restore']):
            from mariana.install_prompt_context import current_install_prompt
            from mariana.terminal_io import current_session

            hooks = current_install_prompt()
            host = current_session()
            read = hooks.read if hooks else (host.prompt if host is not None else None)
            if read is None and visible and sys.stdin and sys.stdin.isatty():
                read = input
            progress = hooks.progress if hooks else lambda message: print(message, flush=True)

            result = mixxx_control(arguments[1:], executable=require_companion(), read=read, progress=progress)
        elif live and (native_terminal or origin is not None):
            from mariana.mixxx_live_load import live_control

            result = live_control(arguments[1:])
        else:
            result = mixxx_control(arguments[1:])
        IPrint(result, visible=visible)
        return result
    from mariana.dj import DJSession

    if _DJ_SESSION is None:
        _DJ_SESSION = DJSession(RUNTIME_PATHS.state('dj-recordings'))
    if len(arguments) >= 3 and arguments[0].lower() == 'load':
        _DJ_SESSION.ffmpeg = MEDIA_TOOLS.get('ffmpeg bin')
        target = ' '.join(arguments[2:])
        try:
            media = vas.controller.snapshot().media if target.casefold() == 'current' else _media_from_argument(target)
        except QueueError as error:
            raise ValueError(str(error)) from error
        if media is None or media.source != MediaSource.LOCAL:
            raise ValueError('Choose a local audio file, loaded local track or local library index.')
        _ensure_media_playable(media)
        arguments = [*arguments[:2], media.original_uri]
    if background:
        result = _DJ_SESSION.open_external_background()
    elif external:
        from mariana.external_app_setup import MissingExternalApp

        try:
            result = _DJ_SESSION.open_external_mixxx()
        except MissingExternalApp as missing:
            result = _install_and_resume(missing.app, 'Mixxx', _DJ_SESSION.open_external_mixxx)
    elif len(arguments) == 1 and arguments[0].casefold() == 'mixxx':
        result = studio_jobs.mixxx.start(_DJ_SESSION.open_mixxx)
    else:
        result = _DJ_SESSION.command(arguments)
    IPrint(result, visible=visible)
    return result


CLIPS = ClipSession()
SPEECH = SpeechCapture(RUNTIME_PATHS.state('speech'))


def speech_command(arguments):
    if paired_picture.browser() is not None and arguments and arguments[0].casefold() in {
        'start', 'record', 'stop', 'canary', 'whisper', 'suggest', 'confirm', 'review', 'cancel', 'listen',
        'models', 'preview',
    }:
        raise ValueError('Microphone and voice actions require the native host.')
    if arguments and arguments[0].casefold() in {'start', 'record'}:
        voice_actions.assistant.handle('cancel', None, None, None)
    if arguments and arguments[0].casefold() == 'preview':
        message = voice_actions.assistant.preview(' '.join(arguments[1:]), vas.controller.snapshot().session_id)
        IPrint(message, visible=visible)
        return message
    if len(arguments) > 1 and arguments[0].casefold() == 'actions':
        message = voice_actions.search_actions(' '.join(arguments[1:]))
        IPrint(message, visible=visible)
        return message
    if arguments and arguments[0].casefold() == 'listen':
        if len(arguments) not in {2, 3} or (len(arguments) == 3 and arguments[2] != '--temporary'):
            raise ValueError('Use speech listen vosk|canary|whisper [--temporary].')
        flags = {'temporary': True} if len(arguments) == 3 else {}
        message = voice_actions.assistant.listen(SPEECH, arguments[1].casefold(), vas.controller.snapshot().session_id, **flags)
        IPrint(message, visible=visible)
        return message
    if len(arguments) == 2 and arguments[0] == 'confirm':
        message = voice_actions.assistant.handle('confirm', SPEECH.take, vas.controller.snapshot().session_id,
                                                 process, preview_id=arguments[1])
        IPrint(message, visible=visible)
        return message
    if len(arguments) == 1 and arguments[0] in {'actions', 'suggest', 'canary', 'whisper', 'confirm', 'review', 'cancel', 'models'}:
        message = voice_actions.assistant.handle(arguments[0], SPEECH.take,
                                                  vas.controller.snapshot().session_id, process)
        IPrint(message, visible=visible)
        return message
    if arguments and arguments[0].casefold() == 'transcribe':
        from mariana.terminal_io import current_session
        from mariana.transcription import parse_request, transcribe

        request = parse_request(arguments[1:])
        if request.send_audio and _WEB_SESSION_GATE.locked():
            raise ValueError('Run Deepgram transcription directly in Mariana to consent to sending audio.')
        snapshot = vas.controller.snapshot()
        media = snapshot.media
        if not media or media.source != MediaSource.LOCAL or media.capabilities.live:
            raise ValueError('Load a local audio or video recording first.')
        _ensure_media_playable(media)
        session = current_session()
        cancelled = session.cancelled.is_set if session is not None else lambda: False
        path, draft = transcribe(
            media.original_uri, request, ffmpeg=MEDIA_TOOLS.get('ffmpeg bin'),
            temporary=RUNTIME_PATHS.temporary, cancelled=cancelled,
        )
        languages = ', '.join(draft['languages']) or 'unknown language'
        message = f'Transcript draft saved to {path} · {languages} · {len(draft["segments"])} cues · Review required.'
        IPrint(message, visible=visible)
        return message
    if [v.casefold() for v in arguments] == ['live']:
        from mariana.terminal_io import current_session

        if not visible or (current_session() is None and not sys.stdin.isatty()) or _WEB_SESSION_GATE.locked():
            raise ValueError('Use speech text here. Open speech live in the interactive terminal.')
        return show_live(SPEECH.take, SETTINGS.get('appearance', {}))
    message = SPEECH.command(arguments)
    IPrint(message, visible=visible)
    return message


def _open_social_composer(snapshot):
    from urllib.parse import quote
    page = RUNTIME_PATHS.resources / 'web/player/share-link.html'
    if not page.is_file():
        page = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'web/player/share-link.html'
    if not page.is_file():
        raise ValueError('The public link composer is missing from this installation.')
    try:
        url = CLIPS.link(snapshot)
    except ValueError:
        url = ''
    location = page.resolve().as_uri() + ('#' + quote(url, safe='') if url else '')
    if not webbrowser.open(location):
        raise ValueError('Could not open the sharing page in your default browser.')
    return 'Public link composer opened in your browser.'


def clip_command(arguments):
    snapshot = vas.controller.snapshot()
    if snapshot.media and _is_media_blocked(snapshot.media) and arguments[:1] not in (['help'], ['?']):
        raise ValueError('Clipping is disabled for blocked media.')
    if [arg.casefold() for arg in arguments] == ['social']:
        result = _open_social_composer(snapshot)
        IPrint(result, visible=visible)
        return result
    result = CLIPS.command(arguments, snapshot, RUNTIME_PATHS.state('clips'), MEDIA_TOOLS.get('ffmpeg bin'))
    IPrint(result, visible=visible)
    return result


def help_command(arguments):
    """Display the command map, optionally narrowed to one documented category."""
    topic = ' '.join(arguments).casefold().strip() if arguments else None
    if topic == 'fx':
        return IPrint(FX.command(['help']), visible=visible)
    if topic == 'soundbank':
        return soundbank_command(['help'])
    if topic == 'profile':
        return profile_command(['help'])
    if topic == 'accounts':
        return accounts_command(['help'])
    if topic == 'artist':
        artist_command(['help'])
        return tuple(row for row in HELP_GROUPS if row[0] == 'Artists')
    if topic == 'tone':
        return tone_command(['help'])
    if topic == 'speech':
        return speech_command(['help'])
    if topic == 'dj':
        return dj_command(['help'])
    if topic == 'explore':
        return IPrint(EXPLORER.command(['help']), visible=visible)
    if topic == 'live':
        return IPrint(LIVE_ROOMS.command(['help']), visible=visible)
    if topic == 'duck':
        return IPrint(vas.controller.mic_duck.command(['help']), visible=visible)
    if topic == 'clip':
        return clip_command(['help'])
    if topic == 'region':
        return region_command(['help'])
    rows = HELP_GROUPS
    if topic and topic not in {'all', 'full'}:
        aliased_topic = HELP_TOPIC_ALIASES.get(topic, topic)
        exact_rows = tuple(row for row in HELP_GROUPS if row[0].casefold() == aliased_topic.casefold())
        rows = exact_rows or tuple(row for row in HELP_GROUPS if row[0].casefold().startswith(aliased_topic))
        if not rows:
            raise ValueError(f'Unknown help topic: {topic}')
    IPrint(tbl(rows, headers=('Commands', 'Common forms'), tablefmt='plain'), visible=visible)
    if len(rows) == 1:
        examples = ', '.join(HELP_EXAMPLES.get(rows[0][0], ()))
        if examples:
            IPrint(f'Examples: {examples}', visible=visible)
    IPrint("Use 'help <topic>' to narrow this list; help.md and README.md document every command family.", visible=visible)
    return rows


_TONE_SESSION = None


def _play_soundbank_audio(data, title, duration, provenance):
    global _TONE_SESSION
    if _TONE_SESSION is None:
        _TONE_SESSION = tempfile.TemporaryDirectory(prefix='tones-', dir=RUNTIME_PATHS.temporary,
                                                   ignore_cleanup_errors=True)
    with tempfile.NamedTemporaryFile(dir=_TONE_SESSION.name, suffix='.wav', delete=False) as output:
        output.write(data)
        path = output.name
    media = MediaRef(MediaSource.LOCAL, path, title=title, duration=duration,
                     provenance=provenance, capabilities=MediaCapabilities(
                         finite=True, live=False, seekable=True, fingerprintable=False,
                         downloadable=False, metadata_available=True))
    play_local_default_player(path, _songindex=None, media=media, ephemeral=True)
    return media


def _studio_sample_command(arguments):
    from mariana.studio_samples import SAMPLE_HELP, StudioSamples

    action, *values = arguments or ['help']
    bank = StudioSamples(RUNTIME_PATHS.state('data', 'studio-samples.db'))
    if action == 'help' and not values:
        result = SAMPLE_HELP
    elif action == 'add' and len(values) >= 3:
        kind, name, filename, *tags = values
        sample = bank.add(Path(filename).expanduser(), name, kind, tags)
        result = f'Added {sample.name} · {sample.kind} · {sample.id}'
    elif action == 'list' and len(values) <= 1:
        samples = bank.find(*values)
        result = tbl(
            [(s.id, s.kind, s.name, f'{s.duration:.2f}s', ', '.join(s.tags)) for s in samples],
            headers=('ID', 'Kind', 'Name', 'Duration', 'Tags'), tablefmt='plain',
        ) if samples else 'No studio samples found.'
    elif action == 'play' and len(values) == 1:
        sample, data = bank.get(values[0])
        return _play_soundbank_audio(data, sample.name, sample.duration, 'studio-sample')
    elif action == 'export' and values:
        destination = Path(values[0]).expanduser()
        count = bank.export_pack(destination, values[1:])
        result = f'Saved {count} samples to {destination}'
    elif action == 'import' and len(values) == 1:
        count = bank.import_pack(Path(values[0]).expanduser())
        result = f'Imported studio pack · {count} samples available'
    else:
        raise ValueError(SAMPLE_HELP)
    IPrint(result, visible=visible)
    return result


def soundbank_command(arguments):
    from mariana import wavetables
    action, *values = arguments or ['help']
    if action == 'sample':
        return _studio_sample_command(values)
    elif action == 'help' and not values:
        result = wavetables.HELP + ' · soundbank sample help'
    elif action == 'list' and len(values) <= 1:
        result = ' · '.join(wavetables.names(*values))
    elif action == 'export-all' and len(values) == 1:
        destination = Path(values[0]).expanduser()
        wavetables.export_bank(destination)
        result = f'Saved 64 wavetables to {destination}'
    elif action == 'export' and len(values) == 2:
        data = wavetables.table_wav(values[0])
        destination = Path(values[1]).expanduser()
        with destination.open('xb') as output:
            output.write(data)
        result = f'Saved {values[0]} to {destination}'
    elif action == 'play' and 1 <= len(values) <= 2:
        table = values[0]
        hz = float(values[1]) if len(values) == 2 else 220.0
        return _play_soundbank_audio(wavetables.preview_wav(table, hz), f'{table} · {hz:g} Hz', 2.0, 'tone-generator')
    else:
        raise ValueError(wavetables.HELP)
    IPrint(result, visible=visible)
    return result


def tone_command(arguments):
    """Render a local preview and play it through Mariana's existing transport."""
    global _TONE_SESSION
    if not arguments or (len(arguments) == 1 and arguments[0].casefold() in {'help', '--help', '-h'}):
        IPrint(TONE_HELP, visible=visible)
        return None
    family = arguments[0].casefold()
    if family == 'keys':
        if len(arguments) > 2:
            raise ValueError('Usage: tone keys [voice]')
        device = vas.controller.active_output_device
        message = tone_keys.open_keys(arguments[1] if len(arguments) == 2 else 'felt-keys',
                                      getattr(device, 'index', None))
        IPrint(message, visible=visible)
        return message
    if family in tone_procedures.FAMILIES:
        tone = tone_procedures.command(arguments, RUNTIME_PATHS.state('tone-procedures.sqlite3'))
        if isinstance(tone, str):
            IPrint(tone, visible=visible)
            return tone
    else:
        tone = parse_tone(arguments)
    if _TONE_SESSION is None:
        _TONE_SESSION = tempfile.TemporaryDirectory(
            prefix='tones-', dir=RUNTIME_PATHS.temporary, ignore_cleanup_errors=True,
        )
    path = render_tone(tone, Path(_TONE_SESSION.name))
    media = MediaRef(
        MediaSource.LOCAL, str(path), title=tone.title, duration=tone.seconds,
        provenance='tone-generator',
        capabilities=MediaCapabilities(
            finite=True, live=False, seekable=True, fingerprintable=False,
            downloadable=False, metadata_available=True,
        ),
    )
    IPrint(f'{tone.title} ({tone.seconds:g} s, {tone.level:g}%)', visible=visible)
    play_local_default_player(str(path), _songindex=None, media=media, ephemeral=True)
    return media


def _emit_strudel_projects(*, open_requested=False, selected_id=None):
    projection = STRUDEL_PROJECTS.projection(
        open_requested=open_requested,
        selected_id=selected_id,
    )
    DESKTOP_CONTROL.emit('strudel', projection)
    return projection


def _emit_startup_strudel_projects():
    try:
        return _emit_strudel_projects()
    except StrudelProjectError as error:
        IPrint(f"[WARNING: Pattern projects were not loaded: {error}]", visible=False)
        projection = {
            "schema_version": 1,
            "open_requested": False,
            "selected_id": None,
            "projects": [],
            "limits": {
                "max_projects": STRUDEL_MAX_PROJECTS,
                "max_code_bytes": STRUDEL_MAX_CODE_BYTES,
                "max_preview_seconds": STRUDEL_MAX_PREVIEW_SECONDS,
            },
        }
        DESKTOP_CONTROL.emit("strudel", projection)
        return projection


def strudel_command(arguments):
    """Manage local composition projects and request previews from the desktop renderer."""
    operation = arguments[0].casefold() if arguments else 'open'
    if (operation in {'open', 'editor'} and len(arguments) == 1) or not arguments:
        if not getattr(DESKTOP_CONTROL, 'enabled', False):
            raise StrudelProjectError('The Strudel editor is available in the Mariana desktop application')
        _emit_strudel_projects(open_requested=True)
        IPrint('Opening the Strudel project editor.', visible=visible)
        return None
    if operation in {'list', 'ls'} and len(arguments) == 1:
        projects = STRUDEL_PROJECTS.list()
        rows = [
            (project.name, project.project_id[:8], project.revision, project.preview_seconds, time.ctime(project.updated_at))
            for project in projects
        ]
        IPrint(
            tbl(rows, headers=('Project', 'ID', 'Revision', 'Preview seconds', 'Updated'), tablefmt='plain')
            if rows else '(no Strudel projects)',
            visible=visible,
        )
        return projects
    if operation == 'new' and len(arguments) >= 2:
        project = STRUDEL_PROJECTS.create(' '.join(arguments[1:]))
        _emit_strudel_projects(open_requested=bool(getattr(DESKTOP_CONTROL, 'enabled', False)), selected_id=project.project_id)
        IPrint(f'Created Strudel project: {project.name} ({project.project_id[:8]})', visible=visible)
        return project
    if operation == 'render' and len(arguments) == 3:
        project = STRUDEL_PROJECTS.get(arguments[1])
        render_portable(project, Path(arguments[2]).expanduser())
        IPrint(f'Rendered {project.name} revision {project.revision} to {arguments[2]}.', visible=visible)
        return project
    if operation == 'export' and len(arguments) == 3:
        project = STRUDEL_PROJECTS.export_source(arguments[1], Path(arguments[2]).expanduser())
        IPrint(f'Exported {project.name} revision {project.revision} to {arguments[2]}.', visible=visible)
        return project
    if operation == 'import' and len(arguments) in (4, 5):
        try:
            revision = int(arguments[2])
            preview = int(arguments[4]) if len(arguments) == 5 else None
        except ValueError as error:
            raise StrudelProjectError('Revision and preview seconds must be whole numbers') from error
        project = STRUDEL_PROJECTS.import_source(arguments[1], revision, Path(arguments[3]).expanduser(), preview)
        _emit_strudel_projects(selected_id=project.project_id)
        IPrint(f'Saved {project.name} revision {project.revision} ({project.preview_seconds}s preview).', visible=visible)
        return project
    if operation in {'show', 'play'} and len(arguments) >= 2:
        project = STRUDEL_PROJECTS.get(' '.join(arguments[1:]))
        if operation == 'show':
            IPrint(
                f'Project: {project.name}\nID: {project.project_id}\nRevision: {project.revision}\n'
                f'Preview: {project.preview_seconds} seconds\n\n{project.code}',
                visible=visible,
            )
        elif not getattr(DESKTOP_CONTROL, 'enabled', False):
            raise StrudelProjectError('Strudel previews are rendered by the Mariana desktop application')
        else:
            _emit_strudel_projects(open_requested=True, selected_id=project.project_id)
            DESKTOP_CONTROL.emit('strudel-render-requested', {'project_id': project.project_id})
            IPrint(f'Rendering Strudel preview: {project.name}', visible=visible)
        return project
    if operation == 'delete' and len(arguments) >= 2:
        yes, values = _confirmation_bypass(arguments[1:], preserve_single_bare=True)
        if not values:
            raise StrudelProjectError('Usage: strudel delete <project-id-or-name> [y|yes|--yes]')
        project = STRUDEL_PROJECTS.get(' '.join(values))
        if not _confirm_action(f'Delete Strudel project "{project.name}"?', assume_yes=yes):
            IPrint('Strudel project deletion cancelled', visible=visible)
            return None
        deleted = STRUDEL_PROJECTS.delete(project.project_id, project.revision)
        _emit_strudel_projects()
        IPrint(f'Deleted Strudel project: {deleted.name}', visible=visible)
        return deleted
    raise StrudelProjectError(
        'Usage: strudel open|list|new <name>|show <project>|export <project> <file>|'
        'import <project> <revision> <file> [preview-seconds]|render <project> <new.wav>|play <project>|delete <project> [--yes]'
    )


def _strudel_preview_path(artifact_name):
    if not isinstance(artifact_name, str) or not re.fullmatch(r'[0-9a-f]{32}-[0-9a-f]{64}\.wav', artifact_name):
        raise StrudelProjectError('Rendered preview identity is invalid')
    root = (RUNTIME_PATHS.temporary / 'strudel').resolve()
    path = (root / artifact_name).resolve()
    if path.parent != root or not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise StrudelProjectError('Rendered preview is unavailable or oversized')
    return path


def _play_strudel_preview(payload):
    if set(payload) != {'project_id', 'revision', 'artifact_name'}:
        raise StrudelProjectError('Rendered preview request is invalid')
    project_id = payload.get('project_id')
    revision = payload.get('revision')
    if not isinstance(project_id, str) or type(revision) is not int:
        raise StrudelProjectError('Rendered preview request is invalid')
    project = STRUDEL_PROJECTS.get(project_id)
    if project.revision != revision:
        raise StrudelProjectError('Project changed; render the saved revision again')
    path = _strudel_preview_path(payload.get('artifact_name'))
    try:
        import wave

        with wave.open(str(path), 'rb') as stream:
            channels = stream.getnchannels()
            sample_width = stream.getsampwidth()
            sample_rate = stream.getframerate()
            frames = stream.getnframes()
            compression = stream.getcomptype()
    except (OSError, EOFError, wave.Error) as error:
        raise StrudelProjectError('Rendered preview is not a valid WAV file') from error
    expected_frames = project.preview_seconds * 48_000
    if (
        channels != 2
        or sample_width != 2
        or sample_rate != 48_000
        or compression != 'NONE'
        or frames <= 0
        or abs(frames - expected_frames) > 48_000
    ):
        raise StrudelProjectError('Rendered preview audio does not match the requested project settings')
    import hashlib

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if not path.name.endswith(f'-{digest}.wav'):
        raise StrudelProjectError('Rendered preview failed its integrity check')
    stable_id = hashlib.sha256(
        f'strudel\0{project.project_id}\0{project.revision}\0{digest}'.encode()
    ).hexdigest()[:24]
    duration = frames / sample_rate
    media = MediaRef(
        MediaSource.LOCAL,
        str(path),
        title=project.name,
        duration=duration,
        stable_id=stable_id,
        provenance='strudel-render',
        capabilities=MediaCapabilities(
            finite=True,
            live=False,
            seekable=True,
            fingerprintable=False,
            downloadable=False,
            metadata_available=True,
        ),
    )
    try:
        play_local_default_player(str(path), _songindex=None, media=media, ephemeral=True, verified_duration=duration)
    except MediaFailure as error:
        raise StrudelProjectError(f'Strudel preview playback failed ({error.code.value}): {error}') from error
    return project

def autoplay_command(arguments):
    global AUTOPLAY_ENABLED
    operation = arguments[0].casefold() if arguments else 'status'
    if operation == 'status':
        IPrint(f'Auto-next: {"on" if AUTOPLAY_ENABLED else "off"} (queue/library order)', visible=visible)
        return AUTOPLAY_ENABLED
    if operation not in {'on', 'off'} or len(arguments) != 1:
        raise ValueError('Usage: autoplay|autonext [on|off|status]')
    previous = AUTOPLAY_ENABLED
    AUTOPLAY_ENABLED = operation == 'on'
    playback_settings = SETTINGS.setdefault('playback', {})
    playback_settings['autoplay'] = AUTOPLAY_ENABLED
    try:
        save_user_settings(SETTINGS, RUNTIME_PATHS.settings)
    except Exception:
        AUTOPLAY_ENABLED = previous
        playback_settings['autoplay'] = previous
        raise
    if not AUTOPLAY_ENABLED:
        vas.controller.clear_prefetch()
    elif not previous:
        _refresh_crossfade_prefetch()
    IPrint(f'Auto-next {operation}', visible=visible)
    return AUTOPLAY_ENABLED


_FOCUS_MONITOR_LOCK = threading.Lock()
_FOCUS_MONITOR_THREAD = None
_FOCUS_RECOVERY_LOCK = threading.Lock()
_FOCUS_RECOVERY_THREAD = None


def _schedule_focus_recovery():
    """Stop output and notify the desktop outside the saved-state lock."""
    global _FOCUS_RECOVERY_THREAD
    with _FOCUS_RECOVERY_LOCK:
        if _FOCUS_RECOVERY_THREAD is not None and _FOCUS_RECOVERY_THREAD.is_alive():
            return _FOCUS_RECOVERY_THREAD

        def worker():
            try:
                DESKTOP_CONTROL.emit('focus-recovery', FOCUS_MODE.recovery_status())
            finally:
                try:
                    vas.supervisor.stop()
                except Exception:
                    # No retry here may initialize a new output stream.
                    playback_diagnostics.record(2, 'focus.recovery_stop_failed')

        try:
            thread = threading.Thread(
                target=worker, name='mariana-focus-recovery', daemon=True,
            )
            thread.start()
        except RuntimeError:
            # The service invokes this callback after releasing its state lock.
            # Thread exhaustion must not leave playback running behind the gate.
            # Never expose an unstarted thread to bounded shutdown joining.
            _FOCUS_RECOVERY_THREAD = None
        else:
            _FOCUS_RECOVERY_THREAD = thread
            return thread
    worker()
    return None


def _close_focus_recovery():
    thread = _FOCUS_RECOVERY_THREAD
    if thread is not None and thread is not threading.current_thread():
        thread.join(timeout=2)

def _focus_status_text(status):
    if status.get('recovery_required'):
        return status['recovery_message']
    state = 'active' if status['active'] else 'off'
    prerequisites = (
        f"passcode={'ready' if status['passcode_set'] else 'missing'}, "
        f"phone devices={len(status['paired_devices'])}, "
        f"Firebase={'ready' if status['firebase_configured'] else 'not configured'}, "
        f"focus media={status['approved_media_count']}"
    )
    return f'Focus mode: {state}; {prerequisites}'


def _start_focus_unlock_monitor():
    """Poll phone approval off the command handler and publish the final transition."""
    global _FOCUS_MONITOR_THREAD
    with _FOCUS_MONITOR_LOCK:
        if _FOCUS_MONITOR_THREAD is not None and _FOCUS_MONITOR_THREAD.is_alive():
            return _FOCUS_MONITOR_THREAD

        def worker():
            previous_countdown = None
            while FOCUS_MODE.state.active:
                try:
                    disabled = FOCUS_MODE.poll_unlock()
                    status = FOCUS_MODE.status()
                except FocusModeError:
                    if FOCUS_MODE.state.unlock_stage is None:
                        return
                    time.sleep(2)
                    continue
                countdown = status.get('countdown_seconds')
                if status.get('unlock_stage') == 'countdown' and countdown != previous_countdown:
                    DESKTOP_CONTROL.emit('desktop-notice', {
                        'message': f'Focus mode will turn off in {countdown}…',
                    })
                    previous_countdown = countdown
                if disabled:
                    DESKTOP_CONTROL.emit('desktop-notice', {'message': 'Focus mode OFF'})
                    IPrint('Focus mode OFF', visible=visible)
                    return
                time.sleep(0.5 if status.get('unlock_stage') == 'countdown' else 2)

        _FOCUS_MONITOR_THREAD = threading.Thread(
            target=worker,
            name='mariana-focus-unlock',
            daemon=True,
        )
        _FOCUS_MONITOR_THREAD.start()
        return _FOCUS_MONITOR_THREAD

def focus_command(arguments):
    """Configure and operate the fail-closed, paired-phone focus gate."""
    operation = arguments[0].casefold() if arguments else 'status'
    if operation == 'recover' and len(arguments) == 1:
        try:
            state = FOCUS_MODE.recover_saved_state()
        finally:
            DESKTOP_CONTROL.emit('focus-recovery', FOCUS_MODE.recovery_status())
        IPrint('Saved active Focus Mode restored. Normal passcode and phone verification are still required to unlock.',
               visible=visible)
        return state
    if FOCUS_MODE.recovery_required and operation not in {'status', 'devices', 'media'}:
        raise FocusModeError(_focus_status_text(FOCUS_MODE.status()))
    if (operation == 'status' and len(arguments) == 1) or not arguments:
        status = FOCUS_MODE.status()
        IPrint(_focus_status_text(status), visible=visible)
        if status.get('unlock_stage'):
            IPrint(f'Unlock stage: {status["unlock_stage"]}', visible=visible)
        return status
    if operation == 'setup' and len(arguments) == 1:
        passcode = getpass('Create focus-mode passcode: ')
        confirmation = getpass('Confirm focus-mode passcode: ')
        FOCUS_MODE.setup_passcode(passcode, confirmation)
        IPrint('Focus passcode stored in the operating-system keychain.', visible=visible)
        return FOCUS_MODE.status()
    if operation == 'pair':
        subcommand = arguments[1].casefold() if len(arguments) > 1 else 'begin'
        if subcommand == 'begin' and len(arguments) <= 2:
            invitation = FOCUS_MODE.begin_pairing()
            IPrint(
                f'Open the configured Mariana phone companion and enter: {invitation["code"]}\n'
                'The invitation expires in five minutes. Run "focus pair status" after approval.',
                visible=visible,
            )
            return invitation
        if subcommand == 'status' and len(arguments) == 2:
            device = FOCUS_MODE.refresh_pairing()
            IPrint(
                f'Paired phone: {device.label}' if device else 'Phone approval is still pending.',
                visible=visible,
            )
            return device
        raise FocusModeError('Usage: focus pair [begin|status]')
    if operation == 'devices':
        status = FOCUS_MODE.status()
        rows = [(item['label'], item['device_id']) for item in status['paired_devices']]
        IPrint(tbl(rows, headers=('Phone', 'Device ID'), tablefmt='plain') if rows else 'No phones are paired.',
               visible=visible)
        return status['paired_devices']
    if operation == 'revoke' and len(arguments) == 2:
        removed = FOCUS_MODE.revoke_device(arguments[1])
        IPrint('Paired phone revoked.' if removed else 'That phone was not paired.', visible=visible)
        return removed
    if operation == 'media' and len(arguments) == 1:
        rows = [(index, media_id) for index, media_id in enumerate(FOCUS_MODE.approved_youtube_ids, 1)]
        IPrint(tbl(rows, headers=('#', 'Approved YouTube ID'), tablefmt='plain')
               if rows else 'No focus media is configured.', visible=visible)
        return FOCUS_MODE.approved_youtube_ids
    if operation == 'on':
        yes, values = _confirmation_bypass(arguments[1:], preserve_single_bare=True)
        if len(values) > 1:
            raise FocusModeError('Usage: focus on [YOUTUBE_ID] [--yes]')
        if not _confirm_action(
            'Enable focus mode? Turning it off requires the passcode and paired phone handshake.',
            assume_yes=yes,
        ):
            IPrint('Focus mode activation cancelled.', visible=visible)
            return None
        activation = FOCUS_MODE.activate(media_id=values[0] if values else None)
        selected = activation.media_id
        media_url = f'https://www.youtube.com/watch?v={selected}'
        media = MediaRef(
            MediaSource.YOUTUBE,
            media_url,
            resolver_data={'youtube_id': selected},
            provenance='focus-mode',
        )
        try:
            _close_dj()
            play_vas_media(media_url, media_type='video', media_ref=media)
        except Exception:
            FOCUS_MODE.rollback_activation(activation)
            raise
        else:
            FOCUS_MODE.confirm_activation(activation)
        IPrint('Focus mode ON. Media switching and discovery are locked.', visible=visible)
        return FOCUS_MODE.status()
    if operation == 'off' and len(arguments) == 1:
        request_id = FOCUS_MODE.begin_unlock(getpass('Focus-mode passcode: '))
        IPrint(
            f'Unlock request {request_id} sent. Complete human verification on the paired phone, '
            'then run "focus verify" with the code shown there.',
            visible=visible,
        )
        return request_id
    if operation == 'verify' and len(arguments) == 1:
        desktop_code = FOCUS_MODE.submit_phone_code(getpass('Code shown on paired phone: '))
        message = f'Enter this code on the paired phone: {desktop_code}'
        if getattr(DESKTOP_CONTROL, 'enabled', False):
            DESKTOP_CONTROL.emit('desktop-notice', {'message': message, 'focus_code': desktop_code})
        else:
            IPrint(message, visible=visible)
        _start_focus_unlock_monitor()
        return desktop_code
    if operation == 'cancel' and len(arguments) == 1:
        FOCUS_MODE.cancel_pending_unlock()
        IPrint('Pending focus unlock cancelled; focus mode remains active.', visible=visible)
        return FOCUS_MODE.status()
    raise FocusModeError(
        'Usage: focus [status|setup|pair [begin|status]|devices|revoke DEVICE_ID|media|'
        'on [YOUTUBE_ID] [--yes]|off|verify|cancel|recover]'
    )

def discord_command(arguments):
    if not arguments or arguments[0].casefold() != 'presence':
        raise ValueError('Usage: discord presence off|app|track|session|status|refresh')
    operation = arguments[1].casefold() if len(arguments) == 2 else None
    if operation is None or len(arguments) != 2:
        raise ValueError('Usage: discord presence off|app|track|session|status|refresh')
    if operation == 'status':
        status = DISCORD_PRESENCE.status()
        detail = f'; {status.failure_code.value}: {status.message}' if status.failure_code else ''
        IPrint(
            f'Discord presence: mode={PRESENCE.mode.value}; local RPC={status.state.value}{detail}',
            visible=visible,
        )
        return status
    if operation == 'refresh':
        if PRESENCE.mode == PresencePrivacyMode.OFF:
            IPrint('Discord presence is off; choose app, track, or session first.', visible=visible)
            return DISCORD_PRESENCE.status()
        PRESENCE.start()
        PRESENCE.refresh()
        IPrint('Discord Rich Presence refresh requested.', visible=visible)
        return DISCORD_PRESENCE.status()
    try:
        selected = PresencePrivacyMode(operation)
    except ValueError as error:
        raise ValueError('Usage: discord presence off|app|track|session|status|refresh') from error

    presence_settings = SETTINGS.setdefault('integrations', {}).setdefault('discord', {}).setdefault('presence', {})
    previous = presence_settings.get('mode', 'off')
    presence_settings['mode'] = selected.value
    try:
        save_user_settings(SETTINGS, RUNTIME_PATHS.settings)
    except Exception:
        presence_settings['mode'] = previous
        raise
    if selected != PresencePrivacyMode.OFF:
        PRESENCE.start()
    PRESENCE.set_mode(selected)
    status = DISCORD_PRESENCE.status()
    message = f'Discord presence mode set to {selected.value}.'
    if selected != PresencePrivacyMode.OFF and status.failure_code == DiscordPresenceFailureCode.NOT_CONFIGURED:
        message += f' {status.message}'
    IPrint(message, visible=visible)
    return selected


def _persist_homepage_configuration(
    *,
    show_on_startup: bool | None = None,
    online_enabled: bool | None = None,
):
    """Persist independent homepage settings and update the live service atomically."""
    if show_on_startup is not None and type(show_on_startup) is not bool:
        raise ValueError('Homepage startup setting must be true or false')
    if online_enabled is not None and type(online_enabled) is not bool:
        raise ValueError('Homepage online setting must be true or false')
    with _SETTINGS_WRITE_LOCK:
        previous_present = 'homepage' in SETTINGS
        previous_section = SETTINGS.get('homepage')
        section = dict(previous_section) if isinstance(previous_section, dict) else {}
        SETTINGS['homepage'] = section
        if show_on_startup is not None:
            section['show on startup'] = show_on_startup
        if online_enabled is not None:
            section['online content'] = online_enabled
        try:
            save_user_settings(SETTINGS, RUNTIME_PATHS.settings)
        except Exception:
            if previous_present:
                SETTINGS['homepage'] = previous_section
            else:
                SETTINGS.pop('homepage', None)
            previous = _configured_homepage(SETTINGS)
            HOMEPAGE.configure(
                show_on_startup=previous.show_on_startup,
                online_enabled=previous.online_enabled,
            )
            raise
        projection = HOMEPAGE.configure(
            show_on_startup=show_on_startup,
            online_enabled=online_enabled,
        )
        if online_enabled:
            HOMEPAGE.refresh_async()
        return projection


def _profile_result(arguments):
    from mariana.listener_profiles import ListenerProfiles
    if RUNTIME_PATHS.workspace_id is not None:
        if arguments in ([], ['list'], ['current']):
            return f'Current workspace: {RUNTIME_PATHS.workspace_name}'
        raise ValueError('Manage listener profiles by launching Mariana outside a named workspace.')
    registry = ListenerProfiles(RUNTIME_PATHS.profile_root or RUNTIME_PATHS.data)
    return registry.command(arguments, RUNTIME_PATHS.profile_id)


def profile_command(arguments):
    IPrint(_profile_result(arguments), visible=visible)


def accounts_command(arguments):
    if arguments[:1] == ['setup']:
        from mariana.connection_setup import setup
        IPrint(setup(arguments[1:], DATABASE, process), visible=visible)
        return
    from mariana.connections import command
    IPrint(command(arguments, DATABASE), visible=visible)


def artist_command(arguments):
    for line in run_artist_command(arguments, DATABASE, IDENTITY.musicbrainz):
        IPrint(line, visible=visible)
    if arguments and arguments[0].casefold() in {'follow', 'unfollow'}:
        HOMEPAGE.refresh_async()
        _emit_discovery_event('homepage', HOMEPAGE.snapshot())


def _print_homepage(projection):
    state = projection['state']
    IPrint(
        f'Mariana Home | startup={"on" if projection["show_on_startup"] else "off"} | '
        f'online={"on" if projection["online_enabled"] else "off"} | {state}',
        visible=visible,
    )
    if projection.get('safe_message'):
        IPrint(projection['safe_message'], visible=visible)
    for section in projection['sections']:
        IPrint(f'\n{section["title"]}', visible=visible)
        if not section['items']:
            IPrint('  Nothing to show yet.', visible=visible)
            continue
        rows = [
            (
                item['title'],
                item['source'],
                item.get('published_at') or '',
            )
            for item in section['items']
        ]
        IPrint(tbl(rows, headers=('Title', 'Source', 'Published'), tablefmt='plain'), visible=visible)
        for item in section['items']:
            if item.get('summary'):
                IPrint(f'  {item["title"]}: {item["summary"]}', visible=visible)
            if item.get('link'):
                IPrint(f'  Original: {item["link"]}', visible=visible)


def _print_home_summary(projection, *, startup=False):
    from textwrap import shorten

    if startup:
        IPrint('Home · type home to open', visible=visible)
        return
    online = 'on' if projection['online_enabled'] else 'off'
    IPrint(f'Home · Online discovery {online}', visible=visible)
    sections = [section for section in projection['sections'] if section['items']]
    for section in sections[:4]:
        item = section['items'][0]
        remaining = len(section['items']) - 1
        count = f' (+{remaining})' if remaining else ''
        IPrint(shorten(f'  {section["title"]}: {item["title"]}', width=76 - len(count)) + count, visible=visible)
    if SCHEDULE.enabled():
        IPrint('Your mixes · recommend daily · recommend weekly · recommend trending', visible=visible)
    IPrint('home full · all entries    home status · settings', visible=visible)


def _search_entertainment_catalogue(arguments, limit=None):
    """List only bundled sources. Browsing never starts playback or requests a feed."""
    entries = search_catalogue(arguments)
    if limit is not None:
        entries = entries[:limit]
    if not entries:
        IPrint('No bundled programmes or stations matched.', visible=visible)
        return []
    IPrint(tbl([(entry.id, entry.title, entry.publisher, entry.language, entry.category)
                for entry in entries], headers=('ID', 'Title', 'Provider', 'Language', 'Category'),
               tablefmt='plain'), visible=visible)
    IPrint('Use home details <ID> for source information and playback commands.', visible=visible)
    return entries


def home_command(arguments):
    """Show/configure the local-first homepage without conflating network consent."""
    normalized = [value.casefold() for value in arguments]
    if not normalized:
        projection = HOMEPAGE.snapshot()
        DESKTOP_CONTROL.emit('homepage', {**projection, 'open_requested': True})
        _print_home_summary(projection)
        return projection
    if normalized[0] == 'search':
        return _search_entertainment_catalogue(arguments[1:])
    if normalized[0] == 'details':
        if len(normalized) != 2:
            raise ValueError('Usage: home details <ID>')
        details = catalogue_details(normalized[1])
        IPrint(json.dumps(details, indent=2, ensure_ascii=False), visible=visible)
        return details
    if normalized == ['full']:
        projection = HOMEPAGE.snapshot()
        _print_homepage(projection)
        return projection
    from mariana.terminal_actions import PICKER_COMMANDS, run_release_picker
    if normalized[0] in PICKER_COMMANDS:
        return run_release_picker(
            arguments, HOMEPAGE, DISCOVERY, lambda line: IPrint(line, visible=visible),
            lambda media, intent: _apply_selected_media(media, intent, origin='cli'),
        )
    if normalized[0] == 'sources':
        terms = normalized[1:]
        results = []
        for section in official_destination_sections():
            for item in section['items']:
                searchable = ' '.join([section['title'], item['title'], item['source'], item['summary']]).casefold()
                if all(term in searchable for term in terms):
                    results.append(item)
                    IPrint(f"{item['title']} · {item['summary']} · {item['link']}", visible=visible)
        if not results:
            IPrint('No directory entries matched this search.', visible=visible)
        return results
    if normalized in (['status'], ['current']):
        projection = HOMEPAGE.snapshot()
        IPrint(
            f'Homepage on startup: {"enabled" if projection["show_on_startup"] else "disabled"}; '
            f'online discovery: {"enabled" if projection["online_enabled"] else "disabled"}; '
            f'state: {projection["state"]}',
            visible=visible,
        )
        return projection
    if len(normalized) == 1 and normalized[0] in {'enable', 'disable'}:
        enabled = normalized[0] == 'enable'
        projection = _persist_homepage_configuration(show_on_startup=enabled)
        IPrint(f'Homepage on startup {"enabled" if enabled else "disabled"}.', visible=visible)
        return projection
    if (
        len(normalized) == 2
        and normalized[0] == 'online'
        and normalized[1] in {'enable', 'disable', 'on', 'off'}
    ):
        enabled = normalized[1] in {'enable', 'on'}
        projection = _persist_homepage_configuration(online_enabled=enabled)
        IPrint(f'Online homepage discovery {"enabled" if enabled else "disabled"}.', visible=visible)
        return projection
    if normalized == ['refresh']:
        if not HOMEPAGE.snapshot()['online_enabled']:
            raise ValueError('Online discovery is disabled; use "home online enable" first')
        if not HOMEPAGE.refresh_async():
            raise ValueError('Homepage refresh is unavailable')
        IPrint('Homepage discovery refresh started in the background.', visible=visible)
        return HOMEPAGE.snapshot()
    raise ValueError(
        'Usage: home [full|status|search [query]|details <ID>|sources [query]|picks [query]|pick|choices|versions|play|queue|cancel|'
        'enable|disable|refresh|online enable|online disable]'
    )


def _persist_artwork_configuration(enabled: bool):
    """Persist automatic network-artwork consent, rolling back on write failure."""
    if type(enabled) is not bool:
        raise ValueError('Artwork setting must be true or false')
    with _SETTINGS_WRITE_LOCK:
        previous_present = 'artwork' in SETTINGS
        previous_section = SETTINGS.get('artwork')
        section = dict(previous_section) if isinstance(previous_section, dict) else {}
        previous_enabled = _configured_automatic_artwork(SETTINGS)
        SETTINGS['artwork'] = section
        section['automatic online retrieval'] = enabled
        try:
            save_user_settings(SETTINGS, RUNTIME_PATHS.settings)
        except Exception:
            if previous_present:
                SETTINGS['artwork'] = previous_section
            else:
                SETTINGS.pop('artwork', None)
            ARTWORK.set_automatic_online(previous_enabled)
            raise
        ARTWORK.set_automatic_online(enabled)
        return ARTWORK.projection()


def _show_current_artwork(
    *,
    fetch: bool,
    desktop: bool,
    expected_media_id: str | None = None,
):
    snapshot = vas.controller.snapshot()
    if snapshot.media is None:
        raise ValueError('No media is currently active')
    if expected_media_id is not None and snapshot.media.stable_id != expected_media_id:
        raise ValueError('Current media changed; try again')
    expected_media_id = snapshot.media.stable_id
    projection = ARTWORK.projection()
    if projection.media_id != expected_media_id:
        raise ValueError('Current media changed; try again')
    if fetch and ARTWORK.fetch_current(expected_media_id) is None:
        raise ValueError('Current media has no supported provider artwork to fetch')
    projection = ARTWORK.projection()
    if projection.media_id != expected_media_id:
        raise ValueError('Current media changed; try again')
    current_media = vas.controller.snapshot().media
    if current_media is None or current_media.stable_id != expected_media_id:
        raise ValueError('Current media changed; try again')
    if desktop:
        DESKTOP_CONTROL.emit('artwork', {**projection.to_dict(), 'show_requested': True})
        return projection
    if projection.state == ArtworkState.LOADING:
        projection = ARTWORK.wait_for_idle(timeout=12.0 if fetch else 2.0)
    current_media = vas.controller.snapshot().media
    if projection.media_id != expected_media_id or current_media is None or current_media.stable_id != expected_media_id:
        raise ValueError('Current media changed; try again')
    image = ARTWORK.current_image(projection.cache_key)
    if image is None:
        if projection.state == ArtworkState.LOADING:
            IPrint('Artwork is still loading; run "thumb show" again shortly.', visible=visible)
            return projection
        raise ValueError(projection.unavailable_reason or 'No supported artwork is available')
    current_media = vas.controller.snapshot().media
    current_projection = ARTWORK.projection()
    if (
        current_media is None or current_media.stable_id != expected_media_id
        or current_projection.media_id != expected_media_id
        or current_projection.cache_key != image.cache_key
    ):
        raise ValueError('Current media changed; try again')
    try:
        open_path(image.path)
    except (OSError, PlatformCapabilityError) as error:
        raise ValueError('Artwork viewer is unavailable on this system') from error
    IPrint('Opened current media artwork.', visible=visible)
    return projection


def thumb_command(arguments):
    """Configure and display identity-bound current-media artwork."""
    normalized = [value.casefold() for value in arguments]
    if not normalized or normalized in (['status'], ['current']):
        projection = ARTWORK.projection()
        availability = projection.state.value
        IPrint(
            f'Automatic online artwork: {"enabled" if projection.automatic_online else "disabled"}; '
            f'current artwork: {availability}',
            visible=visible,
        )
        return projection
    if len(normalized) == 1 and normalized[0] in {'enable', 'disable'}:
        enabled = normalized[0] == 'enable'
        projection = _persist_artwork_configuration(enabled)
        IPrint(f'Automatic online artwork {"enabled" if enabled else "disabled"}.', visible=visible)
        return projection
    if normalized == ['show']:
        return _show_current_artwork(
            fetch=False,
            desktop=bool(getattr(DESKTOP_CONTROL, 'enabled', False)),
        )
    if normalized == ['show', '--fetch']:
        return _show_current_artwork(
            fetch=True,
            desktop=bool(getattr(DESKTOP_CONTROL, 'enabled', False)),
        )
    raise ValueError('Usage: thumb [status|enable|disable|show [--fetch]]')


THEME_PRESETS = {key: value['name'] for key, value in THEME_PALETTES.items()}


def _save_theme(arguments):
    # Both callers hold the settings lock until the new palette has been published.
    updated = change_theme(SETTINGS.get('appearance', {}), arguments)
    save_user_settings({**SETTINGS, 'appearance': updated}, RUNTIME_PATHS.settings)
    SETTINGS['appearance'] = updated
    current = active_theme(updated)
    colors = saved_colors(updated, current)
    DESKTOP_CONTROL.emit('theme', {'name': current, **({'colors': colors} if colors else {})})
    return current


def theme_command(arguments):
    operation = arguments[0].casefold() if arguments else 'current'
    with _SETTINGS_WRITE_LOCK:
        appearance = SETTINGS.get('appearance', {})
        current = active_theme(appearance)
        if len(arguments) <= 1 and operation in {'list', 'ls'}:
            IPrint(tbl([(key, value, '*' if key == current else '') for key, value in THEME_PRESETS.items()],
                       headers=('Preset', 'Name', ''), tablefmt='plain'), visible=visible)
            return current
        if len(arguments) <= 1 and operation in {'current', 'status'}:
            IPrint(f'Theme: {current} ({THEME_PRESETS[current]})', visible=visible)
            return current
        if len(arguments) == 1 and operation == 'colors':
            palette = resolved_theme(appearance)
            for group in ('chrome', 'terminal'):
                IPrint(tbl([(f'{group}.{key}', value) for key, value in palette[group].items()],
                           tablefmt='plain'), visible=visible)
            return current
        current = _save_theme(arguments)
    IPrint(f'Theme changed to {THEME_PRESETS[current]}', visible=visible)
    return current


_TUI_GATE = threading.Lock()
_WEB_SESSION_GATE = threading.Lock()


@lru_cache(maxsize=1)
def _cached_local_library_rows(paths, _refresh_interval):
    from mariana.terminal_library import library_rows

    return library_rows(DATABASE, (Path(path).stem for path in paths), paths, include_folder=False)


def _local_library_rows():
    _refresh_scanned_library()
    return _cached_local_library_rows(tuple(_sound_files), int(time.monotonic()) // 5)


def _paired_studio_view(kind):
    """Read only the local service requested by an approved controller."""
    if kind == 'broadcast':
        status = BROADCASTER.snapshot()
        return {'state': status.state.value, 'codec': status.codec, 'bitrate_kbps': status.bitrate_kbps,
                'dropped_blocks': status.dropped_blocks, 'reconnects': status.reconnects}
    if kind == 'sleep':
        return SLEEP_TIMER.status().to_dict()
    if kind == 'crossfade':
        return _crossfade_projection()
    return studio_view.studio_view(kind, FX, STREAM_TIME)


def web_session_command(arguments):
    words = [value.casefold() for value in arguments]
    if words in (['close'], ['stop'], ['status'], ['devices'], ['invite']):
        return IPrint('No web session running. Use web session --public for a new public link.', visible=visible)
    flags = [word for word in words if word.startswith('--')]
    route = [word for word in words if not word.startswith('--')]
    public = '--public' in flags
    trusted = '--trust' in flags
    share_output = '--share-output' in flags
    if (route not in (['session'], ['session', 'flow'], ['session', 'console'])
            or (public and (trusted or share_output))
            or set(flags) - {'--trust', '--share-output', '--public'} or len(flags) != len(set(flags))
            or (share_output and not trusted) or not words or words[0] != 'session'):
        raise ValueError('Use web session [flow|console] [--public | --trust [--share-output]]. '
                         'In the paired terminal, type web help for browser controls.')
    if not visible or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError('Start web session at a visible, interactive Mariana prompt.')
    from mariana.command_values import make_value_provider
    from mariana.programme import Programme
    from mariana.theme_palette import resolved_theme
    from mariana.web_session import serve_session
    from mariana.web_collections import WebCollections
    from mariana.web_home import browser_homepage
    from mariana.web_similarity import browser_similarity
    from mariana.web_transport import apply, playback_fields

    if not _WEB_SESSION_GATE.acquire(blocking=False):
        raise ValueError('A native browser session is already open.')
    outer_busy = COMMAND_BUSY.is_set()

    def dispatch(command, *, native_terminal=False):
        COMMAND_BUSY.set()
        try:
            return process(command, native_terminal=native_terminal)
        finally:
            COMMAND_BUSY.clear()

    def library_path(number):
        rows = _sound_files
        return rows[number - 1] if 0 < number <= len(rows) else None

    def similarity(source, occurrence, mode, limit, key_for_path):
        if source is None:
            snapshot = vas.controller.snapshot()
            media = snapshot.media
            if snapshot.session_id != occurrence or media is None or media.source != MediaSource.LOCAL:
                raise ValueError('Choose an indexed local recording to find similar tracks.')
            source = media.original_uri
        return browser_similarity(DATABASE, source, mode, limit, library_paths=lambda: tuple(_sound_files),
                                  key_for_path=key_for_path)

    def current_cover(key):
        from mariana.artwork import validate_artwork_image, ArtworkValidationError
        media = vas.controller.snapshot().media
        projection = ARTWORK.projection()
        if not media or projection.media_id != media.stable_id or projection.cache_key != key:
            return None
        image = ARTWORK.current_image(key)
        if image is None:
            return None
        try:
            with image.path.open('rb') as source:
                data = source.read(8 * 1024 * 1024 + 1)
            checked = validate_artwork_image(data, image.mime_type)
        except (OSError, ValueError, ArtworkValidationError):
            return None
        active = vas.controller.snapshot().media
        if not active or active.stable_id != media.stable_id or ARTWORK.current_image(key) != image:
            return None
        return data, checked.mime_type

    def stream_page(media_id, offset):
        status = _playback_status_projection()
        if not media_id or media_id != status.media_id:
            raise ValueError("Current recording changed.")
        duration = status.duration_seconds if status.finite and not status.live else None
        width = max(1.0, (duration or 0.0) / 120)
        try:
            data = STREAM_TIME.page(media_id, offset)
            data["capture"] = PLAYBACK_EVENTS.status()["enabled"]
            data["bin_seconds"] = width
            data["bins"] = [
                row for row in PLAYBACK_EVENTS.aggregate(
                    media_id, bin_seconds=width, scaling="log1p", seeks_only=True, flush_pending=False)
                if row["start_seconds"] < duration
            ] if duration else []
            return data
        except SQLiteError as error:
            raise ValueError("Listening time unavailable.") from error

    def project():
        snapshot = vas.controller.snapshot()
        fields = playback_fields(_playback_status_projection(snapshot), snapshot, QUEUE.state())
        fields['listener_target'] = LIVE_ROOMS.listener_target()
        fields['occasion'] = visual_occasion(SETTINGS)
        art = ARTWORK.projection()
        media = snapshot.media
        if media and art.media_id == fields.get('media_id'):
            fields['cover_state'] = getattr(art, 'state', None)
            if art.available:
                fields['cover_key'] = art.cache_key
        fields['audio_downloadable'] = bool(
            media and media.source in {MediaSource.YOUTUBE, MediaSource.URL, MediaSource.PODCAST}
            and fields.get('finite') and not fields.get('live') and media.capabilities.downloadable
        )
        return fields

    def shared_lyrics(*, follow_listener=False, device_timing=None, transit_ms=0):
        snapshot = vas.controller.snapshot()
        if not snapshot.media or _is_media_blocked(snapshot.media):
            return None
        target = LIVE_ROOMS.listener_target() if follow_listener else None
        playing = snapshot.state in {'playing', 'crossfading'}
        view = device_timing or {}
        delay = view.get('lagMs', target['delay'] * 1000) / 1000 if target else 0.
        shift = view.get('trimMs', 0) / 1000
        if playing:
            # Project at estimated arrival. A trim is in song time, the listener delay is in wall time.
            shift += (delay - transit_ms / 1000) * snapshot.playback_rate
        if view.get('precise') is True:
            state = TIMED_LYRICS.projection(delay_seconds=shift, sample=snapshot)
            if 'sampleMs' in state:
                # One contemporaneous position pair. The phone subtracts its trim once
                # and uses either the audible frame or the estimated network delay.
                state['frameClock'] = {
                    'positionMs': state.pop('sampleMs'), 'rate': snapshot.playback_rate if playing else 0.,
                    'room': target.get('timingRoom') if target else None,
                    'headMs': target.get('headMs') if target else None,
                    'delayMs': round(delay * 1000), 'trimMs': view.get('trimMs', 0),
                }
        else:
            state = TIMED_LYRICS.projection(delay_seconds=shift) if shift else TIMED_LYRICS.projection()
        if (target and playing and (target['age'] < delay or view.get('buffering'))
                and state.get('visible') and state.get('state') == 'timed'
                and state.get('media_id') == snapshot.media.stable_id):
            return {'visible': True, 'media_id': snapshot.media.stable_id, 'state': 'syncing',
                    'offset_ms': state.get('offset_ms', 0)}
        return state if state.get('media_id') == snapshot.media.stable_id else None

    def control(intent):
        COMMAND_BUSY.set()
        try:
            return apply(intent, snap=vas.controller.snapshot, dispatch=process, control=_desktop_control_request)
        finally:
            COMMAND_BUSY.clear()

    try:
        if public:
            _offer_public_relay()
        COMMAND_BUSY.clear()
        return serve_session(
            assets=RUNTIME_PATHS.resource('web', 'player'), catalog=serialize_command_catalog(include_compatibility=True),
            studio_view=_paired_studio_view, host_prompt=prompt_text, explore=EXPLORER.page,
            project=project, dispatch=dispatch, open_browser=webbrowser.open, control=control, lyrics_projection=shared_lyrics,
            listener_delay=LIVE_ROOMS.listener_delay, timing_store=DATABASE,
            programme_factory=lambda: Programme(lambda: vas.controller, _listener_rack, MEDIA_TOOLS.get('ffmpeg bin')),
            dispatch_local=lambda command: dispatch(command, native_terminal=True),
            value_provider=make_value_provider(sys.modules[__name__]),
            palette=lambda: resolved_theme(SETTINGS.get('appearance', {})),
            view=route[-1], library_path=library_path, trusted=trusted, share_output=share_output, public=public,
            homepage=lambda share: browser_homepage(HOMEPAGE, share, DISCOVERY),
            home_selection_id=lambda: DISCOVERY.snapshot().get('item_id'),
            homepage_image=HOMEPAGE.cached_image, homepage_media=_home_media, similarity=similarity,
            collections=WebCollections(queue=QUEUE, albums=ALBUMS,
                                       favorites=lambda: PREFERENCES.list(PreferenceState.FAVORITE), radio=RADIO),
            current_cover=current_cover, stream_page=stream_page, history_page=_listening_page, library=_local_library_rows,
            available=lambda: visible and not _SESSION_REPLAY_ACTIVE.is_set()
            and FOCUS_MODE.allows_command(['web', 'session']),
        )
    finally:
        if outer_busy:
            COMMAND_BUSY.set()
        _WEB_SESSION_GATE.release()


def _tui_restriction():
    """Select the permitted direct-launch surface without reading private media state."""
    if _SESSION_REPLAY_ACTIVE.is_set():
        return 'replay'
    if not FOCUS_MODE.allows_command(['tui']):
        return 'recovery' if FOCUS_MODE.recovery_required else 'focus'
    return None if visible else 'hidden'


def _tui_history_rows(mode='history'):
    offset = 0
    while True:
        data = _listening_page(mode, offset)
        for row in data['rows']:
            cmd = 'history play ' + row['key'] if row['playable'] else ''
            yield row['title'], row['detail'], cmd, row['key']
        if not data['more']:
            break
        offset += len(data['rows'])


def tui_command(arguments, *, direct=False):
    if arguments:
        raise ValueError('Usage: tui')
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError('Open Mariana in an interactive terminal to use the player view')
    from mariana.command_values import make_value_provider
    from mariana.terminal_library import library_rows as indexed_rows
    from mariana.terminal_player import run_player
    from mariana.terminal_recovery import TerminalRecoveryWorkspace

    if not direct and not visible:
        return None
    if not _TUI_GATE.acquire(blocking=False):
        raise ValueError('The terminal player is already open. Press Esc to return to the workspace.')
    outer_busy = COMMAND_BUSY.is_set()

    def library_rows():
        _refresh_scanned_library()
        return indexed_rows(DATABASE, _sound_files_names_only, _sound_files)

    def queue_rows():
        return [(_media_display_label(item.media), item.media.artist or item.media.source.value,
                 f'queue jump {index}', item.queue_id)
                for index, item in enumerate(QUEUE.items(), 1)]

    def dispatch(command):
        COMMAND_BUSY.set()
        try:
            return process(command, native_terminal=True)
        finally:
            COMMAND_BUSY.clear()

    try:
        COMMAND_BUSY.clear()
        if not direct and _tui_restriction():
            return None
        startup_notices = tuple(_STARTUP_NOTICES) if direct else ()
        if direct:
            _STARTUP_NOTICES.clear()
        return run_player(
            _playback_status_projection, lambda: SETTINGS.get('appearance', {}), dispatch,
            history_rows=_tui_history_rows, archive_rows=lambda: _tui_history_rows("archive"),
            library_rows=library_rows, queue_rows=queue_rows, direct=direct, startup_notices=startup_notices,
            is_visible=lambda: _tui_restriction() is None,
            value_provider=make_value_provider(sys.modules[__name__]),
            dj_status=lambda: _DJ_SESSION.status() if _DJ_SESSION is not None else None,
            recovery_view=(lambda play: TerminalRecoveryWorkspace(_tui_restriction, play, lambda: visible))
                          if direct else None,
        )
    finally:
        if outer_busy:
            COMMAND_BUSY.set()
        _TUI_GATE.release()


def desktop_command(arguments):
    normalized = [value.casefold() for value in arguments]
    if normalized[:1] == ['open']:
        panels = ('mini', 'queue', 'playlists', 'albums', 'downloads', 'sleep', 'station')
        if len(normalized) != 2 or normalized[1] not in panels:
            raise ValueError('Usage: desktop open ' + '|'.join(panels))
        if not DESKTOP_CONTROL.enabled:
            raise ValueError('Run this command in the Mariana desktop terminal to open a graphical panel.')
        panel = normalized[1]
        if not DESKTOP_CONTROL.emit('desktop-open', {'panel': panel}):
            raise ValueError('The Mariana desktop control channel is unavailable.')
        IPrint(f'Requested the desktop {panel} panel.', visible=visible)
        return panel
    if not normalized or normalized == ['close']:
        operation = 'status'
    elif len(normalized) == 2 and normalized[0] == 'close':
        operation = normalized[1]
    else:
        raise ValueError('Usage: desktop close [tray|quit|status] or desktop open <panel>')
    current = _configured_desktop_close_behavior(SETTINGS)
    if operation in {'status', 'current'}:
        IPrint(f'Desktop close button: {current}', visible=visible)
        return current
    if operation not in {'tray', 'quit'}:
        raise ValueError('Usage: desktop close [tray|quit|status] or desktop open <panel>')
    previous_section = SETTINGS.get('desktop')
    desktop_settings = previous_section if isinstance(previous_section, dict) else {}
    SETTINGS['desktop'] = desktop_settings
    previous = desktop_settings.get('close button')
    desktop_settings['close button'] = operation
    try:
        save_user_settings(SETTINGS, RUNTIME_PATHS.settings)
    except Exception:
        if not isinstance(previous_section, dict):
            if previous_section is None:
                SETTINGS.pop('desktop', None)
            else:
                SETTINGS['desktop'] = previous_section
        elif previous is None:
            desktop_settings.pop('close button', None)
        else:
            desktop_settings['close button'] = previous
        raise
    DESKTOP_CONTROL.emit('desktop-preferences', {'close_button_behavior': operation})
    IPrint(f'Desktop close button set to {operation}.', visible=visible)
    return operation


def _media_info_with_fingerprint(media, info):
    if not info.get('fingerprint') and (saved := IDENTITY.saved_fingerprint(media)):
        info['fingerprint_duration'], info['fingerprint'] = saved
    return media, info


def _prepare_fingerprint_tool():
    """Offer existing guided setup only for a genuinely missing/broken tool."""
    def working_tool():
        try:
            executable = find_fpcalc(MEDIA_TOOLS.get('fpcalc bin'))
        except PlaybackError:
            return None
        return executable if executable_version('fpcalc', executable) else None

    executable = working_tool()
    if executable is None:
        IPrint('Chromaprint calculation needs a working fpcalc tool; playback does not.', visible=visible)
        if not _confirm_action('Open guided media-tool setup to install verified tools or select an existing installation?'):
            IPrint("Fingerprint calculation cancelled. Run 'tools setup' whenever you are ready.", visible=visible)
            return False
        try:
            tools_command(['setup'])
        except (ToolchainError, RuntimeError, OSError) as error:
            IPrint(f'Tool setup did not complete: {error}', visible=visible)
            return False
        executable = working_tool()
        if executable is None:
            IPrint('fpcalc is still unavailable; no fingerprint was calculated.', visible=visible)
            return False
    # Refresh only this dependency. Never recreate a playing controller here.
    IDENTITY.fpcalc_bin = executable
    LIBRARY.fpcalc_bin = executable
    return True


def _media_fingerprint(media, info, *, full=False):
    if media.capabilities.live or not media.capabilities.finite or not media.capabilities.fingerprintable:
        IPrint("Whole-media fingerprints require finite audio.", visible=visible)
        return None
    saved = (info.get('fingerprint_duration'), info.get('fingerprint')) if info.get('fingerprint') else IDENTITY.saved_fingerprint(media)
    if saved is None:
        try:
            pcm = None if media.source == MediaSource.LOCAL else vas.controller.fingerprint_pcm(media_id=media.stable_id)
            if pcm is not None and len(pcm) < MIN_FINGERPRINT_SECONDS * SAMPLE_RATE * BYTES_PER_FRAME:
                IPrint(f'At least {MIN_FINGERPRINT_SECONDS} seconds of decoded audio are needed; let this item play, then retry media fingerprint.', visible=visible)
                return None
            if not _prepare_fingerprint_tool():
                return None
            IPrint('Calculating Chromaprint locally; this does not contact a recognition provider or change playback.', visible=visible)
            saved = IDENTITY.calculate_fingerprint(media, pcm=pcm)
        except (IdentificationError, PlaybackError, OSError) as error:
            IPrint(f'Fingerprint unavailable: {error}', visible=visible)
            return None
    duration, fingerprint = saved
    value = str(fingerprint) if full else f'{len(str(fingerprint))} characters'
    IPrint(f'Chromaprint ({duration or "unknown"} s): {value}', visible=visible)
    return fingerprint


def _media_info(arguments):
    snapshot = vas.controller.snapshot()
    target = ' '.join(arguments).strip()
    media = snapshot.media
    relative = parse_relative_reference(target)
    if relative is not None:
        media = _relative_media_reference(relative)
        target = media.original_uri if media.source == MediaSource.LOCAL else ''
    if target and target not in {'current', 'now'}:
        info = LIBRARY.info(target)
        if not info:
            raise ValueError(f'Indexed media was not found: {target}')
        media = MediaRef(
            MediaSource.LOCAL,
            info['canonical_path'],
            stable_id=info['library_id'],
            title=info['metadata'].get('title'),
            artist=info['metadata'].get('artist'),
            album=info['metadata'].get('album'),
            duration=info['metadata'].get('duration'),
            provenance='library',
        )
        return _media_info_with_fingerprint(media, info)
    if media is None:
        raise ValueError('No media is currently active; pass a library index or indexed path')
    if media.source == MediaSource.LOCAL:
        info = LIBRARY.info(media.original_uri)
        if info:
            return _media_info_with_fingerprint(media, info)
    metadata = {
        'source': media.source.value,
        'title': media.title,
        'artist': media.artist,
        'album': media.album,
        'duration': media.duration or (snapshot.duration if media == snapshot.media else None),
        'provenance': media.provenance,
        'stream_title': snapshot.stream_title if media == snapshot.media else None,
    }
    metadata.update(normalized_provider_metadata(media.resolver_data.get('provider_metadata')))
    metadata.update(album_details(DATABASE, media))
    if media.source == MediaSource.PODCAST:
        librivox_book_id = media.resolver_data.get('librivox_book_id')
        librivox_section_id = media.resolver_data.get('librivox_section_id')
        if librivox_book_id and librivox_section_id:
            metadata.update({
                'provider': 'LibriVox',
                'provider_media_id': str(librivox_section_id),
                'publisher': 'LibriVox',
                'publisher_id': str(librivox_book_id),
            })
        podcast_fields = {
            'description': 'description',
            'published': 'published',
            'explicit': 'explicit',
            'artwork': 'artwork',
        }
        for output_key, resolver_key in podcast_fields.items():
            value = media.resolver_data.get(resolver_key)
            if value not in (None, ''):
                metadata[output_key] = value
    if media.source == MediaSource.URL and not media.title:
        metadata['metadata_note'] = (
            'No trusted title was supplied or found in the stream. Use the original provider page '
            'with /yl or /ml to retain provider metadata; a temporary stream URL may not contain it.'
        )
    info = {
        'library_id': media.stable_id,
        'canonical_path': media.original_uri,
        'state': snapshot.state.value if media == snapshot.media else 'inactive',
        'metadata': metadata,
    }
    return _media_info_with_fingerprint(media, info)


def _adhoc_capture_interval(status):
    start = status.captured_start_seconds
    end = status.captured_end_seconds
    if start is None or end is None:
        return 'waiting for decoded audio'
    return f'{format_region_time(start)} -> {format_region_time(end)}'


def _print_adhoc_identification(status):
    IPrint(
        f'Time-specific identification: {status.phase.value}; '
        f'captured {status.captured_seconds:.1f}/{status.target_seconds:g} seconds; '
        f'interval {_adhoc_capture_interval(status)}',
        visible=visible,
    )
    if status.reason:
        IPrint(status.reason, visible=visible)
    result = status.result
    if result is not None and hasattr(result, 'to_dict'):
        rows = [
            (key.replace('_', ' ').title(), value)
            for key, value in result.to_dict().items()
            if value not in (None, '', [], {})
        ]
        IPrint(tbl(rows, tablefmt='plain'), visible=visible)


def _adhoc_identification_update(status):
    if status.phase in {CapturePhase.COMPLETE, CapturePhase.FAILED}:
        _print_adhoc_identification(status)


def _adhoc_identification_command(arguments):
    action = arguments[0].casefold() if arguments else 'listen'
    if action in {'listen', 'start'}:
        if len(arguments) > 2:
            raise AdHocIdentificationError(
                'Usage: media identify listen [seconds] | status | stop | cancel'
            )
        try:
            duration = float(arguments[1]) if len(arguments) == 2 else DEFAULT_CAPTURE_SECONDS
        except (TypeError, ValueError, OverflowError) as error:
            raise AdHocIdentificationError('Capture duration must be a number of seconds') from error
        if not math.isfinite(duration) or not MIN_CAPTURE_SECONDS <= duration <= MAX_CAPTURE_SECONDS:
            raise AdHocIdentificationError(
                f'Capture duration must be between {MIN_CAPTURE_SECONDS:g} and {MAX_CAPTURE_SECONDS:g} seconds'
            )
        if ADHOC_IDENTIFICATION.status().phase in {CapturePhase.CAPTURING, CapturePhase.IDENTIFYING}:
            raise AdHocIdentificationError('A time-specific identification is already active')
        media, session_id, decoder_token, _position = vas.controller.identification_capture_context()
        invocation_identity = (media.stable_id, session_id, decoder_token)
        if not _prepare_fingerprint_tool():
            IPrint('Time-specific identification cancelled; no audio was captured.', visible=visible)
            return None
        # Setup may take time while playback continues. Never capture against
        # the position or source that preceded a confirmation dialog.
        media, session_id, decoder_token, position = vas.controller.identification_capture_context()
        if (media.stable_id, session_id, decoder_token) != invocation_identity:
            raise AdHocIdentificationError('Playback changed during identification setup; retry the command')
        status = ADHOC_IDENTIFICATION.start(
            media,
            session_id,
            decoder_token,
            position,
            duration,
        )
        IPrint(
            f'Listening to newly played audio for {status.target_seconds:g} seconds from '
            f'{format_region_time(position)}. Playback may continue normally.',
            visible=visible,
        )
        return status
    if len(arguments) != 1 or action not in {'status', 'stop', 'cancel'}:
        raise AdHocIdentificationError(
            'Usage: media identify listen [seconds] | status | stop | cancel'
        )
    if action == 'status':
        status = ADHOC_IDENTIFICATION.status()
    elif action == 'stop':
        status = ADHOC_IDENTIFICATION.stop()
    else:
        status = ADHOC_IDENTIFICATION.cancel()
    _print_adhoc_identification(status)
    return status


def _print_acoustid_candidates(media, info):
    fingerprint = info.get('fingerprint')
    duration = float(info.get('fingerprint_duration') or media.duration or 0)
    try:
        if not IDENTITY.acoustid.api_key:
            raise IdentificationError('Run media identify key in the native terminal first.')
        if not fingerprint:
            if not _prepare_fingerprint_tool():
                return None
            pcm = vas.controller.fingerprint_pcm(media_id=media.stable_id) if media.source != MediaSource.LOCAL else None
            duration, fingerprint = IDENTITY.calculate_fingerprint(media, pcm=pcm)
        candidates = IDENTITY.acoustid.lookup_candidates(duration, fingerprint)
    except IdentificationError as error:
        raise ValueError(display_media_error(str(error))) from None
    rows = []
    for candidate in candidates[:5]:
        score = f"{float(candidate.get('score', 0)):.3f}"
        acoustid = sanitize_presence_text(candidate.get('id')) or ''
        for recording in (candidate.get('recordings') or [{}])[:8]:
            title = sanitize_presence_text(recording.get('title'))
            artists = ', '.join(
                name for artist in recording.get('artists', [])
                if (name := sanitize_presence_text(artist.get('name')))
            )
            duration_seconds = recording.get('duration')
            rows.append((score, artists, title or '(no linked title)', duration_seconds,
                         sanitize_presence_text(recording.get('id')) or '', acoustid))
    IPrint(tbl(rows, headers=('Score', 'Artist', 'Title', 'Seconds', 'MusicBrainz ID', 'AcoustID'),
               tablefmt='plain') if rows else 'No AcoustID candidates found.', visible=visible)
    return rows


def media_command(arguments, *, native_terminal=False):
    operation = arguments[0].casefold() if arguments else 'info'
    if operation == 'stream-url':
        if len(arguments) != 1:
            raise ValueError('Usage: media stream-url')
        if not native_terminal:
            IPrint('Run media stream-url in the native Mariana terminal.', visible=visible)
            return
        url = vas.controller.last_failed_stream_url()
        IPrint(url or 'No failed playback stream URL is available in this Mariana session.', visible=visible)
        return
    if operation == 'identify' and len(arguments) >= 2 and arguments[1].casefold() == 'key':
        if len(arguments) != 2:
            IPrint('Type media identify key by itself to open the hidden key prompt.', visible=visible)
            return
        if not native_terminal or not visible:
            IPrint('Run media identify key in the visible native Mariana terminal.', visible=visible)
            return
        try:
            key = getpass('AcoustID application key (blank to cancel): ').strip()
        except (KeyboardInterrupt, EOFError):
            return
        if key:
            if len(key) > 256 or any(not char.isprintable() or char.isspace() for char in key):
                raise ValueError('Invalid AcoustID application key format')
            IDENTITY.acoustid.api_key = key
            IPrint('AcoustID application key set for this session.', visible=visible)
        return
    if operation == 'identify' and len(arguments) >= 2 and arguments[1].casefold() in {
        'listen', 'start', 'status', 'stop', 'cancel',
    }:
        return _adhoc_identification_command(arguments[1:])
    if operation == 'video-cache':
        if len(arguments) != 2 or arguments[1].casefold() not in {'status', 'clear'}:
            raise ValueError('Usage: media video-cache status|clear')
        stats = VIDEO.cache_status(clear=arguments[1].casefold() == 'clear')
        IPrint(f"Picture cache: {stats['cached_bytes']:,} of {stats['limit_bytes']:,} bytes"
               f" | fetched {stats['downloaded_bytes']:,} | read ahead {stats['prefetched_bytes']:,}"
               f" | reused {stats['reused_bytes']:,}", visible=visible)
        return stats
    if operation == 'advisory':
        tail = arguments[1:]
        if tail and tail[0].casefold() == 'set':
            if len(tail) < 3:
                raise ValueError(ADVISORY_USAGE)
            media, info = _media_info(tail[3:])
            save_listener_advisory(DATABASE, info.get('library_id') or media.stable_id,
                                   tail[1].casefold(), tail[2].casefold())
        else:
            media, info = _media_info(tail)
        rows = advisory_rows(DATABASE, media, info)
        IPrint(tbl(rows, tablefmt='plain'), visible=visible)
        return dict(rows)
    if operation == 'album':
        if len(arguments) > 2 or (len(arguments) == 2 and arguments[1].casefold() != 'current'):
            raise ValueError('Usage: media album [current]')
        message = lookup_album(DATABASE, vas.controller.snapshot().media)
        IPrint(message, visible=visible)
        return message
    if operation == 'local-match':
        if len(arguments) != 2 or arguments[1].casefold() != 'current':
            raise ValueError('Usage: media local-match current')
        snapshot = vas.controller.snapshot()
        result = _local_match_in_library_view(_media_for_local_match(snapshot.media))
        if result.status == LocalMatchStatus.MATCHED:
            label = ' - '.join(value for value in (result.artist, result.title) if value) or 'Local media'
            if result.library_index is None:
                IPrint(f'Local copy found: {label}', visible=visible)
            else:
                IPrint(f'Local copy found: library item {result.library_index} - {label}', visible=visible)
            confidence = result.confidence.value if result.confidence else 'Strong match'
            IPrint(f'Confidence: {confidence}', visible=visible)
            IPrint(f'Use "library info {result.library_id}" for this file. Its path is in canonical_path.', visible=visible)
            if result.library_index is None:
                IPrint('Run "reload" to update library numbers, then try again.', visible=visible)
        elif result.status == LocalMatchStatus.AMBIGUOUS:
            IPrint('Multiple strong local candidates exist; no match was selected.', visible=visible)
        elif result.status == LocalMatchStatus.UNSUPPORTED:
            IPrint('Local matching requires finite online media.', visible=visible)
        else:
            IPrint('No strong indexed local match was found.', visible=visible)
        return result
    target_arguments = [value for value in arguments[1:] if value != '--full']
    show_candidates = False
    if operation == 'identify':
        show_candidates, target_arguments = _command_flag(target_arguments, '--candidates')
    media, info = _media_info(target_arguments)
    if operation in {'info', 'probe', 'metadata'}:
        rows = flattened_details(info)
        rows.extend(advisory_rows(DATABASE, media, info))
        rows.append(('Preferred play region', _region_description(PLAY_REGIONS.get(media))))
        if media.source == MediaSource.LOCAL and Path(media.original_uri).is_file():
            stat = Path(media.original_uri).stat()
            rows.extend((('Filesystem created/changed', time.ctime(stat.st_ctime)),
                         ('Filesystem modified', time.ctime(stat.st_mtime))))
        IPrint(tbl(rows, tablefmt='plain'), visible=visible)
        return info
    if operation == 'fingerprint':
        return _media_fingerprint(media, info, full='--full' in arguments)
    if operation == 'identify':
        if show_candidates:
            return _print_acoustid_candidates(media, info)
        if info.get('fingerprint'):
            identity = IDENTITY.identify_fingerprint(
                media,
                float(info.get('fingerprint_duration') or media.duration or 0),
                str(info['fingerprint']),
            )
        else:
            identity = IDENTITY.identify(media, pcm=vas.controller.fingerprint_pcm())
        rows = [(key.replace('_', ' ').title(), value) for key, value in identity.to_dict().items()
                if value not in (None, '', [], {})]
        IPrint(tbl(rows, tablefmt='plain'), visible=visible)
        if identity.status != IdentityStatus.IDENTIFIED:
            IPrint('No confident identity was guessed; the reported status is intentional.', visible=visible)
            if identity.status == IdentityStatus.AMBIGUOUS:
                IPrint('Add --candidates to inspect the possible matches.', visible=visible)
        return identity
    raise ValueError(
        'Usage: media [info|probe|metadata|fingerprint|identify] [current|index|path] [--full] '
        '| media album [current] | media local-match current | media advisory [target]'
    )


def rename_command(arguments):
    global currentsong
    if not arguments or arguments[0].casefold() != 'short':
        raise ValueError(
            'Usage: rename short [current|library-index|indexed-path] [--dry-run] [y|yes|--yes]'
        )
    yes, values = _confirmation_bypass(arguments[1:], preserve_single_bare=True)
    dry_run, values = _command_flag(values, '--dry-run')
    if any(value.startswith('--') for value in values):
        raise ValueError(
            'Usage: rename short [current|library-index|indexed-path] [--dry-run] [y|yes|--yes]'
        )
    if dry_run and yes:
        raise ValueError('Rename dry-run does not accept a confirmation bypass token')
    target = ' '.join(values) or 'current'
    media, info = _media_info([target])
    if media.source != MediaSource.LOCAL or info.get('state') != 'available':
        raise ValueError('Only an available, indexed local media file can be renamed')
    bound_target = LIBRARY.bind_rename(info['library_id'])
    source = Path(info['canonical_path']).resolve()
    if os.path.normcase(os.path.abspath(source)).casefold() != os.path.normcase(
        os.path.abspath(bound_target.path)
    ).casefold():
        raise ValueError('Rename target changed; run the command again')
    source = bound_target.path
    plan = short_filename_plan(source, info.get('metadata') or {})
    if plan.filename is None:
        raise ValueError(plan.reason or 'Insufficient trusted metadata for safe rename.')
    filename = plan.filename
    destination = source.with_name(filename)
    if source.name.casefold() == destination.name.casefold():
        raise ValueError('Current filename already matches the trusted short name.')
    IPrint(
        f'Rename preview:\n  {source.name}\n  -> {destination.name}\n'
        f'Metadata confidence: {plan.confidence} ({plan.source})',
        visible=visible,
    )
    if dry_run:
        return destination
    if not _confirm_action('Apply this rename?', assume_yes=yes):
        IPrint('Rename cancelled', visible=visible)
        return None
    snapshot = vas.controller.snapshot()
    if snapshot.media and snapshot.media.stable_id == media.stable_id:
        stopsong()
    renamed = LIBRARY.rename_bound(bound_target, filename)
    if currentsong and os.path.normcase(os.path.abspath(str(currentsong))).casefold() == os.path.normcase(
        os.path.abspath(str(source))
    ).casefold():
        currentsong = str(renamed)
    reload_sounds(quick_load=True)
    IPrint(f'Renamed: {renamed}', visible=visible)
    return renamed

def get_current_progress():
    return vas.player.get_time() / 1000


def _favorite_status_projection(media: MediaRef | None) -> FavoriteStatusProjection:
    """Project independent hearts and stars without exposing their durable key."""
    if media is None:
        return FavoriteStatusProjection(False, False, False, 'No active media')
    bound = _preference_media(media)
    if bound is None:
        return FavoriteStatusProjection(False, False, False, 'Rating unavailable')
    if bound.source == MediaSource.LOCAL and bound.provenance != 'library':
        return FavoriteStatusProjection(
            False,
            False,
            False,
            'Only indexed local media can be rated',
        )
    if bound.source == MediaSource.URL and bound.provenance == 'user':
        return FavoriteStatusProjection(
            False,
            False,
            False,
            'This online source has no durable rating identity',
        )
    if bound.source == MediaSource.PODCAST and not has_durable_podcast_identity(bound):
        return FavoriteStatusProjection(
            False,
            False,
            False,
            'This podcast episode has no durable rating identity',
        )
    try:
        rating = _media_rating(bound)
        is_favorite = _is_media_favorite(bound)
    except Exception:
        return FavoriteStatusProjection(
            False,
            False,
            False,
            'Rating is temporarily unavailable',
        )
    rating = min(5, max(0, rating))
    return FavoriteStatusProjection(True, is_favorite, True, rating=rating)


def _playback_status_projection(snapshot=None) -> PlaybackStatusProjection:
    """Return the safe, authoritative playback projection used by CLI surfaces."""
    if snapshot is None:
        snapshot = vas.controller.snapshot()
    TIMED_LYRICS.update_playback(snapshot, session_id=snapshot.session_id)
    stable_id = snapshot.media.stable_id if snapshot.media else None
    queue_position, queue_count = QUEUE.playback_position(stable_id)
    library_index = None
    if snapshot.media is not None and snapshot.media.source == MediaSource.LOCAL:
        candidate = _library_song_index(snapshot.media.original_uri)
        library_index = candidate if isinstance(candidate, int) else None
    blocked = _is_media_blocked(snapshot.media)
    return CHAPTER_LIKES.decorate(project_playback_status(
        snapshot,
        library_index=library_index,
        queue_position=queue_position,
        queue_count=queue_count,
        favorite=_favorite_status_projection(snapshot.media),
        policy=PlaybackPolicyProjection(
            blocked=blocked,
            playable=not blocked,
            unavailable_reason='Playback blocked for this media' if blocked else None,
        ),
    ))


def _catalogue_choices(identifier, cancelled):
    if cancelled():
        return []
    if identifier == 'local-summary:favorites' or identifier.startswith('local:'):
        if identifier == 'local-summary:favorites':
            media_items = [
                media for entry in PREFERENCES.list_rated(limit=120)
                if not cancelled() and (media := _home_saved_media(entry)) is not None
            ]
        else:
            item = _home_recordings().get(identifier)
            media_items = [item[1]] if item else []
        return [
            replace(media, resolver_data={**media.resolver_data, '_bound_home_recording': True})
            for media in media_items
            if media.source.value in {'local', 'youtube', 'url', 'podcast', 'radio', 'recommendation', 'catalog'}
        ]
    entry = ENTERTAINMENT_ENTRIES.get(identifier)
    if entry is None or not entry.native or cancelled():
        raise ValueError('Catalogue selection is unavailable')
    if entry.kind == 'programme':
        choices = CATALOGUE_READER.episodes(entry, cancelled)
    elif entry.kind == 'station' and (entry.endpoint or entry.station_id):
        if entry.endpoint:
            endpoints = [entry.endpoint]
        else:
            endpoints = RADIO.endpoints(RADIO.get(entry.station_id))
        choices = [MediaRef(
            MediaSource.RADIO, endpoints[0], title=entry.title, artist=entry.publisher,
            resolver_data={'station_id': entry.station_id, 'endpoints': endpoints},
            capabilities=MediaCapabilities(finite=False, live=True, seekable=False, downloadable=False),
        )]
    else:
        raise ValueError('Catalogue selection is unavailable')
    for media in choices:
        media.resolver_data['catalogue_id'] = entry.id
    return choices


def _discovery_unavailable(media: MediaRef) -> str | None:
    if _is_media_blocked(media):
        return 'Playback blocked'
    if media.source == MediaSource.LOCAL:
        info = LIBRARY.info(media.original_uri)
        if (
            not info or info.get('state') != 'available'
            or info.get('library_id') != media.stable_id
            or not Path(media.original_uri).is_file()
        ):
            return 'Local media is unavailable'
    elif media.resolver_data.get('_bound_home_recording') is True:
        return None
    elif media.source in {MediaSource.RADIO, MediaSource.PODCAST}:
        catalogue_id = media.resolver_data.get('catalogue_id')
        entry = ENTERTAINMENT_ENTRIES.get(catalogue_id) if isinstance(catalogue_id, str) else None
        if not entry or not entry.native or ((entry.kind == 'station') != (media.source == MediaSource.RADIO)):
            return 'Unverified catalogue source'
    elif media.source != MediaSource.YOUTUBE:
        return 'Unsupported discovery source'
    return None


def _apply_discovery_selection(media: MediaRef, intent: str) -> None:
    """Apply an explicit bound choice without interpreting CLI command text."""
    if COMMAND_BUSY.is_set():
        raise ValueError('Selected version is temporarily unavailable')
    _apply_selected_media(media, intent, origin='desktop')


def _apply_selected_media(media: MediaRef, intent: str, *, origin: str) -> None:
    if _discovery_unavailable(media):
        raise ValueError('Selected version is temporarily unavailable')
    _ensure_media_playable(media)
    if media.resolver_data.get('_bound_home_recording') is True:
        media = replace(media, resolver_data={key: value for key, value in media.resolver_data.items()
                                             if key != '_bound_home_recording'})
    if intent == 'queue':
        QUEUE.add(media)
        _emit_queue_desktop_state()
    elif intent == 'play':
        # Direct playback leaves the existing queue intact.
        vas.supervisor.play(media, origin=origin)
        _set_current_media_state(media)
        _record_successful_start(media)
    else:
        raise ValueError('Unsupported discovery action')


def _desktop_control_request(action: str, payload: dict[str, object]) -> dict[str, object]:
    """Apply one allowlisted desktop intent against authoritative backend state."""
    if action == 'playback.streams':
        media_id = payload.get('media_id')
        if set(payload) != {'media_id', 'offset'} or not media_id or media_id != _playback_status_projection().media_id:
            return {'ok': False, 'error': 'The recording changed.'}
        try:
            return {'ok': True, 'streams': STREAM_TIME.page(media_id, payload['offset']),
                    'capture': PLAYBACK_EVENTS.status()['enabled']}
        except (ValueError, SQLiteError):
            return {'ok': False, 'error': 'Listening time is unavailable.'}

    if action == 'playback.hotspots':
        if payload.keys() != {'media_id'} or not isinstance(payload['media_id'], str):
            return {'ok': False, 'error': 'Invalid hotspot request.'}

        status = _playback_status_projection()
        if payload['media_id'] != status.media_id:
            return {'ok': False, 'error': 'The selected recording changed.'}

        duration = status.duration_seconds if status.finite and not status.live else None
        # Keep the overlay within its renderer bin budget, even for long recordings.
        width = max(1.0, (duration or 0.0) / 120)
        bins = []
        if duration:
            bins = [
                row for row in PLAYBACK_EVENTS.aggregate(
                    status.media_id, bin_seconds=width, scaling='log1p', flush_pending=False, seeks_only=True,
                )
                if row['start_seconds'] < duration
            ]
        activity = DATABASE.fetchone(
            "SELECT COUNT(CASE WHEN event_type = 'start' THEN 1 END) AS starts, "
            "COUNT(CASE WHEN event_type = 'completion' THEN 1 END) AS finishes "
            "FROM interaction_events WHERE stable_id = ? AND event_type IN ('start', 'completion')",
            (status.media_id,),
        )
        DESKTOP_CONTROL.emit('hotspots', {
            'activity': {'starts': activity['starts'], 'finishes': activity['finishes']},
            'schema_version': 1,
            'media_id': status.media_id,
            'label': 'Personal interaction hotspots',
            'scaling': 'log1p',
            'bin_seconds': width,
            'bins': bins,
        })
        return {'ok': True}

    if action in {'focus.recovery.status', 'focus.recovery.retry'}:
        if payload:
            return {'ok': False, 'error': 'Invalid Focus recovery request'}
        try:
            if action == 'focus.recovery.retry':
                FOCUS_MODE.recover_saved_state()
            return {'ok': True}
        except FocusModeError as error:
            return {'ok': False, 'error': str(error)}
        finally:
            DESKTOP_CONTROL.emit('focus-recovery', FOCUS_MODE.recovery_status())
    if action == 'playback.pulse' and payload in ({"op": "off"}, {"op": "status"}, {"op": "editor"},
                                                   {"op": "persist"}, {"midi": -1}):
        # The monitor can always be silenced and a MIDI input released.
        return _apply_desktop_control_request(action, payload)
    if FOCUS_MODE.recovery_required and action not in {
        'autocomplete.catalog', 'equalizer.status', 'download.status', 'video.status',
        'lyrics.status', 'playback.hotspots',
    }:
        DESKTOP_CONTROL.emit('focus-recovery', FOCUS_MODE.recovery_status())
        return {'ok': False, 'error': _focus_status_text(FOCUS_MODE.status())}
    if _SESSION_REPLAY_ACTIVE.is_set() and action not in {
        'lyrics.status', 'lyrics.request', 'lyrics.offset', 'lyrics.hide', 'lyrics.search', 'lyrics.pick',
        'playback.hotspots', 'equalizer.status', 'download.status', 'video.status',
        'homepage.open', 'autocomplete.catalog',
    }:
        return {'ok': False, 'error': 'Session replay owns playback; use session stop before other controls'}
    if action == 'studio.read':
        kind = payload.get('kind')
        if payload == {'kind': 'voice'}:
            return {'ok': True, 'studio': voice_actions.assistant.view(
                SPEECH.take, vas.controller.snapshot().session_id, youtube_configured=bool(youtube_browser_profile())
            )}
        if set(payload) == {'kind'} and isinstance(kind, str) and kind in studio_view.VIEWS:
            try:
                return {'ok': True, 'studio': studio_view.studio_view(kind, FX, STREAM_TIME)}
            except (ValueError, OSError, SQLiteError):
                pass
        return {'ok': False, 'error': 'Studio view unavailable.'}
    if action == 'playback.pulse':
        return _apply_desktop_control_request(action, payload)
    try:
        return _apply_desktop_control_request(action, payload)
    finally:
        _capture_session_queue()


def _desktop_find_request(line):
    if not isinstance(line, str) or len(line) > 512 or any(c in line for c in '\r\n'):
        raise ValueError('Invalid search.')
    words = split_command(line.strip())
    if not words or not is_search_command(words[0]) or not FOCUS_MODE.allows_command(words):
        raise ValueError('Search is unavailable.')
    return parse_search(words)


def _desktop_find_key(request, position, stable_id, entry=None):
    from mariana.terminal_library import desktop_library_key
    identity = (request.scope.value, request.scope_name, position, stable_id,
                entry.get('queue_id') if entry else None)
    return desktop_library_key(repr(identity))


@lru_cache(maxsize=8)
def _desktop_ranked_library(request, revision, interval):
    rank = globals().get('_find_library_matches')
    if rank:
        return tuple(rank(request))
    return tuple(search_rows(_sound_files_names_enumerated, request))


def _desktop_library_hits(request, page):
    from mariana.library import path_key
    paths = [(_sound_files[number - 1], number, label) for number, label in page]
    if not paths:
        return []
    placeholders = ','.join('?' for _ in paths)
    records = DATABASE.fetchall(
        f"""SELECT l.path_key, l.library_id, l.metadata_json, p.state, b.stable_id
            FROM library_files l
            LEFT JOIN media_preferences p ON p.stable_id=l.library_id
            LEFT JOIN blocked_media b ON b.stable_id=l.library_id
            WHERE l.path_key IN ({placeholders})""",
        tuple(path_key(path) for path, _, _ in paths),
    )
    indexed = {record[0]: record for record in records}
    rows = []
    for path, number, label in paths:
        record = indexed.get(path_key(path))
        tags = {}
        if record:
            _, identity, raw_tags, state, block = record
            try:
                parsed = json.loads(raw_tags or '{}')
                if isinstance(parsed, dict):
                    tags = parsed
            except (TypeError, ValueError):
                pass
            liked, blocked = state == PreferenceState.FAVORITE.value, bool(block)
        else:
            media = MediaRef(MediaSource.LOCAL, str(Path(path).resolve()))
            identity = media.stable_id
            liked, blocked = False, PREFERENCES.is_blocked(media)
        title = tags.get('title') or Path(path).stem or label
        detail = ' · '.join(value for field in ('artist', 'album') if isinstance(value := tags.get(field), str) and value)
        rows.append({'number': number, 'key': _desktop_find_key(request, number, identity),
                     'title': str(title)[:300], 'detail': (detail or Path(path).suffix.lstrip('.').upper() or 'Local')[:300],
                     'mediaId': identity, 'liked': liked, 'canLike': bool(record), 'blocked': blocked})
    return rows


def _desktop_find(payload, mutate=False):
    request = _desktop_find_request(payload.get('line'))
    library = request.scope == SearchScope.LIBRARY
    entries = [] if library else _scoped_search_entries(request)
    by_number = {entry['position']: entry for entry in entries}

    def resolve(number):
        entry = by_number.get(number)
        media = _library_media(number) if library else entry['media'] if entry else None
        return media, _desktop_find_key(request, number, media.stable_id if media else None, entry)

    if mutate:
        from hmac import compare_digest
        number = payload.get('number')
        if type(number) is not int or number < 1 or COMMAND_BUSY.is_set():
            raise ValueError('The player is busy or the selection changed.')
        media, key = resolve(number)
        if media is None or not isinstance(payload.get('key'), str) or not compare_digest(key, payload['key']):
            raise ValueError('This result changed. Search again.')
        intent = payload.get('intent')
        commands = {'like':'fav', 'unlike':'fav', 'block':'block', 'unblock':'unblock', 'play':'play'}
        if intent not in commands or not FOCUS_MODE.allows_command([commands[intent], str(number)]):
            raise ValueError('This action is unavailable.')
        if intent == 'play':
            _ensure_media_playable(media)
            if library:
                if not Path(media.original_uri).is_file():
                    raise ValueError('This file is unavailable.')
                play_local_default_player(media.original_uri, _songindex=number, media=media)
            else:
                _play_scoped_search_entry(by_number[number], request)
        elif intent in {'like', 'unlike'}:
            if not _favorite_status_projection(media).toggle_enabled:
                raise ValueError('This recording cannot be liked.')
            PREFERENCES.set(_preference_media(media), PreferenceState.FAVORITE if intent == 'like' else PreferenceState.NEUTRAL)
        else:
            bound = _preference_media(media)
            PREFERENCES.set_blocked(bound, intent == 'block')
            if intent == 'block':
                _remove_blocked_dj_source(bound)
        DESKTOP_CONTROL.emit('playback', _playback_status_projection().to_dict())
        return {'ok': True}

    offset = payload.get('offset')
    if type(offset) is not int or not 0 <= offset < 2**31:
        raise ValueError('Invalid result page.')
    if library:
        _refresh_scanned_library()
        revision = globals().get('_FIND_LIBRARY_REVISION')
        matches = _desktop_ranked_library(request, revision if revision is not None else tuple(_sound_files),
                                          int(time.monotonic()) // 15)
        return {'ok': True, 'rows': _desktop_library_hits(request, matches[offset:offset + 40]), 'total': len(matches)}
    rank = globals().get('_scoped_search_matches')
    matches = rank(request, entries) if rank else search_rows(((e['position'], e['search']) for e in entries), request)
    rows = []
    for number, _label in matches[offset:offset + 40]:
        media, key = resolve(number)
        bound = _preference_media(media) if media and media.source != MediaSource.LOCAL else media
        favorite = _favorite_status_projection(bound) if bound else None
        title = by_number[number]['label']
        rows.append({'number':number, 'key':key, 'title':str(title)[:300],
                     'detail':str((media.artist or media.album or media.source.value) if media else 'Unavailable')[:300],
                     'mediaId':media.stable_id if media else None, 'liked':bool(favorite and favorite.is_favorite),
                     'canLike':bool(favorite and favorite.toggle_enabled),
                     'blocked':bool(bound and PREFERENCES.is_blocked(bound))})
    return {'ok':True, 'rows':rows, 'total':len(matches)}


def _apply_desktop_control_request(action: str, payload: dict[str, object]) -> dict[str, object]:
    """Apply one allowlisted desktop intent against authoritative backend state."""
    if action == 'playback.pulse':
        try:
            return {'ok': True, 'pulse': FX.pulse_request(payload)}
        except (ValueError, TypeError, OverflowError, KeyError):
            return {'ok': False, 'error': 'Invalid Pulse controls.'}
    if action == 'lyrics.language':
        from mariana.lyric_languages import LANGUAGES
        snap = vas.controller.snapshot()
        if (not snap.media or snap.media.stable_id != payload.get('media_id') or _is_media_blocked(snap.media)
                or type(payload.get('ticket')) is not int or type(payload.get('start')) is not bool):
            return {'ok': False, 'error': 'The recording changed.'}
        try:
            return LANGUAGES.request(TIMED_LYRICS, DATABASE, snap.media.stable_id, payload['ticket'],
                                     payload.get('target'), payload['start'])
        except (ValueError, SQLiteError):
            return {'ok': False, 'error': 'Language view unavailable.'}
    if action == 'playback.stage':
        from mariana.player_stage import stage_info
        intent = payload.get('intent')
        snap = vas.controller.snapshot()
        if (set(payload) != {'media_id', 'intent'} or intent not in ('status', 'loop', 'wave', 'prepare')
                or not snap.media or snap.media.stable_id != payload.get('media_id')
                or _is_media_blocked(snap.media)):
            return {'ok': False, 'error': 'Select a playable recording.'}
        mode = _loop_status()['mode']
        if intent == 'loop':
            try:
                target = {'off': 'once', 'once': 'infinite', 'infinite': 'off'}[mode]
                mode = loop_command([target], announce=False, expected_id=snap.media.stable_id)['mode']
            except ValueError as exc:
                return {'ok': False, 'error': str(exc)}
        return stage_info(snap, ONLINE_PREFETCH, mode, intent, getattr(vas.controller, 'ffmpeg_bin', None))
    if action == 'theme.apply':
        args = payload.get('args')
        if (set(payload) != {'args'} or not isinstance(args, list) or len(args) not in (1, 3)
                or any(not isinstance(word, str) or len(word) > 64 for word in args)
                or (len(args) == 1 and args[0] not in {*THEME_PALETTES, 'reset'})
                or (len(args) == 3 and args[0] != 'color')
                or not FOCUS_MODE.allows_command(['theme', *args])):
            return {'ok': False, 'error': 'Choose a valid theme setting.'}
        try:
            with _SETTINGS_WRITE_LOCK:
                name = _save_theme(args)
                return {'ok': True, 'name': name, 'colors': saved_colors(SETTINGS['appearance'], name)}
        except (OSError, ValueError):
            return {'ok': False, 'error': 'Could not save this theme.'}

    if action == 'homepage.media':
        return _home_media(payload.get('item_id'))
    if action == 'chapter.like':
        if set(payload) != {'media_id', 'start', 'liked'}:
            return {'ok': False, 'error': 'Choose a current chapter.'}
        try:
            CHAPTER_LIKES.set(_playback_status_projection(), payload['media_id'], payload['start'], payload['liked'])
        except ValueError as error:
            return {'ok': False, 'error': str(error)}
        except SQLiteError:
            return {'ok': False, 'error': 'The chapter preference could not be saved.'}
        if DESKTOP_CONTROL.enabled:
            DESKTOP_CONTROL.emit('playback', _playback_status_projection().to_dict())
        return {'ok': True}
    if action in {'find.page', 'find.action'}:
        try:
            with _LIBRARY_VIEW_LOCK:
                return _desktop_find(payload, action == 'find.action')
        except (OSError, ValueError, PlaybackError, QueueError, PlaylistError, SQLiteError) as error:
            return {'ok':False, 'error':str(error)}
    if action in {'history.page', 'history.play'}:
        try:
            if action == 'history.page':
                return {'ok': True, **_listening_page(payload.get('mode'), payload.get('offset'))}
            if COMMAND_BUSY.is_set():
                raise ValueError('The player is busy.')
            _play_history(payload.get('key'), 'desktop')
            return {'ok': True}
        except (ValueError, OSError, MediaFailure) as error:
            return {'ok': False, 'error': str(error)}
    if action in {'library.page', 'library.select'}:
        from hmac import compare_digest
        from mariana.terminal_library import desktop_library_key, library_page

        try:
            if action == 'library.page':
                if not FOCUS_MODE.allows_command(['find']):
                    raise ValueError('Library search is unavailable in Focus mode.')
                page = library_page(_local_library_rows(), payload.get('query'), payload.get('offset'),
                                    desktop_library_key)
                return {'ok': True, 'library': page}
            number, key, intent = payload.get('number'), payload.get('key'), payload.get('intent')
            paths = tuple(_sound_files)
            if type(number) is not int or not 1 <= number <= len(paths) or not isinstance(key, str) \
                    or not re.fullmatch(r'[0-9a-f]{64}', key) or intent not in ('play', 'queue'):
                raise ValueError('Choose a recording from the library.')
            path = paths[number - 1]
            if not compare_digest(key, desktop_library_key(path)):
                raise ValueError('The library changed. Search again and choose the recording.')
            command = ['play', str(number)] if intent == 'play' else ['queue', 'add', str(number)]
            if COMMAND_BUSY.is_set() or not FOCUS_MODE.allows_command(command):
                raise ValueError('This library action is currently unavailable.')
            if not Path(path).is_file():
                raise ValueError('The recording is no longer available.')
            media = _preference_media(MediaRef(MediaSource.LOCAL, str(Path(path).resolve())))
            _ensure_media_playable(media)
            if intent == 'play':
                play_local_default_player(path, _songindex=number, media=media)
            else:
                QUEUE.add(media)
                _emit_queue_desktop_state()
            return {'ok': True}
        except (ValueError, OSError, PlaybackError, QueueError) as error:
            return {'ok': False, 'error': str(error)}
    if action == 'accounts.action':
        from mariana.connections import command, hub
        values = payload.get('args')
        if (not isinstance(values, list) or len(values) > 4 or
                not all(isinstance(v, str) and len(v) <= 160 for v in values)):
            raise ValueError('Invalid account request')
        if not FOCUS_MODE.allows_command(['accounts', *values]):
            raise ValueError('Account management is restricted in Focus mode')
        if values[:1] == ['profile']:
            if not FOCUS_MODE.allows_command(['profile', *values[1:]]):
                raise ValueError('Profile management is restricted in Focus mode')
            return {'ok': True, 'message': _profile_result(values[1:])}
        try:
            if values[:2] == ['configure', 'spotify']:
                from mariana.connector_registration import save
                from mariana.account_services import enabled
                if len(values) != 3 or not re.fullmatch(r'[A-Za-z0-9_-]{12,100}', values[2]):
                    raise ValueError('Check the Spotify application Client ID.')
                if enabled('spotify'):
                    raise ValueError('Spotify is already configured. Reopen Connections to sign in.')
                if not FOCUS_MODE.allows_command(['accounts', 'connect', 'spotify']):
                    raise ValueError('Account sign-in is restricted in Focus mode.')
                save('spotify', values[2])
                values = ['connect', 'spotify']
            message = '' if values == ['list'] else command(values, DATABASE)
        except (ValueError, OSError) as error:
            message = str(error)
        return {'ok': True, 'services': hub(DATABASE).run(['list'])['services'], 'message': message}

    if action in {'clip.status', 'clip.range', 'clip.export', 'clip.share', 'clip.job', 'clip.link'}:
        try:
            snapshot = vas.controller.snapshot()
            if not FOCUS_MODE.allows_command(['clip']):
                raise ValueError('Clipping is currently disabled by Focus mode.')
            if action != 'clip.job' and snapshot.media and _is_media_blocked(snapshot.media):
                raise ValueError('Clipping is disabled for blocked media.')
            return CLIPS.desktop(action, payload, snapshot, RUNTIME_PATHS.state('clips'),
                                 MEDIA_TOOLS.get('ffmpeg bin'))
        except (ValueError, OSError) as error:
            return {'ok': False, 'error': str(error)}
    if action == 'karaoke.stage':
        if payload:
            return {'ok': False, 'error': 'Karaoke stage takes no arguments.'}
        return {'ok': True, **_karaoke_stage()}
    if action in {'karaoke.import', 'karaoke.vocals'}:
        key = 'path' if action == 'karaoke.import' else 'mode'
        if set(payload) != {'media_id', key} or not isinstance(payload[key], str):
            return {'ok': False, 'error': 'Invalid karaoke request.'}
        snapshot = vas.controller.snapshot()
        if not snapshot.media or payload['media_id'] != snapshot.media.stable_id:
            return {'ok': False, 'error': 'The selected recording changed. Open Karaoke again.'}
        try:
            if not FOCUS_MODE.allows_command(['karaoke']):
                raise ValueError('Karaoke is unavailable in the current focus mode.')
            if action == 'karaoke.vocals':
                _karaoke_vocals(snapshot, str(payload[key]))
                return {'ok': True, 'mode': payload[key]}
            score = read_score(Path(str(payload[key])))
            KARAOKE.install(snapshot, score)
            state = _karaoke_stage()
            if state['media_id'] != payload['media_id']:
                return {'ok': False, 'error': 'The selected recording changed. Open Karaoke again.'}
            return {'ok': True, **state}
        except (ValueError, OSError, StemError, PlaybackError, PlaybackBlockedError) as error:
            return {'ok': False, 'error': str(error)}
    if action in {'lyrics.status', 'lyrics.request', 'lyrics.offset', 'lyrics.hide', 'lyrics.search', 'lyrics.pick'}:
        try:
            snapshot = vas.controller.snapshot()
            if action != 'lyrics.hide':
                TIMED_LYRICS.update_playback(snapshot, session_id=snapshot.session_id)
            if action in {'lyrics.status', 'lyrics.hide'}:
                if payload:
                    raise ValueError('Invalid lyrics request')
                state = TIMED_LYRICS.hide() if action == 'lyrics.hide' else TIMED_LYRICS.projection()
            elif action in {'lyrics.search', 'lyrics.pick'}:
                if not snapshot.media or payload.get('media_id') != snapshot.media.stable_id:
                    raise ValueError('Current media changed. Request lyrics again.')
                _ensure_media_playable(snapshot.media)
                if action == 'lyrics.search' and set(payload) == {'media_id', 'title', 'artist'}:
                    state = TIMED_LYRICS.request(media_id=snapshot.media.stable_id,
                                                 query=(payload['title'], payload['artist']))
                elif (action == 'lyrics.pick' and set(payload) == {'media_id', 'choice', 'ticket'}
                      and type(payload['choice']) is int and type(payload['ticket']) is int):
                    state = TIMED_LYRICS.request(media_id=snapshot.media.stable_id,
                                                 choice=payload['choice'], ticket=payload['ticket'])
                else:
                    raise ValueError('Invalid lyrics selection.')
            else:
                expected = {'media_id', 'refresh' if action == 'lyrics.request' else 'offset_ms'}
                if action == 'lyrics.request' and 'extras' in payload:
                    expected.add('extras')
                    if type(payload['extras']) is not bool:
                        raise ValueError('Invalid lyrics source preference.')
                if set(payload) != expected or not snapshot.media \
                        or payload.get('media_id') != snapshot.media.stable_id:
                    raise ValueError('Current media changed; request lyrics again')
                if action == 'lyrics.request':
                    if type(payload.get('refresh')) is not bool:
                        raise ValueError('Invalid lyrics refresh request')
                    _ensure_media_playable(snapshot.media)
                    state = TIMED_LYRICS.request(
                        media_id=snapshot.media.stable_id, refresh=cast(bool, payload['refresh']),
                        extras=cast(bool | None, payload.get('extras')),
                    )
                else:
                    state = TIMED_LYRICS.set_offset(snapshot.media.stable_id, payload.get('offset_ms'))
            DESKTOP_CONTROL.emit('lyrics', state)
            return {'ok': True}
        except (ValueError, PlaybackBlockedError) as error:
            return {'ok': False, 'error': str(error)}
        except Exception:
            return {'ok': False, 'error': 'Lyrics are unavailable'}
    if action in {'discovery.begin', 'discovery.choose', 'discovery.cancel'}:
        request_id = payload.get('request_id')
        if not isinstance(request_id, str) or not re.fullmatch(r'[0-9a-f]{32}', request_id):
            return {'ok': False, 'error': 'Release selection request is invalid'}
        try:
            if action == 'discovery.begin':
                item_id = payload.get('item_id')
                if (set(payload) not in ({'request_id', 'item_id'}, {'request_id', 'item_id', 'page'})
                        or not isinstance(item_id, str)):
                    raise ValueError('Release selection request is invalid')
                if 'page' in payload:
                    page = payload['page']
                    if type(page) is not int:
                        raise ValueError('Release selection request is invalid')
                    DISCOVERY.begin(item_id, request_id, page=page)
                else:
                    DISCOVERY.begin(item_id, request_id)
            elif action == 'discovery.choose':
                revision, choice_id, intent = payload.get('revision'), payload.get('choice_id'), payload.get('intent')
                if (
                    set(payload) != {'request_id', 'revision', 'choice_id', 'intent'}
                    or type(revision) is not int or not isinstance(choice_id, str) or not isinstance(intent, str)
                ):
                    raise ValueError('Release selection request is invalid')
                DISCOVERY.choose(request_id, revision, choice_id, intent)
            else:
                if set(payload) != {'request_id'}:
                    raise ValueError('Release selection request is invalid')
                DISCOVERY.cancel(request_id)
        except Exception:
            return {'ok': False, 'error': 'Selection unavailable or changed; find versions again'}
        return {'ok': True}

    if action in {'strudel.open', 'strudel.save', 'strudel.delete', 'strudel.preview'}:
        try:
            if action == 'strudel.open':
                if payload:
                    raise StrudelProjectError('Strudel editor request is invalid')
                _emit_strudel_projects(open_requested=True)
            elif action == 'strudel.save':
                if set(payload) != {'project_id', 'name', 'code', 'preview_seconds', 'revision'}:
                    raise StrudelProjectError('Project save request is invalid')
                project_id = payload.get('project_id')
                revision = payload.get('revision')
                if project_id is not None and not isinstance(project_id, str):
                    raise StrudelProjectError('Project identity is invalid')
                project = STRUDEL_PROJECTS.save(
                    project_id=cast(str | None, project_id),
                    name=payload.get('name'),
                    code=payload.get('code'),
                    preview_seconds=payload.get('preview_seconds'),
                    expected_revision=revision,
                )
                _emit_strudel_projects(selected_id=project.project_id)
            elif action == 'strudel.delete':
                if set(payload) != {'project_id', 'revision'}:
                    raise StrudelProjectError('Project deletion request is invalid')
                STRUDEL_PROJECTS.delete(payload.get('project_id'), payload.get('revision'))
                _emit_strudel_projects()
            else:
                if COMMAND_BUSY.is_set():
                    raise StrudelProjectError('Another command is active; try the preview again')
                project = _play_strudel_preview(payload)
                _emit_strudel_projects(selected_id=project.project_id)
            return {'ok': True}
        except (OSError, StrudelProjectError) as error:
            return {'ok': False, 'error': str(error)}
        except Exception:
            return {'ok': False, 'error': 'Strudel project operation failed'}

    if action == 'homepage.open':
        if payload:
            return {'ok': False, 'error': 'Homepage request is invalid'}
        projection = HOMEPAGE.snapshot()
        DESKTOP_CONTROL.emit('homepage', {**projection, 'open_requested': True})
        return {'ok': True}

    if action == 'homepage.refresh':
        if payload:
            return {'ok': False, 'error': 'Homepage request is invalid'}
        if not HOMEPAGE.snapshot()['online_enabled']:
            return {'ok': False, 'error': 'Enable online discovery before refreshing'}
        if not HOMEPAGE.refresh_async():
            return {'ok': False, 'error': 'Homepage refresh is unavailable'}
        return {'ok': True}

    if action == 'homepage.configure':
        if set(payload) != {'setting', 'enabled'}:
            return {'ok': False, 'error': 'Homepage setting is invalid'}
        setting = payload.get('setting')
        enabled = payload.get('enabled')
        if not isinstance(setting, str) or setting not in {'startup', 'online'} or type(enabled) is not bool:
            return {'ok': False, 'error': 'Homepage setting is invalid'}
        try:
            if setting == 'startup':
                _persist_homepage_configuration(show_on_startup=enabled)
            else:
                _persist_homepage_configuration(online_enabled=enabled)
        except Exception:
            return {'ok': False, 'error': 'Could not update homepage settings'}
        return {'ok': True}

    if action == 'artwork.configure':
        enabled = payload.get('enabled')
        if set(payload) != {'enabled'} or type(enabled) is not bool:
            return {'ok': False, 'error': 'Artwork setting is invalid'}
        try:
            _persist_artwork_configuration(enabled)
        except Exception:
            return {'ok': False, 'error': 'Could not update artwork settings'}
        return {'ok': True}

    if action == 'artwork.download':
        global _COVER_LOOKUP
        snapshot = vas.controller.snapshot()
        media = snapshot.media
        if (set(payload) != {'media_id'} or not media or not media.stable_id
                or payload.get('media_id') != media.stable_id or _is_media_blocked(media)):
            return {'ok': False, 'error': 'Current media changed or is unavailable'}
        try:
            from mariana.cover_lookup import CoverLookup
            from dataclasses import replace as copy_media
            if globals().get('_COVER_LOOKUP') is None:
                _COVER_LOOKUP = CoverLookup(IDENTITY, RUNTIME_PATHS.state('artwork-originals'))
            target = copy_media(media, duration=media.duration or snapshot.duration,
                                resolver_data={}, chapters=[])
            if ARTWORK.download_current(target, _COVER_LOOKUP) is None:
                return {'ok': False, 'error': 'Artwork is loading or the current item changed'}
            return {'ok': True}
        except Exception:
            return {'ok': False, 'error': 'Could not start cover lookup'}

    if action == 'artwork.show':
        fetch = payload.get('fetch')
        expected_media_id = payload.get('media_id')
        if (
            set(payload) != {'fetch', 'media_id'}
            or type(fetch) is not bool
            or not isinstance(expected_media_id, str)
            or not expected_media_id
        ):
            return {'ok': False, 'error': 'Artwork request is invalid'}
        try:
            _show_current_artwork(
                fetch=fetch,
                desktop=True,
                expected_media_id=expected_media_id,
            )
        except Exception as error:
            safe_error = str(error)
            if safe_error not in {
                'No media is currently active',
                'Current media changed; try again',
                'Current media has no supported provider artwork to fetch',
            }:
                safe_error = 'Current artwork is unavailable'
            return {'ok': False, 'error': safe_error}
        return {'ok': True}

    if action == 'autocomplete.catalog':
        allowed_fields = {'include_compatibility', 'typed_prefix'}
        if not set(payload).issubset(allowed_fields):
            return {'ok': False, 'error': 'Command catalog request is invalid'}
        include_compatibility = payload.get('include_compatibility', False)
        typed_prefix = payload.get('typed_prefix', '')
        if type(include_compatibility) is not bool or not isinstance(typed_prefix, str):
            return {'ok': False, 'error': 'Command catalog request is invalid'}
        if len(typed_prefix) > 64 or any(
            ord(character) < 32 or ord(character) == 127 for character in typed_prefix
        ):
            return {'ok': False, 'error': 'Command catalog request is invalid'}
        return {
            'ok': True,
            'catalog': {
                'schema_version': 1,
                'entries': serialize_command_catalog(
                    include_compatibility=include_compatibility,
                    typed_prefix=typed_prefix,
                ),
            },
        }

    if action == 'playback.crossfade':
        try:
            if set(payload) != {'seconds'}:
                raise ValueError('Invalid crossfade request')
            _set_crossfade_seconds(payload.get('seconds'))
            return {'ok': True}
        except ValueError as error:
            return {'ok': False, 'error': str(error)}
        except Exception:
            return {'ok': False, 'error': 'Could not update crossfade settings'}
    if action in {'download.status', 'download.current'}:
        try:
            if action == 'download.status':
                if payload:
                    raise DownloadError('Invalid download status request')
            else:
                if set(payload) != {'media_id', 'format'} or payload.get('format') not in {'mp3', 'mp4'}:
                    raise DownloadError('Invalid download request')
                snapshot = vas.controller.snapshot()
                projection = project_playback_status(snapshot)
                if not snapshot.media or payload.get('media_id') != projection.media_id:
                    raise DownloadError('Current media changed; try again')
                if not projection.finite or projection.live:
                    raise DownloadError('Live or unknown-duration media cannot be downloaded as a finite item')
                if not snapshot.media.capabilities.downloadable:
                    raise DownloadError('The active media is not downloadable')
                _ensure_media_playable(snapshot.media)
                DESKTOP_DOWNLOADS.start(snapshot.media, str(payload['format']))
            DESKTOP_CONTROL.emit('desktop-download', {'jobs': DESKTOP_DOWNLOADS.status()})
            return {'ok': True}
        except (DownloadError, DownloadJobError, PlaybackBlockedError) as error:
            return {'ok': False, 'error': str(error)}
        except Exception:
            return {'ok': False, 'error': 'Download is unavailable'}
    if action in {'video.status', 'video.configure', 'video.captions', 'video.audio-offset', 'video.filter'}:
        try:
            if action == 'video.status':
                if payload:
                    raise VideoUnavailable('Invalid video status request')
                state = VIDEO.status()
            elif action == 'video.configure':
                if set(payload) != {'media_id', 'mode'} or payload.get('mode') not in {'audio', 'video'}:
                    raise VideoUnavailable('Invalid video presentation request')
                snapshot = vas.controller.snapshot()
                if not payload.get('media_id') or payload['media_id'] != project_playback_status(snapshot).media_id:
                    raise VideoUnavailable('Current media changed; try again')
                _ensure_media_playable(snapshot.media)
                state = VIDEO.request(str(payload['mode']), expected_media=snapshot.media)
            elif action == 'video.captions':
                operation = payload.get('operation')
                value = payload.get('value')
                expected = {'media_id', 'operation'}
                if operation in {'load', 'replace'}:
                    expected.add('path')
                elif operation in {'shift', 'set-offset'}:
                    expected.add('value')
                elif operation == 'select':
                    expected.update({'track_id', 'revision'})
                elif operation == 'languages':
                    expected.add('languages')
                if set(payload) != expected or operation not in {
                    'load', 'replace', 'on', 'off', 'clear', 'shift', 'set-offset', 'select', 'languages', 'auto',
                } or (operation in {'shift', 'set-offset'} and type(value) is not int):
                    raise CaptionError('Invalid caption request')
                snapshot = vas.controller.snapshot()
                if not payload.get('media_id') or payload['media_id'] != project_playback_status(snapshot).media_id:
                    raise VideoUnavailable('Current media changed; try again')
                if operation == 'select':
                    track_id, revision = payload.get('track_id'), payload.get('revision')
                    if not isinstance(track_id, str) or not re.fullmatch(r'[a-f0-9]{32}', track_id) or type(revision) is not int:
                        raise CaptionError('Invalid caption selection')
                    state = VIDEO.select_caption(track_id, revision, expected_media=snapshot.media)
                elif operation == 'languages':
                    languages = payload.get('languages')
                    if not isinstance(languages, list) or any(not isinstance(item, str) for item in languages):
                        raise CaptionError('Invalid caption language preferences')
                    state = VIDEO.set_caption_languages(languages)
                elif operation == 'auto':
                    state = VIDEO.caption_automatic(expected_media=snapshot.media)
                elif operation in {'load', 'replace'}:
                    path = payload.get('path')
                    if not isinstance(path, str) or not path:
                        raise CaptionError('Caption path is invalid')
                    state = VIDEO.load_captions(path, replace=operation == 'replace', expected_media=snapshot.media)
                else:
                    state = VIDEO.configure_captions(
                        str(operation), cast(int, value) if 'value' in payload else None,
                        expected_media=snapshot.media,
                    )
            elif action == 'video.filter':
                preset, threshold = payload.get('preset'), payload.get('threshold')
                if (set(payload) not in ({'media_id', 'preset'}, {'media_id', 'preset', 'threshold'})
                        or not isinstance(preset, str) or ('threshold' in payload and type(threshold) is not int)):
                    raise VideoUnavailable('Invalid video filter request')
                snapshot = vas.controller.snapshot()
                if not payload.get('media_id') or payload['media_id'] != project_playback_status(snapshot).media_id:
                    raise VideoUnavailable('Current media changed; try again')
                _ensure_media_playable(snapshot.media)
                state = VIDEO.configure_filter(preset, threshold, expected_media=snapshot.media)
            else:
                value = payload.get('value')
                relative = payload.get('relative')
                if set(payload) != {'media_id', 'value', 'relative'} or type(value) is not int \
                        or type(relative) is not bool:
                    raise VideoUnavailable('Invalid audio synchronization request')
                snapshot = vas.controller.snapshot()
                if not payload.get('media_id') or payload['media_id'] != project_playback_status(snapshot).media_id:
                    raise VideoUnavailable('Current media changed; try again')
                state = VIDEO.configure_audio_offset(
                    cast(int, value), relative=cast(bool, relative), expected_media=snapshot.media,
                )
            DESKTOP_CONTROL.emit('video', VIDEO.host_status())
            return {'ok': True}
        except (CaptionError, VideoUnavailable, PlaybackBlockedError) as error:
            return {'ok': False, 'error': str(error)}
        except Exception:
            return {'ok': False, 'error': 'Local video is unavailable'}
    if action in {'equalizer.status', 'equalizer.configure'}:
        try:
            if action == 'equalizer.status':
                if payload:
                    raise ValueError('Invalid equalizer request')
                state = EQUALIZER.status()
            else:
                if 'revision' not in payload:
                    raise ValueError('Equalizer revision is required')
                state = EQUALIZER.apply(payload)
            DESKTOP_CONTROL.emit('equalizer', state)
            return {'ok': True}
        except ValueError as error:
            return {'ok': False, 'error': str(error)}
        except Exception:
            return {'ok': False, 'error': 'Could not update equalizer settings'}

    if action == 'playback.seek':
        action_origin = payload.get('origin', 'desktop')
        if not isinstance(action_origin, str) or action_origin not in {'desktop', 'mini-player', 'cli', 'web'}:
            return {'ok': False, 'error': 'Playback action origin is invalid'}
        expected_media_id = payload.get('media_id')
        if not isinstance(expected_media_id, str) or not expected_media_id:
            return {'ok': False, 'error': 'Playback target is unavailable'}
        raw_target = payload.get('target_seconds')
        if isinstance(raw_target, bool) or not isinstance(raw_target, (int, float)):
            return {'ok': False, 'error': 'Seek target is invalid'}
        target = float(raw_target)
        if not math.isfinite(target) or target < 0:
            return {'ok': False, 'error': 'Seek target is invalid'}

        snapshot = vas.controller.snapshot()
        if snapshot.media is None or snapshot.media.stable_id != expected_media_id:
            return {'ok': False, 'error': 'Current media changed; try again'}
        if _is_media_blocked(snapshot.media):
            return {'ok': False, 'error': 'Playback is blocked for this media'}
        if snapshot.state not in {PlaybackState.PLAYING, PlaybackState.PAUSED}:
            return {'ok': False, 'error': 'Seek is unavailable in the current state'}
        capabilities = snapshot.media.capabilities
        duration = snapshot.duration
        if (
            not capabilities.finite
            or capabilities.live
            or not capabilities.seekable
            or isinstance(duration, bool)
            or not isinstance(duration, (int, float))
            or not math.isfinite(float(duration))
            or float(duration) <= 0
        ):
            return {'ok': False, 'error': 'Current media is not seekable'}

        try:
            vas.controller.seek(min(target, float(duration)), origin=action_origin)
        except Exception:
            return {'ok': False, 'error': 'Could not seek playback'}
        DESKTOP_CONTROL.emit('playback', _playback_status_projection().to_dict())
        return {'ok': True}

    if action == 'playback.start-queue':
        if payload or COMMAND_BUSY.is_set() or not FOCUS_MODE.allows_command(['queue', 'jump', '1']):
            return {'ok': False, 'error': 'Starting the queue is unavailable right now.'}
        if vas.controller.snapshot().state.value not in ('idle', 'failed'):
            return {'ok': False, 'error': 'Playback changed. Try again.'}
        items = QUEUE.items()
        if not items:
            return {'ok': False, 'error': 'Choose a recording from Library first.'}
        try:
            _ensure_media_playable(items[0].media)
            _play_queue_item(QUEUE.jump(0))
            DESKTOP_CONTROL.emit('playback', _playback_status_projection().to_dict())
            return {'ok': True}
        except Exception:
            return {'ok': False, 'error': 'Could not start the queue.'}

    if action == 'playback.replay':
        media_id = payload.get('media_id')
        if set(payload) != {'media_id'} or not isinstance(media_id, str) or not media_id:
            return {'ok': False, 'error': 'Playback target is unavailable'}
        if not FOCUS_MODE.allows_command(['..']):
            return {'ok': False, 'error': 'Replay is restricted in Focus mode'}
        try:
            restart_command([], start_playing=True, expected_media_id=media_id)
        except ValueError as error:
            return {'ok': False, 'error': str(error)}
        DESKTOP_CONTROL.emit('playback', _playback_status_projection().to_dict())
        return {'ok': True}

    playback_actions = {
        'playback.play': 'play',
        'playback.pause': 'pause',
        'playback.previous': 'previous',
        'playback.next': 'next',
    }
    if action in playback_actions:
        action_origin = payload.get('origin', 'desktop')
        if not isinstance(action_origin, str) or action_origin not in {'desktop', 'mini-player', 'web'}:
            return {'ok': False, 'error': 'Playback action origin is invalid'}
        expected_media_id = payload.get('media_id')
        if not isinstance(expected_media_id, str) or not expected_media_id:
            return {'ok': False, 'error': 'Playback target is unavailable'}
        snapshot = vas.controller.snapshot()
        if snapshot.media is None or snapshot.media.stable_id != expected_media_id:
            return {'ok': False, 'error': 'Current media changed; try again'}
        if _is_media_blocked(snapshot.media):
            return {'ok': False, 'error': 'Playback is blocked for this media'}
        operation = playback_actions[action]
        try:
            if operation == 'play':
                if snapshot.state != PlaybackState.PAUSED:
                    return {'ok': False, 'error': 'Play is unavailable in the current state'}
                playpausetoggle(softtoggle=False, action_origin=action_origin)
                if vas.controller.snapshot().state != PlaybackState.PLAYING:
                    return {'ok': False, 'error': 'Could not resume playback'}
            elif operation == 'pause':
                if snapshot.state not in {PlaybackState.PLAYING, PlaybackState.CROSSFADING}:
                    return {'ok': False, 'error': 'Pause is unavailable in the current state'}
                playpausetoggle(softtoggle=False, action_origin=action_origin)
                if vas.controller.snapshot().state != PlaybackState.PAUSED:
                    return {'ok': False, 'error': 'Could not pause playback'}
            elif _step_queue_playback(operation) is None:
                return {'ok': False, 'error': f'No {operation} queue item is available'}
        except Exception:
            return {'ok': False, 'error': 'Could not apply playback control'}
        DESKTOP_CONTROL.emit('playback', _playback_status_projection().to_dict())
        return {'ok': True}

    if action not in {'favorite.toggle', 'rating.set'}:
        return {'ok': False, 'error': 'Unsupported desktop control request'}
    expected_media_id = payload.get('media_id')
    if not isinstance(expected_media_id, str) or not expected_media_id:
        return {'ok': False, 'error': 'Rating target is unavailable'}

    snapshot = vas.controller.snapshot()
    if snapshot.media is None or snapshot.media.stable_id != expected_media_id:
        return {'ok': False, 'error': 'Current media changed; try again'}
    status = _favorite_status_projection(snapshot.media)
    if not status.toggle_enabled:
        return {
            'ok': False,
            'error': status.unavailable_reason or 'Rating is unavailable',
        }
    media = _preference_media(snapshot.media)
    if media is None:
        return {'ok': False, 'error': 'Rating target is unavailable'}
    try:
        if action == 'rating.set':
            rating = payload.get('rating')
            if (
                set(payload) != {'media_id', 'rating'}
                or isinstance(rating, bool)
                or not isinstance(rating, int)
                or not 0 <= rating <= 5
            ):
                return {'ok': False, 'error': 'Rating must be a whole number from 0 to 5'}
            PREFERENCES.set_rating(media, rating)
        else:
            if set(payload) != {'media_id'}:
                return {'ok': False, 'error': 'Rating request is invalid'}
            PREFERENCES.toggle(media, PreferenceState.FAVORITE)
    except Exception:
        return {'ok': False, 'error': 'Could not update rating'}

    # Publish the complete authoritative projection before acknowledging the request.
    DESKTOP_CONTROL.emit('playback', _playback_status_projection().to_dict())
    return {'ok': True}


def _paired_companion():
    """Import optional pairing infrastructure only after an explicit command."""
    global PAIRED_COMPANION
    if PAIRED_COMPANION is None:
        from mariana.paired_companion import PairedCompanion

        PAIRED_COMPANION = PairedCompanion(
            RUNTIME_PATHS.state('paired-desktops'), snapshot=lambda: vas.controller.snapshot(),
        )
    return PAIRED_COMPANION


def _close_paired_companion():
    if PAIRED_COMPANION is not None:
        return PAIRED_COMPANION.close()
    return True


def jam_command(arguments):
    from mariana.jams import run
    if len(arguments) == 2 and arguments[0].casefold() == 'send':
        snap = vas.controller.snapshot()
        if (not snap.media or not snap.media.title
                or snap.state not in {PlaybackState.PLAYING, PlaybackState.PAUSED}):
            raise ValueError('Load a titled track first.')
        action = 'play' if snap.state == PlaybackState.PLAYING else 'pause'
        arguments = ['cue', arguments[1], action, str(snap.position), snap.media.title]
    operation = arguments[0].casefold() if arguments else 'help'
    apply = operation in {'apply', 'sync'}
    result = run(['current', *arguments[1:]] if operation == 'apply' else arguments)
    cue = result.get('cue')
    if apply and cue:
        snap = vas.controller.snapshot()
        if not snap.media or snap.media.title != cue['title']:
            raise ValueError('Load the matching track first: ' + cue['title'])
        if not snap.duration or cue['seconds'] > snap.duration:
            raise ValueError('The loaded track cannot seek to this position.')
        target = {'media_id': snap.media.stable_id}
        response = _desktop_control_request('playback.seek', {**target, 'target_seconds': cue['seconds'], 'origin': 'cli'})
        if not response.get('ok'):
            raise ValueError(response.get('error', 'Could not seek'))
        state = vas.controller.snapshot().state
        if ((cue['action'] == 'play' and state == PlaybackState.PAUSED)
                or (cue['action'] == 'pause' and state == PlaybackState.PLAYING)):
            response = _desktop_control_request('playback.' + cue['action'], target)
            if not response.get('ok'):
                raise ValueError(response.get('error', 'Could not change playback'))
    IPrint(result['message'], visible=visible)


def fanroom_command(arguments):
    from mariana.fanrooms import run
    IPrint(run(arguments), visible=visible)


def room_command(arguments):
    """Explicit, read-only desktop pairing; slow operations run off the CLI."""
    from mariana.paired_trust import PairingError

    operation = arguments[0].casefold() if arguments else 'status'
    values = arguments[1:]
    if operation == 'help' and not values:
        return help_command(['room'])
    if operation == 'status' and not values:
        result = _paired_companion().status()
    else:
        arities = {
            'host': (1, 2), 'stop': (0,), 'invite': (1,), 'requests': (0,),
            'approve': (2,), 'reject': (1,), 'devices': (0,), 'revoke': (1,),
            'connect': (2, 3), 'poll': (0,), 'now': (0,), 'cancel': (0,), 'disconnect': (0,),
        }
        if operation not in arities or len(values) not in arities[operation]:
            raise ValueError('Usage: room <operation> [arguments]; run help room for exact forms')
        prepared = list(values)
        if operation == 'host':
            try:
                port = int(values[1]) if len(values) == 2 else 0
            except ValueError:
                raise ValueError('Room port must be a whole number from 0 to 65535') from None
            if not 0 <= port <= 65535:
                raise ValueError('Room port must be a whole number from 0 to 65535')
            prepared = [values[0], port]
        elif operation == 'connect' and len(values) == 2:
            prepared.append('Mariana desktop')
        try:
            result = _paired_companion().submit(operation, *prepared)
        except PairingError as error:
            raise ValueError(str(error)) from None
    IPrint(json.dumps(result, ensure_ascii=False, indent=2), visible=visible)
    if result.get('state') in {'pending', 'working'}:
        IPrint('Use room status for the result. Playback and terminal input remain available.', visible=visible)
    return result



def session_command(arguments):
    """Explicit local recording and verified replay through the existing player."""
    global _SESSION_LAST_SETTINGS
    operation = arguments[0].casefold() if arguments else 'status'
    if operation == 'status' and len(arguments) <= 1:
        result = SESSIONS.status()
    elif operation == 'list' and len(arguments) == 1:
        directory = RUNTIME_PATHS.state('sessions')
        names = sorted(path.stem for path in directory.glob('*.jsonl')
                       if re.fullmatch(r'[A-Za-z0-9_-]{1,64}', path.stem)) if directory.is_dir() else []
        IPrint('\n'.join(names[:512]) or 'No local session recipes.', visible=visible)
        return names[:512]
    elif operation == 'inspect' and len(arguments) == 2:
        result = SESSIONS.inspect(arguments[1])
    elif operation == 'stop' and len(arguments) == 1:
        complete = SESSIONS.stop_replay() if SESSIONS.status()['replay_active'] else SESSIONS.stop()
        result = SESSIONS.status()
        result['flushed'] = complete
    elif operation == 'seek' and len(arguments) == 2:
        seconds = parse_region_time(arguments[1])
        result = SESSIONS.seek_replay(round(seconds * 1000), active_only=True)
    elif operation in {'record', 'play'}:
        confirmed, values = _confirmation_bypass(arguments[1:])
        if len(values) != 1 or (operation == 'record' and confirmed):
            raise RecipeError('Usage: session record <name> | session play <name> [--yes]')
        focus_active = bool(
            getattr(getattr(globals().get('FOCUS_MODE'), 'state', None), 'active', False)
        )
        if SLEEP_TIMER.status().active or STATION.session() is not None or focus_active:
            raise RecipeError('Stop the sleep timer, station, and Focus session before using session recipes')
        if _LOOP_OVERRIDE['mode'] != 'off' or _STEM_SELECTION['names']:
            raise RecipeError('Disable loop and stem monitoring before using session recipes')
        if operation == 'play':
            if not confirmed and not _confirm_action(
                'Replay replaces the current queue and playback, including recorded ReplayGain settings. Continue?',
            ):
                return None
            result = SESSIONS.replay(values[0])
            _close_dj()
        else:
            snapshot = vas.controller.snapshot()
            if snapshot.state not in {
                PlaybackState.IDLE, PlaybackState.PLAYING, PlaybackState.PAUSED, PlaybackState.CROSSFADING,
            }:
                raise RecipeError('Wait until playback is ready before starting a recording')
            queue = QUEUE.export_snapshot()
            settings = _session_settings(queue['state'])
            result = SESSIONS.start(
                values[0], initial_media_id=snapshot.media.stable_id if snapshot.media else None,
                initial_playback_session_id=snapshot.session_id, position_ms=round(snapshot.position * 1000),
                playing=snapshot.state in {PlaybackState.PLAYING, PlaybackState.CROSSFADING},
                queue_snapshot=queue, settings=settings,
            )
            _SESSION_LAST_SETTINGS = settings
    else:
        raise RecipeError(
            'Usage: session [status|list|record <name>|stop|inspect <name>|play <name> [--yes]|seek <time>]'
        )
    IPrint(json.dumps(result, ensure_ascii=False, indent=2), visible=visible)
    return result


def chapters_command(parameters: list[str]) -> None:
    """Inspect chapters or navigate through the identity-bound playback boundary."""
    usage = 'Usage: chapters [list|liked|like [N]|unlike [N]|current|show [N]|find <text>|N|goto N|next|prev|first|last|restart|+N|-N|help]'
    values = [value.casefold() for value in parameters]
    action = values[0] if values else 'list'
    if action in {'help', '--help', '-h'}:
        IPrint(usage, visible=visible)
        IPrint('chapter is an alias. Numbers are 1-based; + / - and next / prev move one chapter; +3 or + 3 moves three.', visible=visible)
        IPrint('show inspects the current chapter; show N inspects another. find only filters the list.', visible=visible)
        IPrint('Jumps preserve pause state and do not wrap. restart returns to the current chapter start; preferred bounds still apply.', visible=visible)
        return
    if action in {'+', '-'} and len(values) == 2 and re.fullmatch(r'[0-9]{1,6}', values[1]):
        action += values[1]
        values = [action]
    number = r'[1-9][0-9]{0,5}'
    valid = (
        (action == 'liked' and len(values) == 1)
        or (action in {'like', 'unlike'} and (len(values) == 1 or (len(values) == 2 and re.fullmatch(number, values[1]))))
        or (len(values) <= 1 and (action in {'list', 'current', 'show', 'next', 'prev', 'previous', 'first', 'last', 'restart', '+', '-'}
                              or re.fullmatch(r'[+-]?' + number, action)))
        or (len(values) == 2 and action in {'goto', 'show'} and re.fullmatch(number, values[1]))
        or (len(values) >= 2 and action == 'find')
    )
    if not valid:
        IPrint(usage, visible=visible)
        return
    status = _playback_status_projection()
    if status.media_id is None:
        IPrint('No active media.', visible=visible)
        return
    if not status.chapter_markers:
        IPrint('No chapter timeline is available for the current media.', visible=visible)
        return
    markers = status.chapter_markers
    current = next((marker for marker in markers if marker.current), None)
    if action == 'liked':
        liked = [f'{m.index}  {m.title}' for m in markers if m.liked]
        IPrint('\n'.join(liked) or 'No liked chapters on this recording.', visible=visible)
        return
    if action in {'like', 'unlike'}:
        target = current if len(values) == 1 else next((m for m in markers if m.index == int(values[1])), None)
        if target is None:
            IPrint('Choose a chapter number from chapters list.', visible=visible)
            return
        reply = _desktop_control_request('chapter.like', {'media_id': status.media_id,
            'start': target.start_time, 'liked': action == 'like'})
        message = ('Liked' if action == 'like' else 'Unliked') + f' chapter {target.index} · {target.title}'
        IPrint(message if reply.get('ok') else reply['error'], visible=visible)
        return
    if action == 'find':
        query = ' '.join(parameters[1:]).casefold()
        markers = [marker for marker in markers if query in marker.title.casefold()]
        if not markers:
            IPrint('No matching chapters.', visible=visible)
            return
    elif action not in {'list', 'current'}:
        target_index = None
        if action in {'show', 'goto'} and len(values) == 2:
            target_index = int(values[1])
        elif action in {'first', 'last'}:
            target_index = markers[0 if action == 'first' else -1].index
        elif re.fullmatch(number, action):
            target_index = int(action)
        elif action in {'next', '+'}:
            target_index = next((marker.index for marker in markers if marker.start_time > status.position_seconds), None)
        elif action in {'prev', 'previous', '-'}:
            anchor = current.start_time if current else status.position_seconds
            target_index = next((marker.index for marker in reversed(markers) if marker.start_time < anchor), None)
        elif current:
            target_index = current.index if action in {'show', 'restart'} else current.index + int(action)
        else:
            IPrint('No current chapter at this position. Use chapters N or chapters next/prev.', visible=visible)
            return
        selected = next((marker for marker in markers if marker.index == target_index), None)
        if selected is None:
            IPrint('No chapter in that direction or at that number; chapter jumps do not wrap.', visible=visible)
            return
        if action == 'show':
            markers = [selected]
        else:
            start = status.region.start_seconds or 0.0
            end = status.region.end_seconds
            target = max(selected.start_time, start)
            if selected.end_time <= start or (end is not None and target >= end):
                IPrint('That chapter is outside the preferred play region.', visible=visible)
                return
            result = _desktop_control_request(
                'playback.seek',
                {'media_id': status.media_id, 'target_seconds': target, 'origin': 'cli'},
            )
            if not result.get('ok'):
                IPrint(str(result.get('error', 'Could not seek playback')), visible=visible)
                return
            IPrint(f'Chapter {selected.index}: {selected.title} — seeking to {_status_time(target)}', visible=visible)
            return
    IPrint(f'Chapters: {_status_media_label(status)} [{_status_source_label(status)}]', visible=visible)
    rows = [
        (
            marker.index,
            '*' if marker.current else '',
            _status_time(marker.start_time),
            _status_time(marker.end_time),
            _status_time(marker.end_time - marker.start_time),
            marker.title,
        )
        for marker in markers
    ]
    IPrint(tbl(rows, headers=('#', 'Now', 'Start', 'End', 'Duration', 'Chapter'), tablefmt='plain'), visible=visible)
    IPrint('* marks the current chapter. chapters N jumps; chapters help lists navigation and inspection commands.', visible=visible)


def captions_command(parameters: list[str]) -> None:
    """Manage the bounded caption track for the active video presentation."""
    usage = ('Usage: captions [status|tracks|select <number>|auto|language [auto|codes...]|'
             'load <file>|replace <file>|on|off|clear|offset <ms>|shift <signed-ms>]')
    action = parameters[0].casefold() if parameters else 'status'
    snapshot = vas.controller.snapshot()
    try:
        if (origin := paired_picture.browser()) is not None:
            IPrint(paired_picture.caption_command(origin, parameters), visible=visible)
            return
        if (not parameters) or (action in {'status', 'show'} and len(parameters) == 1):
            state = cast(dict[str, object], VIDEO.status()['captions'])
        elif action == 'tracks' and len(parameters) == 1:
            state = cast(dict[str, object], VIDEO.status()['captions'])
            tracks = cast(list[dict], state.get('tracks', []))
            for index, track in enumerate(tracks, 1):
                selected = '*' if track['id'] == state.get('selected_id') else ' '
                flags = ', '.join(flag for flag in ('default', 'forced') if track.get(flag))
                IPrint(f"{selected} {index}. {track['label']} | {track['source']} | {track['codec']}"
                       f"{f' | {flags}' if flags else ''}", visible=visible)
            if not tracks:
                IPrint('No caption tracks listed for the current media. Open video and let discovery complete, '
                       'or load a subtitle file explicitly.', visible=visible)
        elif action == 'select' and len(parameters) == 2 and re.fullmatch(r'\d{1,2}', parameters[1]):
            current = cast(dict, VIDEO.status()['captions'])
            tracks = current.get('tracks', [])
            index = int(parameters[1]) - 1
            if not 0 <= index < len(tracks):
                raise CaptionError('Choose a number from captions tracks')
            state = cast(dict, VIDEO.select_caption(tracks[index]['id'], current['revision'],
                                                   expected_media=snapshot.media)['captions'])
        elif action == 'auto' and len(parameters) == 1:
            state = cast(dict, VIDEO.caption_automatic(expected_media=snapshot.media)['captions'])
        elif action == 'language':
            languages = [] if parameters[1:] == ['auto'] else parameters[1:]
            state = cast(dict, (VIDEO.set_caption_languages(languages) if len(parameters) > 1
                               else VIDEO.status())['captions'])
        elif action in {'load', 'replace'} and len(parameters) >= 2:
            state = cast(dict[str, object], VIDEO.load_captions(
                ' '.join(parameters[1:]), replace=action == 'replace', expected_media=snapshot.media,
            )['captions'])
        elif action in {'on', 'off', 'clear'} and len(parameters) == 1:
            state = cast(dict[str, object], VIDEO.configure_captions(
                action, expected_media=snapshot.media,
            )['captions'])
        elif action in {'offset', 'shift'} and len(parameters) == 2 and re.fullmatch(r'[+-]?\d{1,6}', parameters[1]):
            state = cast(dict[str, object], VIDEO.configure_captions(
                'set-offset' if action == 'offset' else 'shift', int(parameters[1]), expected_media=snapshot.media,
            )['captions'])
        else:
            raise CaptionError(usage)
        DESKTOP_CONTROL.emit('video', VIDEO.host_status())
        available = state.get('available') is True
        enabled_value = state.get('enabled') is True
        label = state.get('label')
        source = state.get('source')
        offset = state.get('offset_ms')
        languages = cast(list[str], state.get('preferred_languages', []))
        if action in {'status', 'show', 'tracks', 'language', 'auto'}:
            IPrint(f"Caption languages: {', '.join(languages) or 'automatic'}", visible=visible)
        if state.get('message'):
            IPrint(str(state['message']), visible=visible)
        if state.get('auto_status') == 'loading':
            IPrint('Caption selection is loading in the background; playback continues.', visible=visible)
        if available and isinstance(label, str) and type(offset) is int:
            enabled = 'on' if enabled_value else 'off'
            source_text = f" | {source}" if source in {'manual', 'sidecar', 'embedded'} else ''
            IPrint(
                f"Captions: {enabled} | {label}{source_text} | offset {offset:+d} ms",
                visible=visible,
            )
        else:
            automatic = state.get('auto_status')
            suffix = ' (checking local media)' if automatic == 'loading' else ''
            IPrint(f'Captions: none loaded{suffix}', visible=visible)
    except (CaptionError, OSError, VideoUnavailable) as error:
        IPrint(f'Caption error: {error}', visible=visible)


def speed_command(arguments):
    if arguments and arguments != ['status']:
        if len(arguments) != 1:
            raise ValueError('Usage: speed [0.5–2|status]')
        try:
            rate = float(arguments[0])
        except ValueError:
            raise ValueError('Usage: speed [0.5–2|status]') from None
        vas.controller.set_playback_rate(rate)
    IPrint(f'Playback speed: {vas.controller.snapshot().playback_rate:g}×', visible=visible)


def avsync_command(parameters: list[str]) -> None:
    """Shift picture time against authoritative audio without touching the decoder."""
    usage = 'Usage: avsync [status|set <signed-ms>|shift <signed-ms>|reset]'
    action = parameters[0].casefold() if parameters else 'status'
    snapshot = vas.controller.snapshot()
    try:
        origin = paired_picture.browser()
        target = VIDEO if origin is None else paired_picture.active(origin)[0].player
        if (not parameters) or (action == 'status' and len(parameters) == 1):
            state = target.status()
        elif action == 'reset' and len(parameters) == 1:
            state = target.configure_audio_offset(0, expected_media=snapshot.media)
        elif action in {'set', 'shift'} and len(parameters) == 2 and re.fullmatch(r'[+-]?\d{1,5}', parameters[1]):
            state = target.configure_audio_offset(
                int(parameters[1]), relative=action == 'shift', expected_media=snapshot.media,
            )
        else:
            raise VideoUnavailable(usage)
        if origin is None:
            DESKTOP_CONTROL.emit('video', VIDEO.host_status())
        offset_value = state.get('audio_offset_ms')
        if type(offset_value) is not int:
            raise VideoUnavailable('Video synchronization status is unavailable')
        offset = offset_value
        IPrint(
            f'Video synchronization: audio {"later" if offset > 0 else "earlier" if offset < 0 else "aligned"}'
            f'{f" by {abs(offset)} ms" if offset else ""}',
            visible=visible,
        )
    except VideoUnavailable as error:
        IPrint(f'Video synchronization error: {error}', visible=visible)


def _status_time(seconds: float | int | None) -> str:
    total = max(0, int(seconds or 0))
    hours, remainder = divmod(total, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes:02d}:{seconds:02d}'


def _status_media_label(status: PlaybackStatusProjection) -> str:
    title = status.title or 'Playback'
    return f'{status.artist} — {title}' if status.artist else title


def _status_source_label(status: PlaybackStatusProjection) -> str:
    return status.source.replace('_', ' ').title() if status.source else 'Unknown source'


def _status_progress_bar(percent: float | None, width: int = 20) -> str | None:
    if percent is None:
        return None
    completed = max(0, min(width, round(width * percent / 100)))
    return f"[{'#' * completed}{'-' * (width - completed)}]"


def _status_diagnostic(status: PlaybackStatusProjection) -> str:
    if not status.safe_error:
        return ''
    if status.state != 'failed' and status.safe_error == 'Audio output reported: output underflow':
        return 'Audio warning: output buffer underrun'
    return f'Error: {status.safe_error}'


def _status_summary(status: PlaybackStatusProjection, *, detailed: bool = False) -> str:
    """Format status without exposing transport or resolver details."""
    parts = []
    if status.live:
        parts.extend(('LIVE', f'{_status_time(status.position_seconds)} elapsed'))
    elif status.duration_seconds is not None:
        bar = _status_progress_bar(status.percent)
        if bar:
            parts.append(bar)
        parts.append(
            f'{_status_time(status.position_seconds)} / {_status_time(status.duration_seconds)}'
        )
        if status.percent is not None:
            parts.append(f'{status.percent:.0f}%')
    elif status.media_id is not None:
        parts.extend((f'{_status_time(status.position_seconds)} elapsed', 'duration unknown'))

    parts.append(status.display_state)
    if status.policy.blocked:
        parts.append('playback blocked')
    if status.region.active:
        parts.append(f'region {_region_description(status.region)}')
    if status.queue_position is not None:
        parts.append(f'queue {status.queue_position}/{status.queue_count}')
    if detailed or status.live or status.duration_seconds is None:
        parts.append('seekable' if status.seekable else 'nonseekable')
    if diagnostic := _status_diagnostic(status):
        parts.append(diagnostic)
    return ' | '.join(parts)


def _status_chapter_label(chapter: PlaybackChapterProjection | None) -> str | None:
    """Format a safe projected chapter without inspecting media or resolver state."""
    if chapter is None:
        return None
    title = str(chapter.title or '').strip()
    index = chapter.index
    count = chapter.count
    position = (
        f'Ch {index}/{count}'
        if isinstance(index, int)
        and isinstance(count, int)
        and 1 <= index <= count
        else ''
    )
    if position and title:
        return f'{position} · {title}'
    return position or title or None


def _playback_status_lines(
    status: PlaybackStatusProjection,
    *,
    detailed: bool = False,
    now: bool = False,
) -> list[str]:
    """Build synchronous CLI lines for now/progress commands."""
    stopped = status.display_state == 'Stopped'
    if stopped or (status.media_id is None and status.display_state != 'Failed'):
        return ['Not playing | Stopped']

    label = _status_media_label(status)
    source = _status_source_label(status)
    summary = _status_summary(status, detailed=detailed)
    if not detailed:
        prefix = 'Now' if now else 'Progress'
        if now:
            lines = [f'{prefix}: {label} [{source}]', f'Status: {summary}']
            if chapter_label := _status_chapter_label(status.chapter):
                lines.append(
                    f'{chapter_label} '
                    f'({_status_time(status.chapter.start_time)}-{_status_time(status.chapter.end_time)})'
                )
            return lines
        line = f'{label} [{source}] | {summary}'
        if chapter_label := _status_chapter_label(status.chapter):
            line += f' | {chapter_label}'
        return [line]

    lines = [f'Title: {label}', f'Source: {source}', f'State: {status.display_state}']
    if status.live:
        lines.append(f'Progress: LIVE | {_status_time(status.position_seconds)} elapsed')
    elif status.duration_seconds is not None:
        bar = _status_progress_bar(status.percent)
        percent = f'{status.percent:.0f}%' if status.percent is not None else 'unknown'
        lines.append(
            f'Progress: {bar} {_status_time(status.position_seconds)} / '
            f'{_status_time(status.duration_seconds)} ({percent})'
        )
    else:
        lines.append(f'Progress: {_status_time(status.position_seconds)} elapsed | duration unknown')
    lines.append(f'Seekable: {"yes" if status.seekable else "no"}')
    if status.region.active:
        lines.append(f'Preferred play region: {_region_description(status.region)}')
    if status.queue_position is not None:
        lines.append(f'Queue: {status.queue_position}/{status.queue_count}')
    if chapter_label := _status_chapter_label(status.chapter):
        lines.append(
            f'{chapter_label} '
            f'({_status_time(status.chapter.start_time)}-{_status_time(status.chapter.end_time)})'
        )
    if diagnostic := _status_diagnostic(status):
        lines.append(diagnostic)
    return lines


def _print_playback_status(*, detailed: bool = False, now: bool = False) -> None:
    for line in _playback_status_lines(
        _playback_status_projection(),
        detailed=detailed,
        now=now,
    ):
        IPrint(line, visible=visible)

def save_user_data():
    global USER_DATA

    total_plays = [j for i, j in
                   USER_DATA['default_user_data']['stats']['play_count'].items()
                   if i in ['local', 'radio', 'general', 'youtube', 'redditsession']]
    total_plays = sum(total_plays)
    USER_DATA['default_user_data']['stats']['play_count']['total'] = total_plays

    write_user_data_atomic(RUNTIME_PATHS.user_data, USER_DATA)

def save_song_data():
    global currentsong_length, currentsong

    SONG_DATA = []
    with open('data/song_data.json', 'w', encoding="utf-8") as s_data_file:
        json.dump(SONG_DATA, s_data_file)

def exitplayer(sys_exit=False):
    global EXIT_INFO, APP_BOOT_START_TIME, USER_DATA, currentsong, isplaying

    IPrint(colored.fg('red')+'Exiting...'+colored.attr('reset'), visible=visible)
    DESKTOP_CONTROL.emit('shutdown-ack')
    SCHEDULE.close()
    snapshot = vas.controller.snapshot()
    _disconnect_video_controller()
    _disconnect_online_audio()
    if snapshot.media:
        RECOMMENDER.record_event(
            snapshot.media,
            'played_duration',
            reward=0,
            context={'position': snapshot.position, 'duration': snapshot.duration},
        )

    def close_resume():
        # Keep the final authoritative position before playback closes, but perform
        # persistence in the bounded shutdown worker rather than delaying its start.
        PLAYBACK_RESUME.capture_now(snapshot)
        PLAYBACK_RESUME.close()

    # These services are independent at shutdown. Closing them concurrently keeps
    # one slow network encoder, watcher, or device driver from serially delaying exit.
    closures = (
        ('microphone', SPEECH.close),
        ('sleep timer', SLEEP_TIMER.close),
        ('discord presence', PRESENCE.close),
        ('station', STATION.close),
        ('live synth keyboard', tone_keys.close_keys),
        ('microphone monitor', FX.close),
        ('CLI video window', CLI_VIDEO.close),
        ('video', VIDEO.close),
        ('playback resume', close_resume),
        ('downloads', DOWNLOADS.close),
        ('desktop downloads', DESKTOP_DOWNLOADS.close),
        ('live rooms', LIVE_ROOMS.close),
        ('broadcast', BROADCASTER.close),
        ('homepage', HOMEPAGE.close),
        ('catalogue', CATALOGUE_READER.close),
        ('release selection', DISCOVERY.close),
        ('artwork', _close_artwork_controller),
        ('stream time', STREAM_TIME.close),
        ('playback events', PLAYBACK_EVENTS.close),
        ('online loudness', ONLINE_LOUDNESS.close),
        ('online prefetch', ONLINE_PREFETCH.close),
        ('timed lyrics', TIMED_LYRICS.close),
        ('desktop control', DESKTOP_CONTROL.close),
        ('playback', vas.supervisor.close),
        ('session recipes', SESSIONS.close),
        ('paired desktops', _close_paired_companion),
        ('focus recovery', _close_focus_recovery),
        ('dj decks', _close_dj),
        ('stems', STEMS.shutdown),
        ('library profiler', LIBRARY_SERVICE.close),
    )
    threads = []
    failures = []

    def close_component(name, callback):
        try:
            callback()
        except Exception as error:
            failures.append((name, error))

    for name, callback in closures:
        worker = threading.Thread(
            target=close_component,
            args=(name, callback),
            name=f'mariana-shutdown-{name.replace(" ", "-")}',
            daemon=True,
        )
        worker.start()
        threads.append((name, worker))
    deadline = time.monotonic() + 6
    for name, worker in threads:
        worker.join(max(0, deadline - time.monotonic()))
        if worker.is_alive():
            failures.append((name, TimeoutError('shutdown exceeded six-second global deadline')))

    for name, error in failures:
        SAY(
            visible=visible,
            display_message=f'[WARNING] {name} did not close cleanly; process cleanup will finish on exit.',
            log_message=f'{name} shutdown failure: {error}',
            log_priority=2,
        )
    currentsong = None
    isplaying = False
    purge_old_lyrics_if_exist()
    APP_CLOSE_TIME = time.time()

    time_spent_on_app = APP_CLOSE_TIME - APP_BOOT_END_TIME
    app_boot_time = APP_BOOT_END_TIME - APP_BOOT_START_TIME

    SAY(visible=visible,
        display_message = '',
        log_message = f'Time spent to boot app = {app_boot_time}',
        log_priority = 3)

    SAY(visible=visible,
        display_message = '',
        log_message = f'Time spent using app = {time_spent_on_app}',
        log_priority = 3)

    USER_DATA['default_user_data']['stats']['times_spent'].append(time_spent_on_app)
    save_user_data()

    if sys_exit:
        sys.exit(f"{EXIT_INFO}")

# def loadsettings():
#     global settings
#     with open('', encoding='utf-8') as settingsfile:
#         settings = yaml.load(settingsfile)

def _queued_local_item(songpath):
    """Return a queued local occurrence using case-insensitive canonical paths."""
    path = songpath[0] if isinstance(songpath, list) else songpath
    canonical = os.path.normcase(os.path.abspath(path)).casefold()
    return next(
        (
            (index, item)
            for index, item in enumerate(QUEUE.items())
            if item.media.source == MediaSource.LOCAL
            and os.path.normcase(os.path.abspath(item.media.original_uri)).casefold() == canonical
        ),
        (None, None),
    )


def _library_song_index(songpath):
    """Return the one-based library position for a path, or ``N/A``."""
    path = songpath[0] if isinstance(songpath, list) else songpath
    canonical = os.path.normcase(os.path.abspath(path)).casefold()
    return next(
        (
            index
            for index, candidate in enumerate(_sound_files, start=1)
            if os.path.normcase(os.path.abspath(candidate)).casefold() == canonical
        ),
        'N/A',
    )


def _remember_navigation_context(context, *, search=False):
    """Retain an ordered user-selected context without changing playback."""
    global _NAVIGATION_CONTEXT, _LAST_SEARCH_CONTEXT
    if search:
        _LAST_SEARCH_CONTEXT = context
    else:
        _NAVIGATION_CONTEXT = context
    return context


def _bind_navigation_context(context, media):
    """Bind a collection snapshot to the active occurrence without guessing duplicates."""
    if context.matches(media):
        return context
    matches = [
        index
        for index, entry in enumerate(context.entries)
        if media is not None and entry.stable_id == media.stable_id
    ]
    if not matches:
        raise ValueError(f'Current media is not in {context.name or context.scope.value}')
    if len(matches) > 1:
        raise ValueError(
            f'Current media occurs more than once in {context.name or context.scope.value}; '
            'play the intended occurrence first'
        )
    return context.at(matches[0])


def _favorite_navigation_context(media):
    entries = []
    for position, preference in enumerate(PREFERENCES.list(PreferenceState.FAVORITE), 1):
        candidate = _preference_search_media(preference)
        entries.append(NavigationEntry(
            media=candidate,
            stable_id=preference.stable_id,
            position=position,
            label=_favorite_display_label(preference, candidate),
            source_scope=NavigationScope.FAVORITES,
            occurrence_id=preference.stable_id,
        ))
    if not entries:
        raise ValueError('No favorites are saved')
    previous = _NAVIGATION_CONTEXT
    cursor = previous.cursor if previous and previous.scope == NavigationScope.FAVORITES else -1
    context = NavigationContext(NavigationScope.FAVORITES, tuple(entries), cursor, 'favorites')
    return _bind_navigation_context(context, media)


def _active_playlist_name():
    previous = _NAVIGATION_CONTEXT
    if previous and previous.scope == NavigationScope.PLAYLIST and previous.name:
        return previous.name
    origin = QUEUE.origin() or ''
    if not origin.startswith('playlist:'):
        return None
    try:
        return QUEUE.playlists.get(origin.removeprefix('playlist:')).name
    except PlaylistError:
        return None


def _playlist_navigation_context(name, media):
    playlist_name = name or _active_playlist_name()
    if not playlist_name:
        raise ValueError(
            'No current playlist context; use --in playlist "<name>" or playlist play "<name>"'
        )
    try:
        playlist = QUEUE.playlists.get(playlist_name)
    except PlaylistError as error:
        raise ValueError(str(error)) from error
    entries = tuple(
        NavigationEntry(
            media=candidate,
            stable_id=candidate.stable_id,
            position=position,
            label=_scoped_search_media_label(candidate),
            source_scope=NavigationScope.PLAYLIST,
            occurrence_id=f'{playlist.playlist_id}:{position}',
        )
        for position, candidate in enumerate(QUEUE.playlists.flattened_media(playlist.tree), 1)
    )
    if not entries:
        raise ValueError(f'Playlist "{playlist.name}" is empty')
    previous = _NAVIGATION_CONTEXT
    cursor = (
        previous.cursor
        if previous
        and previous.scope == NavigationScope.PLAYLIST
        and previous.name == playlist.name
        else -1
    )
    return _bind_navigation_context(
        NavigationContext(NavigationScope.PLAYLIST, entries, cursor, playlist.name),
        media,
    )


def _library_navigation(request, media):
    if media is None or media.source != MediaSource.LOCAL:
        raise ValueError('Library navigation requires a currently active indexed library item')
    current_index = _library_song_index(media.original_uri)
    if not isinstance(current_index, int):
        raise ValueError('Current media is outside the indexed library')
    target_index = current_index + request.offset
    if target_index not in range(1, len(_sound_files) + 1):
        boundary = 'end' if request.offset > 0 else 'beginning'
        raise ValueError(f'Cannot navigate past the {boundary} of the library')
    if request.immediate:
        _ensure_media_playable(_library_media(target_index))
        local_play_commands([None, str(target_index)])
        return _library_media(target_index)
    target = _library_media(target_index)
    IPrint(
        f'@{"n" if request.offset > 0 else "p"} '
        f'{colored.fg("light_red")}library {target_index}/{len(_sound_files)}{colored.fg("aquamarine_3")} | '
        f'{_scoped_search_media_label(target)}{colored.attr("reset")}',
        visible=visible,
    )
    return target


def _play_navigation_entry(entry):
    """Play one validated occurrence through its owning collection boundary."""
    if entry.media is None:
        raise ValueError(f'{entry.label} is missing or unavailable')
    if entry.source_scope == NavigationScope.FAVORITES:
        if not any(
            item.stable_id == entry.stable_id
            for item in PREFERENCES.list(PreferenceState.FAVORITE)
        ):
            raise ValueError('Favourites changed after selection; inspect the list again')
        selection = _favorite_selection(entry.position)
        if selection[0].stable_id != entry.stable_id:
            raise ValueError('Favorites changed; run the navigation command again')
        return _play_favorite_selection(entry.position, *selection)
    if entry.source_scope == NavigationScope.QUEUE:
        item = next(
            (item for item in QUEUE.items() if item.queue_id == entry.occurrence_id),
            None,
        )
        if item is None or item.media.stable_id != entry.stable_id:
            raise ValueError('Queue results changed; search or list the queue again')
        _ensure_media_playable(item.media)
        return _play_queue_item(QUEUE.jump(QUEUE.items().index(item)))
    if entry.source_scope == NavigationScope.LIBRARY:
        current = _library_media(entry.position)
        if current.stable_id != entry.stable_id:
            raise ValueError('Library results changed; search the library again')
        _ensure_media_playable(current)
        return local_play_commands([None, str(entry.position)])
    media = entry.media
    _ensure_media_playable(media)
    if media.source == MediaSource.LOCAL:
        library_index = _library_song_index(media.original_uri)
        if isinstance(library_index, int):
            return local_play_commands([None, str(library_index)])
        if not Path(media.original_uri).is_file():
            raise ValueError(f'{entry.label} is missing or unavailable')
        return play_local_default_player(media.original_uri, _songindex=None, media=media)
    _before_media_selection()
    vas.supervisor.play(media, origin='cli')
    _set_current_media_state(media)
    _show_local_copy_hint(media)
    return media


def _navigate_context(command, request, context):
    target = context.target(request.offset)
    if target is None:
        boundary = 'end' if request.offset > 0 else 'beginning'
        alias = ('.' if request.immediate else '') + ('+' if request.offset > 0 else '-')
        if abs(request.offset) != 1:
            alias += str(abs(request.offset))
        raise ValueError(
            f'Cannot navigate past the {boundary} of {context.name or context.scope.value} '
            f'({context.cursor + 1}/{len(context.entries)}). '
            f'To {"play" if request.immediate else "preview"} in another collection, '
            f'use "{alias} library" or "{alias} queue".'
        )
    target_index, entry = target
    if request.immediate:
        played = _play_navigation_entry(entry)
        selected_context = context.at(target_index)
        if selected_context.scope == NavigationScope.RESULTS:
            _remember_navigation_context(selected_context, search=True)
        _remember_navigation_context(selected_context)
        return played
    # Peeking into another collection is not a scope switch. Only successful
    # immediate selection above changes navigation ownership.
    IPrint(
        f'@{"n" if request.offset > 0 else "p"} '
        f'{colored.fg("light_red")}{context.name or context.scope.value} {target_index + 1}/{len(context.entries)} '
        f'({entry.source_scope.value} #{entry.position})'
        f'{colored.fg("aquamarine_3")} | '
        f'{_blocked_label(entry.label, entry.media) if entry.media else entry.label}'
        f'{colored.attr("reset")}',
        visible=visible,
    )
    return entry.media


def navigation_command(command, arguments):
    """Preview or play relative to the active or explicitly selected collection."""
    request = parse_navigation(command, arguments)
    snapshot = vas.controller.snapshot()
    media = snapshot.media
    if media is None:
        raise ValueError('Cannot navigate because no media is currently active')

    if request.scope == NavigationScope.LIBRARY:
        return _library_navigation(request, media)

    if request.scope in {NavigationScope.AUTO, NavigationScope.QUEUE}:
        active_context = _NAVIGATION_CONTEXT
        if request.scope == NavigationScope.AUTO and active_context and active_context.matches(media):
            if active_context.scope == NavigationScope.FAVORITES:
                active_context = _favorite_navigation_context(media)
            elif active_context.scope == NavigationScope.PLAYLIST:
                active_context = _playlist_navigation_context(active_context.name, media)
            return _navigate_context(command, request, active_context)
        if _navigate_active_queue(command, request.offset):
            return None
        if request.scope == NavigationScope.QUEUE:
            raise ValueError('Current media is not the active queue item')
        return _library_navigation(request, media)

    if request.scope == NavigationScope.FAVORITES:
        return _navigate_context(command, request, _favorite_navigation_context(media))
    if request.scope == NavigationScope.PLAYLIST:
        if (
            request.scope_name is None
            and (QUEUE.origin() or '').startswith('playlist:')
            and _navigate_active_queue(command, request.offset)
        ):
            return None
        return _navigate_context(
            command,
            request,
            _playlist_navigation_context(request.scope_name, media),
        )
    if request.scope == NavigationScope.RESULTS:
        if _LAST_SEARCH_CONTEXT is None:
            raise ValueError('No search results are available for navigation')
        return _navigate_context(
            command,
            request,
            _bind_navigation_context(_LAST_SEARCH_CONTEXT, media),
        )
    raise ValueError(f'Unsupported navigation collection: {request.scope.value}')


def _queue_preview_title(media):
    fallback = None
    if media.source == MediaSource.LOCAL:
        path = Path(media.original_uri)
        try:
            if path.is_file():
                fallback = path.stem
        except OSError:
            pass
    return _blocked_label(_media_display_label(media, fallback), media)


def _navigate_active_queue(command, offset):
    """Preview or play a queue-relative item when queue and playback agree."""
    current = QUEUE.current()
    snapshot = vas.controller.snapshot()
    if current is None or snapshot.media is None or current.media.stable_id != snapshot.media.stable_id:
        return False
    items = QUEUE.items()
    try:
        current_position = next(index for index, item in enumerate(items) if item.queue_id == current.queue_id)
    except StopIteration:
        return False
    state = QUEUE.state()
    if state.get('repeat_mode') == 'one':
        target_position = current_position
    else:
        target_position = current_position + offset
        if state.get('repeat_mode') == 'all' and items:
            target_position %= len(items)
    if target_position not in range(len(items)):
        direction = 'forward' if offset > 0 else 'backward'
        SAY(
            visible=visible,
            display_message=f'Cannot skip {direction}; the queue boundary has been reached',
            log_message=f'Reached queue boundary while skipping {direction}',
            log_priority=2,
        )
        return True
    target = items[target_position]
    if command.startswith('.'):
        try:
            _ensure_media_playable(target.media)
        except PlaybackBlockedError as error:
            SAY(visible=visible, display_message=str(error), log_message=str(error), log_priority=2)
            return True
        _play_queue_item(QUEUE.jump(target_position))
        return True
    library_index = _library_song_index(target.media.original_uri)
    position_label = f'queue {target_position + 1}/{len(items)}'
    if library_index != 'N/A':
        position_label += f' (library #{library_index})'
    title = _queue_preview_title(target.media)
    IPrint(
        f'@{command[0]} {colored.fg("light_red")}{position_label}'
        f'{colored.fg("aquamarine_3")} | {title}{colored.attr("reset")}',
        visible=visible,
    )
    return True


def play_local_default_player(songpath, _songindex, is_queue=False, media=None, presentation=None, ephemeral=False,
                              *, verified_duration=None):
    global isplaying, currentsong, currentsong_length, songindex
    global USER_DATA, current_media_type, SONG_CHANGED

    selected_path = None
    missing_file = False
    audio_started = False
    try:
        selected_path = Path(songpath[0] if isinstance(songpath, list) else songpath)
        if not selected_path.is_file():
            missing_file = True
            raise FileNotFoundError('Selected local media is missing')
        queue_position, queue_item = _queued_local_item(songpath)
        if media is None and queue_item is not None:
            media = queue_item.media
        if not is_queue and queue_position is not None:
            QUEUE.jump(queue_position)
        if media is None:
            media = MediaRef(MediaSource.LOCAL, str(selected_path.resolve()))
        if is_queue or (queue_item is not None and queue_item.media.stable_id == media.stable_id):
            media = _indexed_local_playback_media(media, queued=True)
        else:
            media = _indexed_local_playback_media(media)
        _ensure_media_playable(media)
        vas.set_media(_type='local', localpath=songpath)
        # Preserve the library/queue stable ID through decoder completion.
        vas.current_media = media
        if media is not None:
            _expect_video(media, presentation)
        if verified_duration is None:
            vas.media_player(action='play')
        else:
            # This WAV has already been opened and verified. The supervisor returns after
            # the decoder buffers and the controller accepts the audio output.
            vas.supervisor.play(media, probe=False, origin='cli')
        audio_started = True
        _finish_cli_video_request(media, presentation)
        vas.player.audio_set_volume(int(cached_volume*100))

        isplaying = True
        currentsong = songpath[0] if isinstance(songpath, list) else songpath
        songindex = _library_song_index(currentsong)
        current_media_type = None
        if not ephemeral and not is_queue:
            _record_successful_start(media)

        if _songindex:
            IPrint(colored.fg('dark_olive_green_2') + \
                  f':: {_sound_files_names_only[int(_songindex)-1]}' + \
                  colored.attr('reset'), visible=visible)

            recents_queue_save((songindex, currentsong))

        else:
            if is_queue:
                IPrint(colored.fg('dark_olive_green_2') + '::queue' + \
                       colored.attr('reset'), visible=visible)

            else:
                IPrint(colored.fg('dark_olive_green_2') + \
                    f':: {os.path.splitext(os.path.split(songpath)[1])[0]}' + \
                    colored.attr('reset'), visible=visible)
                if not ephemeral:
                    recents_queue_save(currentsong)


        current_media_type = None
        USER_DATA['default_user_data']['stats']['play_count']['local'] += 1
        save_user_data()

        if verified_duration is not None:
            currentsong_length = verified_duration
        else:
            vas.wait_until_playing(max_wait_limit_to_get_song_length)

            # TODO - Save all audio info in `data` dir
            # save_song_data()

            IPrint(f"{colored.fg('grey_50')}Attempting to calculate audio length{colored.fg('grey_50')}", visible=visible)
            length_find_start_time = time.time()
            while True:
                if vas.player.get_length():
                    currentsong_length = vas.player.get_length()/1000
                    break
                if time.time() - length_find_start_time >= max_wait_limit_to_get_song_length:
                    currentsong_length = -1
                    break

        if currentsong_length == -1:
            SAY(visible=visible,
                log_message = "Cannot get length for vas media",
                display_message = "",
                log_priority=3)
        isplaying = True

        if not currentsong_length and currentsong_length != -1:
            get_currentsong_length()

        # Save current audio to log/history.log in human readable form
        if not ephemeral:
            SAY(visible=visible,
                display_message = '',
                out_file=RUNTIME_PATHS.logs / 'history.log',
                log_message = currentsong,
                log_priority = 3,
                format_style = 0)

        if not is_queue and queue_item is not None:
            _prefetch_after(queue_item)

    except PlaybackBlockedError:
        raise
    except Exception as error:
        if verified_duration is not None:
            raise
        title = _media_display_label(media, selected_path.stem if selected_path is not None else 'Local media')
        advice = 'The file is missing or unavailable. Check it and refresh the library.' if missing_file else (
            'Check the file and audio output, or choose another track.'
        )
        message = f'Failed to play selected track “{title}”. {advice}'
        if is_queue and not audio_started:
            raise PlaybackError(message) from error
        SAY(visible=visible,
            display_message=message,
            log_message=f'Local playback failed ({type(error).__name__})',
            log_priority=2,)


def _show_fade_progress(fraction):
    print(f'{colored.fg("orange_1")}    -> {int(fraction * 100)}%{colored.attr("reset")}', end='\r')


def voltransition(initial, final, transition_time=0.2, show_progress=False, *, pause_at_end=False):
    controller = vas.controller
    progress = _show_fade_progress if show_progress and visible else None
    if pause_at_end:
        controller.fade_pause(
            True, seconds=transition_time, session_id=controller.snapshot().session_id,
            origin='cli', progress=progress, start_volume=initial,
        )
        return
    if final != 0 and not ismuted:
        start = time.monotonic()
        while True:
            elapsed = time.monotonic() - start
            fraction = min(1.0, elapsed / transition_time) if transition_time > 0 else 1.0
            controller.set_volume(initial + (final - initial) * fraction)
            if progress is not None:
                progress(fraction)
            if fraction == 1.0:
                break
            time.sleep(min(0.01, transition_time - elapsed))


# https://stackoverflow.com/a/3463582/17685480
def remove_adjacent(seq): # works on any sequence, not just on numbers
    i = 1
    n = len(seq)
    while i < n: # avoid calling len(seq) each time around
        if seq[i] == seq[i-1]:
            del seq[i]
            # value returned by seq.pop(i) is ignored; slower than del seq[i]
            n -= 1
        else:
            i += 1

    #### return seq #### don't do this
    # function acts in situ; should follow convention and return None

def playpausetoggle(
    softtoggle=True,
    transition_time=0.2,
    show_progress=False,
    action_origin='cli',
): # Soft pause by default
    global isplaying

    snapshot = vas.controller.snapshot()
    projection = project_playback_status(snapshot)
    if snapshot.state not in (PlaybackState.PLAYING, PlaybackState.CROSSFADING, PlaybackState.PAUSED):
        isplaying = False
        if snapshot.media is None:
            message = 'Nothing to pause or resume. Select a track first.'
        elif snapshot.state in (PlaybackState.RESOLVING, PlaybackState.BUFFERING, PlaybackState.SEEKING):
            message = f'“{projection.title}” is still getting ready. Try again when it is ready.'
        else:
            message = f'“{projection.title}” is not playing or paused. Select the track again to play it.'
        SAY(visible=visible, display_message=message, log_message='Pause/resume unavailable for current state',
            log_priority=3)
        return

    try:
        pausing = snapshot.state in (PlaybackState.PLAYING, PlaybackState.CROSSFADING)
        if softtoggle:
            vas.controller.fade_pause(
                pausing, seconds=transition_time, session_id=snapshot.session_id, origin=action_origin,
                progress=_show_fade_progress if show_progress and visible else None,
            )
        else:
            vas.media_player(action='pausetoggle', origin=action_origin)
        if visible:
            print(' ' * 12, end='\r')
        IPrint("|| Paused" if pausing else "|> Resumed", visible=visible)
        isplaying = not pausing
    except Exception as error:
        SAY(
            visible=visible,
            log_priority=2,
            display_message=f'Could not pause or resume “{projection.title}”. Check playback status and try again.',
            log_message=f'Pause/resume failed ({type(error).__name__})',
        )


def _before_media_selection():
    if not vas.controller.crossfade_seconds:
        stopsong()
        return
    _record_departing_track()
    RECOMMENDER.retrain_if_due()
    purge_old_lyrics_if_exist()


def _record_departing_track():
    snapshot = vas.controller.snapshot()
    if snapshot.media:
        RECOMMENDER.record_event(snapshot.media, 'played_duration', reward=0,
                                 context={'position': snapshot.position, 'duration': snapshot.duration})


def stopsong():
    global isplaying, currentsong
    try:
        _record_departing_track()
        vas.media_player(action='stop')
        RECOMMENDER.retrain_if_due()

        currentsong = None
        isplaying = False
        purge_old_lyrics_if_exist()
    except Exception:
        IPrint(f'Failed to stop: {currentsong}', visible=visible)

def searchsongs(queryitems):
    global _sound_files_names_enumerated

    out = []
    for index, audio in _sound_files_names_enumerated:
        flag = True
        for queryitem in list(OrderedSet(queryitems)):
            if queryitem.lower() not in audio.lower():
                flag = False

        if flag:
            out.append((index, audio))

    return out


# TODO - Implement librosa bpm + online bpm API features
# def get_bpm(filename, duration=50, enable_round=True):
#     y, sr = librosa.load(filename, duration=duration)
#     tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
#     if enable_round:
#         return round(tempo)
#     else:
#         return tempo

def fade_in_out(initvol=None, finalvol=None, fade_type=0, fade_duration=5):
    """
    To fade out, use fade_type = 1
    To fade in, use fade_type = 0
    """

    global cached_volume, isplaying, ismuted

    if initvol is None: initvol = cached_volume

    if ismuted:
        SAY(visible=visible,
            display_message='Cannot fade audio in or out when muted',
            log_message='Cannot fade audio in or out when muted',
            log_priority=3)

    if finalvol is not None: # Complex fade has been command issued,
                             # execute it

        if finalvol != 0 and not isplaying:
            if not ismuted:
                vas.controller.set_volume(initvol)
            vas.media_player(action='pausetoggle')
            isplaying = True
            IPrint("|> Resumed", visible=visible)

        pause_at_end = finalvol == 0 and isplaying
        voltransition(initial=initvol, final=finalvol, transition_time=fade_duration,
                      show_progress=True, pause_at_end=pause_at_end)
        if finalvol != 0:
            cached_volume = finalvol
        if visible:
            print(' ' * 12, end='\r')
        if pause_at_end:
            isplaying = False
            IPrint("|| Paused", visible=visible)

    elif fade_type == 0 and isplaying:
        SAY(visible=visible,
            display_message='Cannot fade in, audio already playing. Try pausing',
            log_message='Cannot fade in, audio already playing. Try pausing',
            log_priority=3)
    elif fade_type == 0 or isplaying:
        playpausetoggle(softtoggle = True, transition_time=fade_duration, show_progress=True)

    else:
        SAY(visible=visible,
            display_message='Cannot fade out, no audio playing',
            log_message='Cannot fade out, no audio playing',
            log_priority=3)

def enqueue(songindices):
    IPrint("Enqueueing", visible=visible)
    global song_paths_to_enqueue

    song_paths_to_enqueue = []

    for songindex in songindices:
        if int(songindex)-1 in range(len(_sound_files)):
            song_paths_to_enqueue.append(_sound_files[int(songindex)-1])
        else:
            IPrint(f"Skipping index: {int(songindex)-1}", visible=visible)

    if song_paths_to_enqueue:
        song_paths_to_enqueue = list(OrderedSet(song_paths_to_enqueue))
        for songpath in song_paths_to_enqueue:
            try:
                IPrint(f"Queued {song_paths_to_enqueue.index(songpath)+1}", visible=visible)
            except Exception:
                SAY(visible=visible,
                    display_message = "Queueing error",
                    log_message = "Could not enqueue one or more files",
                    log_priority = 2)
                raise

        play_local_default_player(song_paths_to_enqueue, _songindex=None, is_queue=True)

    else:
        IPrint("No songs to queue", visible=visible)


def purge_old_lyrics_if_exist():
    lyrics_file_paths = [LYRICS_TEXT_PATH, LYRICS_HTML_PATH]

    for lyrics_file_path in lyrics_file_paths:
        try:
            if os.path.isfile(lyrics_file_path):
                os.remove(lyrics_file_path)
        except Exception:
            raise

class _PresentationOptions(TypedDict, total=False):
    presentation: str


def _request_current_picture(media, mode):
    if (origin := paired_picture.browser()) is not None:
        return paired_picture.show(origin, RUNTIME_PATHS.state('cache', 'paired-video'),
                                   lambda: vas.controller.snapshot(), _video_executable, media, mode,
                                   resolve_video=lambda item, resolved: vas.controller.resolvers.resolve_video(
                                       item, resolved, terminal_picture=False))
    if DESKTOP_CONTROL.enabled:
        state = VIDEO.request(mode, expected_media=media)
        DESKTOP_CONTROL.emit('video', VIDEO.host_status())
        if mode in {'video', 'audio'} or (media is not None and VIDEO.auto_open_local(media)):
            DESKTOP_CONTROL.emit('video-window', {'open': mode != 'audio'})
        return state
    with _VIDEO_WINDOW_LOCK:
        if mode == 'auto' and not CLI_VIDEO.is_open and media is not None and VIDEO.auto_open_local(media):
            mode = 'video'
        if mode == 'video':
            if not _cli_video_allowed():
                raise VideoUnavailable('Video is unavailable while the player is hidden or restricted.')
            if media is None:
                raise VideoUnavailable('Start media before opening video')
            _ensure_media_playable(media)
            was_open = CLI_VIDEO.is_open
            try:
                CLI_VIDEO.open()
            except (CliVideoError, PlaybackError, OSError) as error:
                raise VideoUnavailable(str(error)) from error
            try:
                return VIDEO.request(mode, expected_media=media)
            except VideoUnavailable:
                if not was_open:
                    CLI_VIDEO.close()
                raise
        if mode == 'audio':
            CLI_VIDEO.close()
        if mode == 'auto' and not CLI_VIDEO.is_open:
            mode = 'audio'
        return VIDEO.request(mode, expected_media=media)


def _expect_video(media, presentation):
    if paired_picture.browser() is None:
        VIDEO.expect(media, presentation)
    else:
        VIDEO.expect(media, presentation, controller_only=True)


def _finish_cli_video_request(media, presentation):
    if (origin := paired_picture.browser()) is not None:
        automatic = (presentation in (None, 'auto') and media is not None
                     and media.source == MediaSource.LOCAL and media.resolver_data.get('has_video_track') is True)
        try:
            if presentation == 'video' or automatic:
                _request_current_picture(media, 'video')
            elif origin.picture:
                _request_current_picture(media, 'audio')
        except VideoUnavailable as error:
            # The audio decoder has already committed. Keep the play result intact.
            IPrint(str(error), visible=visible)
        return
    if presentation not in {'audio', 'video'} or DESKTOP_CONTROL.enabled:
        return
    if presentation == 'audio' and not CLI_VIDEO.is_open:
        return
    try:
        _request_current_picture(media, presentation)
    except VideoUnavailable as error:
        IPrint(str(error), visible=visible)


def _presentation_options(mode: str | None) -> _PresentationOptions:
    return {'presentation': mode} if mode else {}


def local_play_commands(commandslist, _command=False):
    global cached_volume, currentsong_length, lyrics_saved_for_song
    mode = None
    if commandslist[1:2] == ['current'] and any(str(arg).startswith('--') and arg not in
            ('--video', '--audio', '--auto') for arg in commandslist[2:]):
        IPrint('Usage: play current [--audio|--video|--auto]', visible=visible)
        return
    if any(flag in commandslist for flag in ('--video', '--audio', '--auto')) or (
        len(commandslist) == 2 and isinstance(commandslist[1], str)
        and not commandslist[1].isnumeric()
    ):
        try:
            arguments, mode = presentation_arguments(commandslist)
            if len(arguments) != 2:
                raise VideoUnavailable('Usage: play <number|path|current> [--audio|--video|--auto]')
            if arguments[1] == 'current':
                active = vas.controller.snapshot().media
                if active is None:
                    raise VideoUnavailable('No current media')
                if paired_picture.browser() is None:
                    VIDEO.expect(active, mode)
                _request_current_picture(active, mode or 'auto')
                IPrint(f"Requested {mode or 'automatic'} presentation for the current recording.", visible=visible)
                return
            if not arguments[1].isnumeric():
                path = Path(arguments[1]).expanduser()
                if not path.is_file():
                    raise VideoUnavailable('Choose an existing local file or library number')
                purge_old_lyrics_if_exist()
                lyrics_saved_for_song = None
                play_local_default_player(str(path.resolve()), None, presentation=mode)
                return
            commandslist = arguments
        except VideoUnavailable as error:
            IPrint(str(error), visible=visible)
            return
    # Output volume is controlled by the shared PCM stream.

    purge_old_lyrics_if_exist()
    lyrics_saved_for_song = None

    try:
        if not _command:
            if len(commandslist) == 2:
                songindex = commandslist[1]
                if songindex.isnumeric():
                    if int(songindex) in range(1, len(_sound_files)+1):
                        currentsong_length = None
                        play_local_default_player(songpath = _sound_files[int(songindex)-1],
                                                  _songindex = songindex, **_presentation_options(mode))
                    else:
                        if any(_sound_files):
                            SAY(visible=visible,
                                log_message='Out of bound audio index',
                                display_message=f'Song number {songindex} does not exist. Please input audio number between 1 and {len(_sound_files)}',
                                log_priority=3)

                        else:
                            SAY(visible=visible,
                                log_message='User attempted to play local audio, even though there are no audios in library',
                                display_message='There are no audios in library',
                                log_priority=2)

            else:
                songindices = commandslist[1:]
                indices = []
                for songindex in songindices:
                    if songindex.isnumeric():
                        indices.append(songindex)
                enqueue(indices)
        else:
            currentsong_length = None
            play_local_default_player(songpath=_command[1:], _songindex=None)
    except PlaybackBlockedError as error:
        SAY(visible=visible, display_message=str(error), log_message=str(error), log_priority=2)

def timeinput_to_timeobj(rawtime):
    try:
        if ':' in rawtime.strip():
            processed_rawtime = rawtime.split(':')
            processed_rawtime = [int(i) if i else 0 for i in processed_rawtime]

            # print(processed_rawtime)

            # timeobj: A list of the format [WHOLE HOURS IN SECONDS, WHOLE MINUTES in SECONDS, REMAINING SECONDS]
            timeobj = [value * 60 ** (len(processed_rawtime) - _index - 1)
                       for _index, value in enumerate(processed_rawtime)]

            totaltime = sum(timeobj)

            formattedtime = ' '.join([''.join(map(lambda x: str(x), i)) for i in list(
                zip(processed_rawtime, ['h', 'm', 's'][3-len(processed_rawtime):]))])

            if totaltime > currentsong_length:
                return ValueError
            else:
                return (formattedtime, totaltime)

        elif rawtime.strip() == '-0':
            return ('0', 0)

        elif rawtime.isnumeric():
            if int(rawtime) > currentsong_length:
                return ValueError
            processed_rawtime = list(
                map(lambda x: int(x), convert(int(rawtime)).split(':')))
            formattedtime = ' '.join([''.join(map(lambda x: str(x), i)) for i in list(
                zip(processed_rawtime, ['h', 'm', 's'][3-len(processed_rawtime):]))])
            # print (None, rawtime)
            return (formattedtime, rawtime)

    except Exception:
        # print (None, None)
        return (None, None)

def get_currentsong_length():
    global currentsong_length
    if currentsong:
        if not currentsong_length and currentsong_length != -1:
            length_ms = vas.player.get_length()
            currentsong_length = length_ms / 1000 if length_ms else -1

    return currentsong_length

def _sync_legacy_playback_state():
    """Restore CLI compatibility fields from the authoritative loaded media."""
    global currentsong, currentsong_length, current_media_type, isplaying, songindex
    restored = vas.controller.snapshot()
    if restored.media is not None:
        media = restored.media
        currentsong = media.original_uri if media.source == MediaSource.LOCAL else media.title or media.original_uri
        currentsong_length = restored.duration if restored.duration is not None else media.duration or -1
        current_media_type = {
            MediaSource.YOUTUBE: 0,
            MediaSource.URL: 1,
            MediaSource.PODCAST: 1,
            MediaSource.RADIO: 2,
            MediaSource.RECOMMENDATION: 0,
            MediaSource.CATALOG: 1,
        }.get(media.source)
        songindex = _library_song_index(media.original_uri) if media.source == MediaSource.LOCAL else -1
    isplaying = restored.state in {PlaybackState.PLAYING, PlaybackState.CROSSFADING}
    return restored


def reset_playback(*, start_playing=False):
    """Rewind finite media, restoring completed playback as paused by default."""
    global isplaying

    snapshot = vas.controller.snapshot()
    media = snapshot.media
    legacy_duration = currentsong_length not in (None, 0, -1)
    if media is None and not legacy_duration:
        return False
    if media is not None and (
        not media.capabilities.finite or media.capabilities.live or not media.capabilities.seekable
    ):
        return False
    if not song_seek('0', respect_region_start=media is None):
        return False

    restored = _sync_legacy_playback_state()
    if start_playing and restored.state == PlaybackState.PAUSED:
        vas.controller.resume(origin='cli')
        isplaying = True
    return True


def song_seek(timeval=None, rel_val=None, *, start_playing=False, respect_region_start=True):
    global currentsong

    if timeval is not None:
        try:
            target = float(timeval)
            if start_playing or not respect_region_start:
                vas.controller.seek(target, origin='cli', start_playing=start_playing,
                                    respect_region_start=respect_region_start)
            else:
                vas.player.set_time(int(target * 1000))
        except Exception:
            return None
        try:
            media = vas.controller.snapshot().media
            if media:
                RECOMMENDER.record_event(media, 'seek', context={'target': target})
        except Exception:
            playback_diagnostics.record(2, 'seek.history_write_failed')
        return True

    elif not rel_val:
        SAY(visible=visible, display_message="Error: Can't seek in this audio",
            log_message=f'Unsupported codec for seeking audio: {currentsong}', log_priority=2)
        return None


def setmastervolume(value=None):
    global cached_volume

    if comtypes_load_error:
        SAY(visible=visible,
            log_message="comtypes functionality used even when not available",
            display_message="This functionality is unavailable",
            log_priority=3)
    else:
        if value is None:
            value = cached_volume

        if value in range(101):
            set_master_volume(value)
        else:
            SAY(visible=visible, display_message='ERROR: Could not set master volume',
                log_message='Could not set master volume', log_priority=2)

def convert(seconds):
    seconds = seconds % (24 * 3600)
    hour = seconds // 3600
    seconds %= 3600
    minutes = seconds // 60
    seconds %= 60

    return f"{hour:0>2.0f}:{minutes:0>2.0f}:{seconds:0>2.0f}"

def isdecimal(value):
    try:
        float(value)
        return True
    except ValueError:
        return False


def parse_fade_duration(value):
    """Return one finite, non-negative fade duration in seconds."""
    try:
        duration = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError('Fade duration must be a finite non-negative number of seconds') from error
    if not math.isfinite(duration) or duration < 0:
        raise ValueError('Fade duration must be a finite non-negative number of seconds')
    return duration


def parse_fade_arguments(arguments, current_volume):
    """Parse the extended fade command without leaving partially initialized values."""
    if not arguments or arguments[0].lower() != 'fade':
        raise ValueError('Fade command must begin with "fade"')

    tokens = arguments[1:]
    if len(tokens) in {2, 3} and all(isdecimal(value) for value in tokens):
        initial, final = (float(value) / 100 for value in tokens[:2])
        duration = parse_fade_duration(tokens[2]) if len(tokens) == 3 else 5.0
    else:
        initial = float(current_volume)
        final = None
        duration = 5.0
        seen = set()
        position = 0
        while position < len(tokens):
            keyword = tokens[position].lower()
            if keyword not in {'from', 'to', 'in'} or keyword in seen:
                raise ValueError(f'Invalid fade command token: {tokens[position]}')
            if position + 1 >= len(tokens) or not isdecimal(tokens[position + 1]):
                raise ValueError(f'Fade {keyword} value must be numeric')
            value = float(tokens[position + 1])
            seen.add(keyword)
            if keyword == 'from':
                initial = value / 100
            elif keyword == 'to':
                final = value / 100
            else:
                duration = parse_fade_duration(value)
            position += 2

        if final is None:
            if 'from' in seen:
                final = float(current_volume)
            else:
                raise ValueError('Fade command requires a final volume')

    if not all(math.isfinite(value) for value in (initial, final)) or not 0 <= initial <= 1 or not 0 <= final <= 1:
        raise ValueError('Fade volume must be between 0 and 100')
    duration = parse_fade_duration(duration)
    return initial, final, duration

def rand_song_index_generate():
    count = len(_sound_files)
    if count == 0:
        SAY(visible=visible,
        log_message='User attempted to play local audio, even though there are no audios in library',
        display_message='There are no audios in library',
        log_priority=2)
        return None
    # A random prefix usually finds a playable item after one policy check.
    sampled = rand.sample(range(count), min(16, count))
    for index in sampled:
        if not _is_media_blocked(_media_from_argument(str(index + 1))):
            return index
    checked = set(sampled)
    remaining = [
        index for index in range(count)
        if index not in checked and not _is_media_blocked(_media_from_argument(str(index + 1)))
    ]
    if remaining:
        return rand.choice(remaining)
    SAY(
        visible=visible,
        log_message='Every indexed library item is playback blocked',
        display_message='No playable library media is available; unblock an item first',
        log_priority=2,
    )
    return None


def validate_time(rawtime):
    rawtime = rawtime.replace(':', '')
    try:
        _ = float(rawtime)
    except Exception:
        return 2
    if '.' in rawtime:
        return 1
    elif float(rawtime) < 0:
        return 3
    else:
        return 0


# `media_url` is the only mandatory param in `play_vas_media`
def play_vas_media(media_url, single_video = None, media_name = None,
                   print_now_playing = True, media_type = 'video',
                   show_link_chosen_msg = False, media_ref = None, presentation=None):

    global isplaying, visible, currentsong, cached_volume
    global currentsong_length, current_media_type, songindex

    if media_type == 'general' and media_ref is None and id_if_url_is_of_yt_format(media_url):
        media_type = 'video'
    elif media_type == 'general' and media_ref is None:
        registry = getattr(vas.controller, 'resolvers', None)
        recover = getattr(registry, 'recover_stream_identity', None)
        if recover:
            media_ref = recover(media_url)
            if media_ref is not None:
                IPrint('Recovered the original YouTube identity from an exact recent stream match.', visible=visible)

    prepared_media = None
    previous_media = vas.current_media

    policy_source = {
        'video': MediaSource.YOUTUBE,
        'general': MediaSource.URL,
        'redditsession': MediaSource.URL,
    }.get(media_type)
    if policy_source is not None:
        _ensure_media_playable(media_ref or MediaRef(policy_source, media_url, title=media_name))

    _before_media_selection()
    songindex = -1

    # VAS Media Load/Set
    youtube_identity = None
    if media_type == 'video':
        audio_url = vas.set_media(_type='yt_video', vidurl=media_url)
        youtube_identity = (media_url, audio_url)
        prepared_media = vas.current_media if vas.current_media is not previous_media else None
        if prepared_media is not None and media_name and not prepared_media.title:
            prepared_media.title = media_name

    elif media_type == 'general':
        vas.set_media(_type='audio', audurl=media_url,
                      media=media_ref or MediaRef(MediaSource.URL, media_url, title=media_name))
        prepared_media = vas.current_media if vas.current_media is not previous_media else None

        current_media_type = 1
        currentsong = media_url
        if prepared_media is not None and prepared_media.source == MediaSource.YOUTUBE:
            current_media_type = 0
            currentsong = (prepared_media.title, prepared_media.original_uri, prepared_media.original_uri)
        recents_queue_save(currentsong)
        IPrint(f"Chosen custom media url:: {text_overflow_prettify(display_media_uri(media_url))}", visible=visible*show_link_chosen_msg)

    elif media_type == 'radio':
        # Here `media_name` is actually the radio name
        vas.set_media(_type=f'radio/{media_name}') # No need for an explicit `audurl` here... (as per definition of vas.set_media)
        prepared_media = vas.current_media if vas.current_media is not previous_media else None

        current_media_type = 2
        currentsong = media_name
        recents_queue_save(currentsong)
        IPrint(f"Chosen radio: {colored.fg('light_goldenrod_1')}{currentsong}{colored.attr('reset')}", visible=visible)

    elif media_type == 'redditsession':
        vas.set_media(_type='audio', audurl=media_url)
        prepared_media = vas.current_media if vas.current_media is not previous_media else None

        current_media_type = 3
        currentsong = (media_name, media_url)
        recents_queue_save(currentsong)

    else:
        SAY(visible=visible, display_message = "Invalid media type provided", log_message = "Invalid media type provided", log_priority = 2)
        return False

    if media_type == 'video': media_type = 'youtube'
    if media_type:

        # VAS Media Play
        if prepared_media is not None:
            _expect_video(prepared_media, presentation)
        vas.media_player(action='play')
        if youtube_identity is not None:
            # Playback resolution populates the title on this request's MediaRef.
            title = (prepared_media.title if prepared_media is not None else None) or media_name
            current_media_type = 0
            currentsong = (title or 'YouTube video', *youtube_identity)
            recents_queue_save(currentsong)
            if print_now_playing and visible:
                suffix = f" — {colored.fg('plum_1')}{title}{colored.attr('reset')}" if title else ''
                IPrint(f"Playing YouTube video{suffix}", visible=visible)
                IPrint(f"{colored.fg('light_red')}@ {colored.fg('orange_1')}{media_url}{colored.attr('reset')}", visible=visible)
        if presentation in {'video', 'audio'}:
            _finish_cli_video_request(prepared_media or vas.controller.snapshot().media, presentation)
        vas.player.audio_set_volume(int(cached_volume*100))

        # TODO - Save all audio info in `data` dir
        # save_song_data()

        committed_media = prepared_media or vas.controller.snapshot().media
        if committed_media is not None:
            _record_queue_history(committed_media)
            _record_successful_start(committed_media)
        else:
            # Compatibility fallback for legacy backends that cannot project MediaRef.
            SAY(visible=visible,
                display_message = '',
                out_file=RUNTIME_PATHS.logs / 'history.log',
                log_message = [' \u2014 '.join(currentsong[:-1]) if isinstance(currentsong, tuple) else currentsong][0],
                log_priority = 3,
                format_style = 0)

    currentsong_length = None

    USER_DATA['default_user_data']['stats']['play_count'][media_type] += 1
    save_user_data()

    vas.wait_until_playing(max_wait_limit_to_get_song_length)

    if current_media_type == 2:
        currentsong_length = -1
    else:
        IPrint(f"{colored.fg('grey_50')}Attempting to calculate audio length{colored.fg('grey_50')}", visible=visible)
        length_find_start_time = time.time()
        while True:
            if vas.player.get_length():
                currentsong_length = vas.player.get_length()/1000
                break
            if time.time() - length_find_start_time >= max_wait_limit_to_get_song_length:
                currentsong_length = -1
                break
    # currentsong_length gives output in ms, this will be converted to seconds when needed

    if currentsong_length == -1:
        SAY(visible=visible,
            log_message = "Cannot get length for vas media",
            display_message = "",
            log_priority=3)
    isplaying = True
    _show_local_copy_hint(prepared_media)


def choose_media_url(media_url_choices: list, yt: bool = True, presentation=None):
    global isplaying, currentsong

    if yt:
        if len(media_url_choices) == 1:
            # A numbered search can return just one row. Its index is still present.
            row = media_url_choices[0]
            if len(row) == 3:
                _, media_name, media_url = row
            else:
                media_name, media_url = row
            play_vas_media(media_name=media_name, media_url=media_url, single_video=True,
                           **_presentation_options(presentation))

        else:
            chosen_index = input(f"{colored.fg('deep_pink_4c')}Choose video number between 1 and {len(media_url_choices)}" \
                                 f" (leave blank to skip): {colored.fg('navajo_white_1')}").strip()
            print(colored.attr('reset'), end='')

            if chosen_index:
                try:
                    chosen_index = int(chosen_index)
                except Exception:
                    if visible:
                        print("ERROR: Invalid choice, choose again: ", end='\r')

                if chosen_index in range(1, len(media_url_choices)+1):
                    _, media_name, media_url = media_url_choices[chosen_index-1]
                    play_vas_media(media_name=media_name, media_url=media_url,
                                   single_video=False, **_presentation_options(presentation))
                elif visible:
                    print("ERROR: Invalid choice, choose again: ", end='\r')

                if visible: IPrint('\n', visible=visible)

def refresh_settings():
    global SYSTEM_SETTINGS, SETTINGS, visible, supported_file_types, enforce_os_requirement
    global max_yt_search_results_threshold, max_wait_limit_to_get_song_length
    global FALLBACK_RESULT_COUNT, DEFAULT_EDITOR, MAX_RECENTS_SIZE, MAX_RESULT_COUNT, loglevel

    SYSTEM_SETTINGS = load_system_settings()
    SETTINGS = load_user_settings()
    enforce_os_requirement = SYSTEM_SETTINGS['system_settings']['enforce_os_requirement']

    # Supported file extensions
    # Progress is based on emitted PCM frames for every supported format.
    supported_file_types = SYSTEM_SETTINGS["system_settings"]['supported_file_types']
    max_wait_limit_to_get_song_length = SYSTEM_SETTINGS['system_settings']['max_wait_limit_to_get_song_length']
    MAX_RECENTS_SIZE = SYSTEM_SETTINGS["system_settings"]['max_recents_size']

    visible = SETTINGS['visible']
    loglevel = SETTINGS.get('loglevel')
    DEFAULT_EDITOR = SETTINGS.get('editor path')
    FALLBACK_RESULT_COUNT = SETTINGS['display items count']['general']['fallback']
    MAX_RESULT_COUNT = SETTINGS['display items count']['general']['maximum']
    max_yt_search_results_threshold = SETTINGS['display items count']['youtube-search results']['maximum']
    browser_profile = SETTINGS.get('sources', {}).get('youtube', {}).get('browser profile')
    YT_query.configure(browser_profile=browser_profile)
    vas.set_youtube_browser_profile(browser_profile)
    DISCORD_PRESENCE.configure_application_id(_configured_discord_application_id(SYSTEM_SETTINGS))
    presence_mode = _configured_presence_mode(SETTINGS)
    if presence_mode != PresencePrivacyMode.OFF:
        PRESENCE.start()
    PRESENCE.set_mode(presence_mode)

    if not loglevel:
        restore_default.restore('loglevel', SETTINGS)
        loglevel = SETTINGS.get('loglevel')

def text_overflow_prettify(text, length_thresh=100, end_length = 8, as_tuple=False):
    if length_thresh == 100:
        if as_tuple:
            final = (text[:92], text[-5:]) if len(text) > length_thresh else (text, None)
        else:
            final = f"{text[:92]}...{text[-5:]}" if len(text) > length_thresh else text
        return final
    elif length_thresh >= 14:
        if as_tuple:
            final = (text[:length_thresh-(end_length+3)], text[-end_length:]) if len(text) > length_thresh else (text, None)
        else:
            final = f"{text[:length_thresh-(end_length+3)]}...{text[-end_length:]}" if len(text) > length_thresh else text
        return final
    else:
        return


def _listening_page(mode='history', offset=0):
    from mariana.listening_history import page
    if not FOCUS_MODE.allows_command(['history']):
        raise ValueError('Listening history is restricted in Focus mode.')
    return page(DATABASE, RUNTIME_PATHS.logs / 'history.log', mode, offset, supported_file_types)


def _play_history(key, origin='cli'):
    from mariana.listening_history import target
    if not FOCUS_MODE.allows_command(['history']) or not FOCUS_MODE.allows_command(['play']):
        raise ValueError('History playback is restricted in Focus mode.')
    media, path = target(DATABASE, RUNTIME_PATHS.logs / 'history.log', key, PREFERENCES, supported_file_types)
    if path:
        media = MediaRef(MediaSource.LOCAL, path)
    if media.source == MediaSource.LOCAL and not Path(media.original_uri).is_file():
        raise ValueError('The saved file has moved or is unavailable.')
    _ensure_media_playable(media)
    _before_media_selection()
    vas.supervisor.play(media, origin=origin)
    _set_current_media_state(media)
    _record_successful_start(media)


def _history_command(args):
    if args[:1] == ['play'] and len(args) == 2:
        _play_history(args[1])
        return
    mode = 'archive' if args[:1] == ['archive'] else 'history'
    pages = args[1:] if mode == 'archive' else args
    if len(pages) > 1 or (pages and not re.fullmatch(r'[1-9][0-9]{0,6}', pages[0])):
        raise ValueError('Use history [page], history archive [page], or history play ID.')
    number = int(pages[0]) if pages else 1
    data = _listening_page(mode, (number - 1) * 40)
    for row in data['rows']:
        action = 'history play ' + row['key'] if row['playable'] else 'Log entry'
        IPrint(f"{row['title']}  ·  {row['detail']}  ·  {action}", visible=visible)
    if not data['rows']:
        IPrint('No listening history on this page.', visible=visible)
    if data['more']:
        IPrint(f"More: history {'archive ' if mode == 'archive' else ''}{number + 1}", visible=visible)


def get_prettified_recents(indices):
    global recents_QUEUE

    results = [] # prettified results (formatted as WYSIWYG)

    # results = [RECENTS_QUEUE[::-1][index] for index in indices]
    for index in indices:
        result= RECENTS_QUEUE[::-1][index]
        yt_play_type, media_player, inf = result

        if media_player == -1:
            path = inf[1] if isinstance(inf, (tuple, list)) else inf
            cur_song = str(path)
            cur_song = os.path.splitext(os.path.split(cur_song)[1])[0]
            result = f"{cur_song}  ·  Local file"

        elif media_player == 0:
            yt_prefix = ["@yl", "@ys"][yt_play_type]
            result = (f"{colored.fg('red')}{yt_prefix}: {colored.fg('aquamarine_3')}Title | {inf[0]}\n"
                      f"     {colored.fg('navajo_white_1')}Link  | {inf[1]}{colored.attr('reset')}")

        elif media_player == 1:
            result = f"{colored.fg('hot_pink_1a')}@media-link: {colored.fg('aquamarine_3')}{text_overflow_prettify(inf)}{colored.attr('reset')}"

        elif media_player == 2:
            result = f"{colored.fg('light_slate_blue')}@webradio/{colored.fg('navajo_white_1')}{inf}{colored.attr('reset')}"

        elif media_player == 3:
            result = (f"{colored.fg('orange_1')}@rs: {colored.fg('aquamarine_3')}Session | {text_overflow_prettify(inf[0])}{colored.attr('reset')}\n"
                      f"     {colored.fg('navajo_white_1')}Link    | {text_overflow_prettify(inf[1])}{colored.attr('reset')}")

        results.append(result)

    return results

def _karaoke_stage():
    if not visible or not FOCUS_MODE.allows_command(['karaoke', 'status']):
        return {'available': False, 'reason': 'Karaoke is unavailable in this session.', 'media_id': None,
                'score': None, 'source': '', 'threshold': 0.9, 'sheet': None, 'position_ms': 0, 'state': 'idle'}
    return KARAOKE.stage(vas.controller.snapshot(), include_sheet=True)


def _karaoke_vocals(snapshot, mode):
    if mode not in {'on', 'off'}:
        raise ValueError('Usage: karaoke vocals on|off')
    if not snapshot.media:
        raise ValueError('Load a recording first.')
    _ensure_media_playable(snapshot.media)
    # configure_stem_monitor checks the media identity again before changing audio.
    if mode == 'on':
        vas.controller.configure_stem_monitor(snapshot.media.stable_id, ())
        _STEM_SELECTION.update(media_id=None, names=())
    else:
        KARAOKE.active(snapshot)
        media_id = snapshot.media.stable_id
        manifest = STEMS.manifest(media_id)
        if manifest is None:
            raise ValueError('Instrumental mix unavailable. Run stems prepare and wait for stems status.')
        names = parse_stem_selection(['karaoke'], manifest.stems)
        lease = STEMS.acquire(media_id, names)
        vas.controller.configure_stem_monitor(media_id, lease.paths, lease=lease)
        _STEM_SELECTION.update(media_id=media_id, names=names)


def karaoke_command(arguments):
    from mariana.terminal_io import current_session

    operation = arguments[0].casefold() if arguments else 'status'
    args = arguments[1:]
    def write(text):
        IPrint(text, visible=visible)
    if operation in {'help', '?'} and not args:
        write(KARAOKE_USAGE)
        return
    if operation == 'demo' and not args:
        sample = RUNTIME_PATHS.resource('res', 'karaoke', 'practice-duet.wav')
        media = MediaRef(MediaSource.LOCAL, str(sample), title='Mariana practice duet', duration=6)
        _ensure_media_playable(media)
        play_local_default_player(str(sample), _songindex=None, media=media)
        snapshot = vas.controller.snapshot()
        if not snapshot.media or snapshot.media.stable_id != media.stable_id:
            raise ValueError('The practice duet could not be loaded.')
        KARAOKE.install(snapshot, read_score(sample.with_suffix('.json')))
        if current_session() is not None or (sys.stdin.isatty() and sys.stdout.isatty()):
            return karaoke_command(['start'])
        write('Practice duet loaded. Use karaoke start to sing along.')
        return
    snapshot = vas.controller.snapshot()
    if operation == 'import' and len(args) == 1:
        KARAOKE.install(snapshot, read_score(Path(args[0]).expanduser()))
    elif operation == 'compare' and len(args) == 2:
        from mariana.karaoke_ttml import compare
        digest, duration = KARAOKE.recording(snapshot)
        score = compare(Path(args[0]).expanduser(), Path(args[1]).expanduser(), digest, duration)
        KARAOKE.install(snapshot, score)
    elif operation == 'invite' and args:
        KARAOKE.export_invite(snapshot, Path(args[0]).expanduser(), ' '.join(args[1:]) or None)
        write(f'Practice invitation saved to {args[0]}.')
        return
    elif operation == 'open' and len(args) == 1:
        invite = KARAOKE.open_invite(snapshot, Path(args[0]).expanduser())
        write(f"Practice invitation · {invite['part'] or 'all voices'} · {invite['start_ms'] / 1000:g}s. "
              "Use karaoke accept to seek and select the part.")
        return
    elif operation == 'accept' and not args:
        def jump(seconds):
            current = vas.controller.snapshot()
            if not current.media or current.media.stable_id != snapshot.media.stable_id:
                raise ValueError('The recording changed. Reopen the invitation.')
            try:
                vas.controller.seek(seconds, origin='cli')
            except PlaybackError as error:
                raise ValueError(str(error)) from error
        invite = KARAOKE.accept_invite(snapshot, jump)
        write(f"Practice cue selected · {invite['part'] or 'all voices'} · {invite['start_ms'] / 1000:g}s.")
        return
    elif operation == 'export' and len(args) == 1:
        score, _ = KARAOKE.active(snapshot)
        target = Path(args[0]).expanduser()
        with target.open('x', encoding='utf-8') as stream:
            json.dump(score.data, stream, ensure_ascii=False, separators=(',', ':'))
        write(f'Exported karaoke timing to {target}.')
        return
    elif operation == 'clear' and not args:
        KARAOKE.forget(snapshot)
        write('Karaoke timing removed for the current recording.')
        return
    elif operation == 'start' and not args:
        from mariana.karaoke_stage import sing
        KARAOKE.active(snapshot)
        if current_session() is None and not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise ValueError('Use karaoke start in an interactive terminal or use karaoke current.')
        performance = KARAOKE.begin_stage()
        try:
            sing(KARAOKE, vas.controller.snapshot, process, SETTINGS.get('appearance', {}),
                 lambda: visible and not performance.is_set() and FOCUS_MODE.allows_command(['karaoke', 'start'])
                 and not _SESSION_REPLAY_ACTIVE.is_set())
        finally:
            KARAOKE.end_stage(performance)
        return
    elif operation == 'stop' and not args:
        write('Closing the singing view.' if KARAOKE.stop() else 'The terminal singing view is closed.')
        return
    elif operation in {'previous', 'next'} and not args:
        score, position = KARAOKE.active(snapshot)
        target = score.seek_line(position, operation == 'next') / 1000
        try:
            vas.controller.seek(target, origin='cli')
        except PlaybackError as error:
            raise ValueError(str(error)) from error
        return
    elif operation == 'singers' and not args:
        score, _ = KARAOKE.active(snapshot)
        write(' · '.join(score.singers))
        return
    elif operation == 'part' and args:
        part = KARAOKE.select(snapshot, ' '.join(args))
        write(f'Practicing {part or "all voices"}.')
        return
    elif operation == 'vocals' and len(args) == 1:
        try:
            _karaoke_vocals(snapshot, args[0].casefold())
        except (PlaybackError, StemError) as error:
            raise ValueError(str(error)) from error
        write(f'Original vocals {args[0]}.')
        return
    elif operation == 'current' and not args:
        from mariana.karaoke_stage import stage_lines
        score, position = KARAOKE.active(snapshot)
        write(''.join(text for _, text in stage_lines(score, position, KARAOKE.part)))
        return
    elif operation != 'status' or args:
        raise ValueError(KARAOKE_USAGE)
    state = KARAOKE.stage(snapshot)
    write(f"Karaoke ready · {state['score']:.2%} · {state['source']} · karaoke start" if state['available']
          else 'Karaoke unavailable · ' + state['reason'])
    return state


def timed_lyrics_command(arguments):
    """Inspect synchronized lyrics without creating another playback clock."""
    operation = arguments[0].casefold() if arguments else 'status'
    usage = 'Usage: lyrics current [--refresh] | search TITLE [--artist ARTIST] | pick N | status | offset <signed-ms> | hide'
    snapshot = vas.controller.snapshot()
    origin = paired_picture.browser()
    if origin is not None and getattr(origin, 'lyrics_target', None) and origin.lyrics_target != snapshot.session_id:
        raise ValueError('The recording changed. Open Lyrics again.')
    if operation != 'hide':
        TIMED_LYRICS.update_playback(snapshot, session_id=snapshot.session_id)
    if operation == 'status' and len(arguments) <= 1:
        state = TIMED_LYRICS.projection()
    elif operation == 'hide' and len(arguments) == 1:
        state = TIMED_LYRICS.hide()
    elif operation in ('search', 'pick'):
        if snapshot.media is None:
            raise ValueError('No media is active')
        _ensure_media_playable(snapshot.media)
        if operation == 'search' and len(arguments) > 1:
            split = arguments.index('--artist') if '--artist' in arguments else len(arguments)
            title = ' '.join(arguments[1:split]).strip()
            artist = ' '.join(arguments[split+1:]).strip()
            if not title or (split < len(arguments) and not artist):
                raise ValueError(usage)
            state = TIMED_LYRICS.request(media_id=snapshot.media.stable_id, query=(title, artist))
        elif operation == 'pick' and len(arguments) == 2 and arguments[1] in '123456' and len(arguments[1]) == 1:
            state = TIMED_LYRICS.request(media_id=snapshot.media.stable_id, choice=int(arguments[1]),
                                         ticket=(origin.lyrics_ticket if getattr(origin, 'lyrics_ticket', None) is not None
                                                 else TIMED_LYRICS.projection().get('ticket')))
        else:
            raise ValueError(usage)
        if DESKTOP_CONTROL.enabled:
            DESKTOP_CONTROL.emit('lyrics', TIMED_LYRICS.projection())
    elif operation == 'current' and arguments[1:] in ([], ['--refresh']):
        if snapshot.media is None:
            raise ValueError('No media is active')
        _ensure_media_playable(snapshot.media)
        state = TIMED_LYRICS.request(
            media_id=snapshot.media.stable_id, refresh=arguments[1:] == ['--refresh'],
        )
        if DESKTOP_CONTROL.enabled:
            # A repeated request can reuse an unchanged, already loaded projection.
            DESKTOP_CONTROL.emit('lyrics', TIMED_LYRICS.projection())
    elif operation == 'offset' and len(arguments) == 2 and re.fullmatch(r'[+-]?\d{1,6}', arguments[1]):
        if snapshot.media is None:
            raise ValueError('No media is active')
        state = TIMED_LYRICS.set_offset(snapshot.media.stable_id, int(arguments[1]))
    else:
        raise ValueError(usage)
    if operation == 'current' and snapshot.media and snapshot.media.source.value == 'youtube':
        part = getattr(snapshot, 'current_chapter', None)
        if part and len(snapshot.media.chapters) > 1:
            from mariana.chapter_lyrics import chapter_track
            track = chapter_track(snapshot)
            if track:
                IPrint(f"Lyrics for {track.artist or 'Unknown artist'} — {track.title}", visible=visible)
    IPrint(f"Lyrics: {state['state']} | offset {state['offset_ms']:+d} ms", visible=visible)
    if operation == 'status' and state.get('lookup'):
        info = state['lookup']
        query = state.get('query') or ['', '']
        if query[1]:
            IPrint(' · '.join(x for x in (query[1], info.get('album'), info.get('source')) if x), visible=visible)
        if info.get('musicbrainz'):
            IPrint('MusicBrainz · ' + info['musicbrainz'], visible=visible)
        if 'http' in info:
            IPrint(f"{info['http']} network calls · {info['hits']} cache hits", visible=visible)
        if info.get('requests'):
            IPrint(f"LRCLIB · {info['records']} distinct records", visible=visible)
        if info.get('other'):
            IPrint(info['other'], visible=visible)
    if state.get('active'):
        IPrint(state['active']['text'], visible=visible)
    elif state.get('plain') and operation == 'status':
        IPrint(state['plain'], visible=visible)
    elif state.get('unavailable_reason'):
        IPrint(state['unavailable_reason'], visible=visible)
    if state.get('matches'):
        for number, match in enumerate(state['matches'], 1):
            seconds = round(match.get('duration') or 0)
            length = f"{seconds//60}:{seconds%60:02d}" if seconds else "—"
            kind = 'word-timed' if match.get('wordTimed') else 'synced' if match['timed'] else 'plain'
            album = ' · ' + match['album'] if match['album'] else ''
            IPrint(f"{number}. {match['artist']} — {match['title']}{album} · {length} · {kind}", visible=visible)
        IPrint('Select a recording with lyrics pick N.', visible=visible)
    elif operation in ('search', 'pick') and state.get('state') == 'loading':
        IPrint('Use lyrics status to see results.', visible=visible)
    if state.get('attribution'):
        IPrint(state['attribution'], visible=visible)
    return state

def video_command(arguments):
    """Open the separate video window, close it, or inspect video readiness."""
    operation = arguments[0].casefold() if arguments else 'status'
    usage = 'Usage: video [open|close|status|filter|detect|mini [close]]'
    origin = paired_picture.browser()
    if operation == 'mini':
        if origin is not None:
            raise VideoUnavailable('Use Mini in the browser toolbar.')
        if len(arguments) > 2 or (len(arguments) == 2 and arguments[1].casefold() != 'close'):
            raise ValueError('Usage: video mini [close]')
        opening = len(arguments) == 1
        if opening and not _cli_video_allowed():
            raise VideoUnavailable('Mini player unavailable during this session.')
        if DESKTOP_CONTROL.enabled:
            DESKTOP_CONTROL.emit('video-window', {'open': opening, 'mini': True})
        else:
            from mariana import mini_widget
            if opening:
                mini_widget.show(vas.controller.snapshot, _desktop_control_request, _cli_video_allowed,
                                 _is_media_blocked, lambda: visual_occasion(SETTINGS))
            else:
                mini_widget.close()
            CLI_VIDEO.compact = opening
        IPrint('Mini player opened.' if opening else 'Mini player closed.', visible=visible)
        return {'open': opening}
    if operation == 'detect' and origin is not None:
        raise VideoUnavailable('Object detection belongs to the native terminal window.')
    if operation == 'detect':
        option = arguments[1].casefold() if len(arguments) > 1 else 'status'
        if DESKTOP_CONTROL.enabled:
            raise VideoUnavailable('Object boxes are available in the standalone CLI/TUI video window.')
        if option == 'on' and len(arguments) == 3:
            if not detection_runtime_available():
                raise VideoUnavailable('Install onnxruntime in your source Python environment before enabling object detection.')
            try:
                model = detection_model_path(arguments[2])
            except (OSError, RuntimeError, ValueError):
                raise VideoUnavailable('Choose an existing local .onnx model no larger than 160 MiB.') from None
            CLI_VIDEO.configure_detector(model)
        elif option == 'off' and len(arguments) == 2:
            CLI_VIDEO.configure_detector(None)
        elif option != 'status' or len(arguments) > 2:
            raise ValueError('Usage: video detect [status|off|on "<model.onnx>"]')
        state = CLI_VIDEO.detector_status()
        messages = {
            'waiting': 'Waiting for the standalone picture window.',
            'loading': 'Loading the local detection model.',
            'ready': 'Object boxes enabled.',
            'error': 'Could not run this model. Choose a fixed-size detection export with integrated NMS off.',
            'off': 'Object boxes disabled.',
        }
        IPrint(messages[state], visible=visible)
        return {'detector': state}
    if operation == 'filter':
        if len(arguments) == 2 and arguments[1].casefold() == 'list':
            label = ', '.join(VIDEO_FILTERS)
            IPrint(label, visible=visible)
            return label
        target = VIDEO if origin is None else paired_picture.active(origin)[0].player
        if len(arguments) <= 2 and (len(arguments) == 1 or arguments[1].casefold() == 'status'):
            effect = target.status()['filter']
        elif len(arguments) in {2, 3}:
            effect = target.configure_filter(arguments[1], arguments[2] if len(arguments) == 3 else None)['filter']
        else:
            raise ValueError('Usage: video filter [list|status|preset] [threshold]')
        label = VIDEO_FILTERS[effect['preset']]['label']
        if effect['preset'] == 'threshold':
            label += f" ({effect['threshold']}%)"
        IPrint(f'Video filter: {label}', visible=visible)
        return effect
    if operation not in {'open', 'close', 'status'} or len(arguments) > 1:
        raise ValueError(usage)
    if operation == 'status' and (origin := paired_picture.browser()) is not None:
        state = paired_picture.status(origin)
        IPrint(f'Controller video · {state}', visible=visible)
        return {'state': state}
    if operation == 'status':
        state = VIDEO.status()
        if not DESKTOP_CONTROL.enabled:
            state = {**state, 'window': CLI_VIDEO.status()}
        window = state.get('window', {})
        measures = []
        if window.get('revision') == state.get('revision'):
            for key, label, unit in [('first_frame_ms', 'first picture', ' ms'),
                                     ('last_seek_ms', 'seek to picture', ' ms'), ('stalls', 'picture stalls', ''),
                                     ('decoder_starts', 'picture decoder starts', '')]:
                if key in window:
                    measures.append(f"{label} {window[key]}{unit}")
        IPrint(
            f"Video: {state['state']}"
            + (f" | {state['stage']} ({state.get('elapsed_seconds', 0)}s)" if state.get('stage') else '')
            + (f" | picture {state['picture_height']}p" if state.get('picture_height') else '')
            + (f" | window {state['window']['state']}" if 'window' in state else '')
            + (f" | {state['error']}" if state.get('error') else '')
            + (f" | {state['window']['error']}" if state.get('window', {}).get('error') else '')
            + (f" | {state['media_id'][:8]}" if state.get('media_id') else '')
            + ''.join(f' | {measure}' for measure in measures),
            visible=visible,
        )
        return state
    if paired_picture.browser() is not None:
        media = vas.controller.snapshot().media
        if operation == 'open':
            _ensure_media_playable(media)
        state = _request_current_picture(media, 'video' if operation == 'open' else 'audio')
        IPrint('Opening video in this controller.' if operation == 'open' else 'Controller picture closed.', visible=visible)
        return state
    if operation == 'open':
        snapshot = vas.controller.snapshot()
        if DESKTOP_CONTROL.enabled:
            _ensure_media_playable(snapshot.media)
            state = VIDEO.request('video', expected_media=snapshot.media)
            DESKTOP_CONTROL.emit('video-window', {'open': True})
        else:
            state = _request_current_picture(snapshot.media, 'video')
        IPrint('Opening the separate video window.', visible=visible)
        return state
    if DESKTOP_CONTROL.enabled:
        DESKTOP_CONTROL.emit('video-window', {'open': False})
    else:
        with _VIDEO_WINDOW_LOCK:
            CLI_VIDEO.close()
            VIDEO.request('audio')
    IPrint('Closing the separate video window.', visible=visible)
    return {'open': False}


def forward_command(arguments):
    """Forward named requests through the active profile's graph before opening a source."""
    from mariana.extractor_urls import youtube_recording_id
    from mariana.forwarding import ForwardGraph, describe_route, edit_graph

    usage = ('forward bind <name> <library-number|YouTube-URL> | add/remove <from> <to> | '
             'unbind <name> | resolve/play <name> | viewgraph [name] [--visual]')
    action = arguments[0].casefold() if arguments else 'help'
    if action == 'help' and len(arguments) <= 1:
        IPrint(usage, visible=visible)
        return
    if action == 'bind' and len(arguments) == 3:
        name, reference = arguments[1:]
        if reference.isascii() and reference.isdecimal():
            media = _library_media(int(reference))
            if media.provenance != 'library':
                raise ValueError('Choose an indexed local recording.')
            target = 'library:' + media.stable_id
        else:
            video_id = youtube_recording_id(reference)
            if not video_id:
                raise ValueError('Choose a library number or a canonical YouTube recording URL.')
            target = 'youtube:' + video_id
        edit_graph(DATABASE, action, name, target)
    elif action in {'add', 'remove'} and len(arguments) == 3:
        edit_graph(DATABASE, action, arguments[1], arguments[2])
    elif action == 'unbind' and len(arguments) == 2:
        edit_graph(DATABASE, action, arguments[1])
    elif action == 'viewgraph':
        visual = arguments[-1:] == ['--visual']
        names = arguments[1:-1] if visual else arguments[1:]
        if len(names) > 1 or any(name.startswith('--') for name in names):
            raise ValueError(usage)
        start = names[0] if names else None
        graph = ForwardGraph.load(DATABASE)
        if visual:
            from mariana.forward_diagram import write_diagram

            asset = RUNTIME_PATHS.resource('web', 'player', 'forward-graph.js')
            if not asset.is_file():
                asset = Path(getattr(sys, '_MEIPASS', CURDIR)) / 'web/player/forward-graph.js'
            if not asset.is_file():
                raise ValueError('The forwarding diagram viewer is missing from this installation.')
            page = write_diagram(graph, start, asset, RUNTIME_PATHS.temporary)
            if not webbrowser.open(page.resolve().as_uri()):
                IPrint(f'Open the forwarding diagram in your browser: {page}', visible=visible)
            else:
                IPrint('Forwarding diagram opened in your browser.', visible=visible)
        else:
            IPrint(graph.view(start), visible=visible)
        return
    elif action in {'play', 'resolve'} and len(arguments) == 2:
        path, target = ForwardGraph.load(DATABASE).resolve(arguments[1])
        IPrint(describe_route(path, target), visible=visible)
        if action == 'resolve':
            return
        kind, identity = target.split(':', 1)
        if kind == 'library':
            row = DATABASE.fetchone("SELECT canonical_path FROM library_files WHERE library_id=? AND state='available'", (identity,))
            if row is None or not Path(row['canonical_path']).is_file():
                raise ValueError('The forwarding destination is unavailable in this listener profile.')
            media = _indexed_local_playback_media(MediaRef(MediaSource.LOCAL, row['canonical_path'], stable_id=identity))
            _ensure_media_playable(media)
            play_local_default_player(media.original_uri, None, media=media)
        else:
            url = f'https://www.youtube.com/watch?v={identity}'
            media = MediaRef(MediaSource.YOUTUBE, url)
            _ensure_media_playable(media)
            play_vas_media(url, single_video=True, media_ref=media)
        return
    else:
        raise ValueError(usage)
    IPrint('Media forwarding graph saved.', visible=visible)


def _play_canonical_match(row, query, presentation):
    """Replay a remembered canonical item instead of a fresh provider result.

    Returns True when the match was played (callers skip the provider
    search); False when playback should fall through to a fresh search
    (unsupported remembered types or missing local files).
    """
    source = row["source"] if isinstance(row, dict) else row[1]
    uri = row["original_uri"] if isinstance(row, dict) else row[2]
    title = (row["title"] if isinstance(row, dict) else row[3]) or query
    artist = row["artist"] if isinstance(row, dict) else row[4]
    if source == MediaSource.YOUTUBE.value:
        IPrint(f'Playing previously streamed match: {title}', visible=visible)
        play_vas_media(media_name=title, media_url=uri, single_video=True,
                       **_presentation_options(presentation))
        return True
    if source == MediaSource.LOCAL.value:
        if not Path(uri).is_file():
            IPrint('Saved copy is unavailable; searching fresh results instead.', visible=visible)
            return False
        capabilities = row["capabilities_json"] if isinstance(row, dict) else row[5]
        media = MediaRef(
            MediaSource.LOCAL, uri, title=title, artist=artist,
            capabilities=MediaCapabilities.from_json(capabilities),
            provenance='history',
        )
        IPrint(f'Playing saved copy: {title}', visible=visible)
        play_local_default_player(uri, None, media=media, **_presentation_options(presentation))
        return True
    return False


def lyrics_ops(show_window):
    global lyrics_saved_for_song, currentsong, ISDEV
    global visible

    refresh_lyrics = not (lyrics_saved_for_song == currentsong) # Song has changed since last save of lyrics,
                                                                # need to refresh the lyrics to match the current audio
    get_related = SETTINGS['get related songs']

    if current_media_type == 0:
        IPrint('Loading lyrics window for YT stream (Time taking)...', visible=visible)
        get_lyrics.show_window(refresh_lyrics = refresh_lyrics,
                                max_wait_lim = max_wait_limit_to_get_song_length,
                                get_related=get_related,
                                show_window=show_window,
                                weblink=currentsong[1],
                                visible=visible,
                                isYT=1)
    elif current_media_type == 1:
        IPrint('Loading lyrics window for online media stream (Time taking)...', visible=visible)
        get_lyrics.show_window(refresh_lyrics = refresh_lyrics,
                                max_wait_lim = max_wait_limit_to_get_song_length,
                                get_related=get_related,
                                show_window=show_window,
                                visible=visible,
                                weblink=currentsong)
    elif current_media_type == 2:
        IPrint('Lyrics for webradio are not supported', visible=visible)
    elif current_media_type == 3:
        IPrint('Lyrics for reddit sessions are not supported', visible=visible)


    if current_media_type is not None:
        lyrics_saved_for_song = currentsong

    # elif ISDEV: # Song hasn't changes, no need to refresh lyrics
    #             # Just re-display the existing one
    #     print('Lyrics have already been loaded')

    if current_media_type is None:
        get_related = SETTINGS['get related songs']
        if get_related and lyrics_saved_for_song == currentsong: # True only if the audio has changed.
                                                                 # If it has, we need to get the related audios ONLY IF it is enabled in settings
                                                                 # If it's still the same audio, no need to get related audios again
            get_related = False

        refresh_lyrics = get_related

        if currentsong:
            if os.path.isfile(currentsong):
                from mariana.terminal_io import current_session
                if show_window and current_session() is None:
                    IPrint(lyrics_window_note, visible=visible)
                get_lyrics.show_window(refresh_lyrics = refresh_lyrics,
                                       max_wait_lim = max_wait_limit_to_get_song_length,
                                       get_related = get_related,
                                       show_window = show_window,
                                       visible=visible,
                                       songfile = currentsong)
                lyrics_saved_for_song = currentsong

def display_and_choose_podbean(latest_podbeans, commandslist, result_count, is_rss=False):

    podtype = ['podbean', 'rss'][is_rss]

    latest_podbeans_table = []
    for pod in latest_podbeans[:result_count]:
        table_items_1 = [text_overflow_prettify(pod[key].strip('.'), length_thresh=60) if pod.get(key) else None for key in ['title', 'caption'] ]
        table_items_2 = [pod.get('pub_date'), pod.get('is_explicit')]
        table_items = table_items_1+table_items_2
        latest_podbeans_table.append(table_items)

    if commandslist[0].startswith('.'):
        podbean_index = str(result_count)
    else:
        IPrint(tbl([(i+1, *j) for i, j in enumerate(latest_podbeans_table)],
                    # missingval=f'{colored.fg("red")}( N/A ){colored.attr("reset")}',
                    missingval='( N/A )',
                    headers=('#', ['pod', 'title'][is_rss], 'caption', 'published on', 'is explicit'),
                    tablefmt='pretty',
                    colalign=('center','left',)),
                    visible=visible)
        IPrint('', visible=visible)
        podbean_index = input(f"{colored.fg('light_slate_blue')}Enter {podtype} session number to tune into: {colored.fg('navajo_white_1')}")
        print(colored.attr('reset'), end='')


    if podbean_index.isnumeric():
        podbean_index = int(podbean_index)-1
        if podbean_index in range(len(latest_podbeans_table)):
            IPrint(f"Attempting to play {podtype}: {colored.fg('green_1')}{latest_podbeans[podbean_index]['title']}{colored.attr('reset')}", visible=visible)
            if latest_podbeans[podbean_index].get('url'):
                episode = latest_podbeans[podbean_index]
                if caption := episode.get('caption'):
                    if visible:
                        caption_shortened_1, caption_shortened_2 = text_overflow_prettify(caption, length_thresh=200, end_length=16, as_tuple=True)
                        caption_shortened_formatted = f"{colored.fg('hot_pink_1a')}{caption_shortened_1}"\
                                                      f"{colored.fg('aquamarine_1b')}..."\
                                                      f"{colored.fg('hot_pink_1a')}{caption_shortened_2}"\
                                                      f"{colored.attr('reset')}"

                        print(caption_shortened_formatted) # This will only print if `visible` == True

                resolver_data = {
                    key: value
                    for key, value in {
                        'description': episode.get('caption'),
                        'published': episode.get('pub_date'),
                        'explicit': episode.get('is_explicit'),
                        'artwork': episode.get('artwork'),
                    }.items()
                    if value not in (None, '')
                }
                stable_id = episode.get('stable_id')
                identity_kind = episode.get('identity_kind')
                if isinstance(stable_id, str) and isinstance(identity_kind, str):
                    resolver_data['podcast_identity_kind'] = identity_kind
                else:
                    stable_id = ''
                podcast_media = MediaRef(
                    MediaSource.PODCAST,
                    episode['url'],
                    title=episode.get('title'),
                    stable_id=stable_id,
                    resolver_data=resolver_data,
                    provenance='podcast-feed',
                    capabilities=MediaCapabilities(metadata_available=True),
                )
                play_vas_media(media_url = episode['url'],
                               media_type='general',
                               show_link_chosen_msg=False,
                               media_ref=podcast_media)

    elif podbean_index.strip() == '':
        SAY(visible=visible,
            display_message=f'No {podtype} session number entered, skipping',
            log_message=f'{podtype.title()} session index left empty, skipped',
            log_priority=3)

    else:
        SAY(visible=visible,
            display_message=f'You have entered an invalid {podtype} session number',
            log_message=f'Invalid {podtype} session number entered',
            log_priority=2)

def _command_rejection(line, message):
    from mariana.command_assist import command_corrections
    from mariana.command_diagnostics import record_rejection

    record_rejection()
    choices = command_corrections(line)
    if not choices:
        return message
    return message + '\nDid you mean ' + ' or '.join(choice.label for choice in choices) + '? Edit the command and submit it again.'


def process(command, *, native_terminal=False, offer_youtube_signin=True):
    global _sound_files_names_only, visible, currentsong, isplaying, ismuted, cached_volume
    global current_media_type, DEFAULT_EDITOR, YOUTUBE_PLAY_TYPE, lyrics_saved_for_song

    raw_command = command
    command = normalize_command(command)
    try:
        commandslist = split_command(command.strip())
    except CommandSyntaxError as error:
        SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)
        return None

    fx_words = tuple(word.casefold() for word in commandslist)
    if fx_words in {('fx', 'mic', 'off'), ('fx', 'off'), ('fx', 'pulse', 'off'),
                    ('fx', 'pulse', 'bypass'), ('fx', 'pulse', 'close')}:
        IPrint(FX.command(list(fx_words[1:])), visible=visible)
        return None

    # Capture must be stoppable after focus mode or session replay takes ownership.
    if [word.casefold() for word in commandslist] == ['speech', 'stop']:
        try:
            speech_command(['stop'])
        except ValueError as error:
            IPrint(_command_rejection(raw_command, str(error)), visible=visible)
        return None

    if fx_words[:1] == ('web',) and '--public' in fx_words and not native_terminal:
        IPrint('Start public web sessions at the native host prompt.', visible=visible)
        return None

    if fx_words == ('live', 'stop') and native_terminal:
        IPrint(LIVE_ROOMS.command(['stop']), visible=visible)
        return None

    if _SESSION_REPLAY_ACTIVE.is_set() and commandslist and commandslist[0].casefold() not in {
        'session', 'help', 'h', '?', 'exit', 'quit', 'lyrics',
    }:
        IPrint('Session replay owns playback and queue changes; use session stop first.', visible=visible)
        return None

    if len(commandslist) == 2 and commandslist[0].casefold() == 'play' and commandslist[1].startswith('@'):
        commandslist = ['forward', 'play', commandslist[1]]

    if (commandslist and commandslist[0].casefold() == 'schedule'
            and not native_terminal and paired_picture.browser() is None):
        IPrint('Manage the schedule at the host terminal.', visible=visible)
        return None
    if commandslist and commandslist[0].casefold() == 'live':
        if not native_terminal:
            IPrint('Manage Live Rooms at the host terminal.', visible=visible)
            return None
        if not visible or _SESSION_REPLAY_ACTIVE.is_set():
            IPrint('Use Live Rooms at a visible host prompt outside replay.', visible=visible)
            return None
    if commandslist and not FOCUS_MODE.allows_command(commandslist):
        IPrint(
            _focus_status_text(FOCUS_MODE.status()) if FOCUS_MODE.recovery_required else
            'Focus mode is active. Media switching, discovery, downloads, settings, and queue edits are locked.',
            visible=visible,
        )
        return None

    if commandslist and commandslist[0].casefold() == "recall":
        if not native_terminal or not visible:
            IPrint("Manage command recall from your own console.", visible=visible)
            return None
        from mariana.terminal_history import SessionHistory
        action = " ".join(commandslist[1:]).casefold() or "status"
        IPrint(SessionHistory().manage(action), visible=visible)
        return None

    presentation = None
    try:
        commandslist = _expand_relative_library_target(commandslist)
    except ValueError as error:
        IPrint(_command_rejection(raw_command, str(error)), visible=visible)
        return None
    if commandslist and commandslist[0] in {'/ys', '/youtube-search', '/yl', '/youtube-link', '/ml', '/media-link'}:
        try:
            commandslist, presentation = presentation_arguments(commandslist)
        except VideoUnavailable as error:
            IPrint(_command_rejection(raw_command, str(error)), visible=visible)
            return None

    try:
        if vas.controller.snapshot().state == PlaybackState.IDLE and isplaying:
            currentsong = None
            isplaying = False
    except Exception:
        pass

    if commandslist:
        routed = {
            'h': help_command,
            'help': help_command,
            '?': help_command,
            'autoplay': autoplay_command,
            'autonext': autoplay_command,
            'catalog': catalog_command,
            'loop': loop_command,
            'waveform': waveform_command,
            'restart': restart_command,
            '..': lambda values: restart_command(values, start_playing=True),
            'discord': discord_command,
            'desktop': desktop_command,
            'theme': theme_command,
            'tui': tui_command,
            'web': web_session_command,
            'banner': banner_command,
            'home': home_command,
            'profile': profile_command,
            'accounts': accounts_command,
            'artist': artist_command,
            'forward': forward_command,
            'thumb': thumb_command,
            'soundbank': soundbank_command,
            'tone': tone_command,
            'speech': speech_command,
            'karaoke': karaoke_command,
            'dj': lambda values: dj_command(values, native_terminal=native_terminal),
            'clip': clip_command,
            'fx': lambda args: IPrint(FX.command(args), visible=visible),
            'eq': eq_command,
            'stems': stems_command,
            'crossfade': crossfade_command,
            'video': video_command,
            'speed': speed_command,
            'focus': focus_command,
            'chapters': chapters_command,
            'streams': streams_command,
            'captions': captions_command,
            'avsync': avsync_command,
            'media': lambda values: media_command(values, native_terminal=native_terminal),
            'metadata': lambda values: media_command(['metadata', *values]),
            'archivebook': archivebook_command,
            'librivox': librivox_command,
            'rename': rename_command,
            'station': station_command,
            'similar': similarity_command,
            'download-ya': download_audio_command,
            'download-yv': download_video_command,
            'rate': rating_command,
            'rating': rating_command,
            '.rating': lambda values: rating_command(values, play=True),
            'ratings': ratings_command,
            'session': session_command,
            'schedule': lambda args: IPrint(SCHEDULE.command(args), visible=visible),
            'live': lambda args: _live_host_command(args, native_terminal),
            'duck': lambda args: IPrint(vas.controller.mic_duck.command(args), visible=visible),
            'explore': lambda args: IPrint(
                (EXPLORER if native_terminal else Explorer(ALBUMS, IDENTITY.musicbrainz)).command(args), visible=visible
            ),
            'jam': jam_command,
            'fanroom': fanroom_command,
            'room': room_command,
            'fav': favorite_command,
            '.fav': lambda values: favorite_command(values, play=True),
            'block': block_command,
            'unblock': lambda values: block_command(values, unblock=True),
            'blocked': blocked_command,
            'region': region_command,
            'regions': regions_command,
            'next': lambda values: navigation_command('next', values),
            'prev': lambda values: navigation_command('prev', values),
            '.next': lambda values: navigation_command('.next', values),
            '.prev': lambda values: navigation_command('.prev', values),
        }
        if commandslist[0].casefold() == 'podbean' and (
            len(commandslist) == 1 or commandslist[1].casefold() != 'vendors'
        ):
            routed['podbean'] = podbean_command
        if handler := routed.get(commandslist[0].casefold()):
            try:
                result = handler(commandslist[1:])
                return False if handler in (tui_command, web_session_command) and result is False else None
            except MediaFailure as error:
                message = display_media_error(str(error))
                SAY(visible=visible, display_message=message,
                    log_message=f'{commandslist[0]} command failed: {message}', log_priority=2)
                return None
            except (
                AlbumError,
                DownloadJobError,
                FocusModeError,
                LibraryError,
                RadioError,
                PlaybackError,
                StationError,
                StationSeedError,
                YouTubeError,
                ValueError,
                OSError,
            ) as error:
                SAY(
                    visible=visible,
                    display_message=_command_rejection(raw_command, str(error)),
                    log_message=f'{commandslist[0]} command failed: {error}',
                    log_priority=2,
                )
                return None

    if commandslist != []:  # Atleast 1 word

        # Quitting the player
        if commandslist[0].casefold() in {'exit', 'quit'}:
            try:
                yes, values = _confirmation_bypass(commandslist[1:])
            except ValueError as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)
                return None
            if values:
                SAY(
                    visible=visible,
                    display_message='Usage: exit|quit [y|yes|--yes]',
                    log_message='Invalid exit confirmation bypass',
                    log_priority=2,
                )
                return None
            if yes:
                return False
            perm = input(colored.fg('light_red')+'Do you want to exit? [Y]es, [N]o (default = N): '+colored.fg('magenta_3c'))
            print(colored.attr('reset'), end = '')
            if perm.strip().lower() in {'y', 'yes'}:
                return False

        elif commandslist in (['all'], ['all*']):
            _refresh_scanned_library()
            rescount = MAX_RESULT_COUNT
            results_enum = enumerate(
                _sound_files_names_only if commandslist == ['all*'] else _sound_files_names_only[:rescount]
            )
            rows = []
            for index, name in ((i + 1, value) for i, value in results_enum):
                media = _library_media(index)
                size, media_type = _media_listing_fields(media)
                rows.append((
                    index,
                    _active_media_marker(media),
                    _blocked_label(name, media),
                    *_preference_markers(media),
                    size,
                    media_type,
                ))
            IPrint(
                tbl(
                    rows,
                    headers=('#', 'Now', 'Media', 'Fav', 'Rating', 'Size', 'Media format'),
                    tablefmt='plain',
                ),
                visible=visible,
            )

        # TODO: Need to display files in n columns (Mostly 3 cols) depending upon terminal size (dynamically...)
        elif commandslist[0] in ['list', 'ls']:
            _refresh_scanned_library()

            if len(_sound_files) != 0:
                # TODO: Get values for `order_results` and `order_type` from SETTINGS
                indices = [] # Indices of audios to be displayed
                rescount = FALLBACK_RESULT_COUNT
                order_results = False
                order_type = 1 # Default value (1): Display in ascending order

                if 'o' in commandslist[1:]:
                    order_results = True
                if 'desc' in commandslist[1:]:
                    order_type = 0

                range_command_is_valid = True
                if '-' in command:

                    _command = command.replace('o', '').replace('desc', '')
                    _command = _command.strip().lstrip(commandslist[0]).split('-')

                    if len(_command) == 2:
                        try:
                            ls_x_to_y = list(map(lambda i:int(i.strip()), _command))
                            ls_x_to_y[0] -= 1
                            if ls_x_to_y[0] < ls_x_to_y[1]:
                                indices = list(range(*ls_x_to_y))
                            else:
                                SAY(visible=visible,
                                    display_message = 'Range order is reversed. It should be lower to upper',
                                    log_message = 'Invalid order of bounds for listing range of audios',
                                    log_priority = 2)
                                range_command_is_valid = False
                        except Exception:
                            SAY(visible=visible,
                                display_message = 'Invalid bounds for listing range of audios',
                                log_message = 'Invalid bounds for listing range of audios',
                                log_priority = 2)
                            range_command_is_valid = False
                    else:
                        SAY(visible=visible,
                            display_message = 'Invalid command for listing a range of audios',
                            log_message = 'Invalid command for listing a range of audios',
                            log_priority = 2)
                        range_command_is_valid = False
                else:
                    _commandslist = commandslist.copy()

                    if 'o' in commandslist: _commandslist.remove('o')
                    if 'desc' in commandslist: _commandslist.remove('desc')
                    if len([i for i in commandslist if i.isnumeric()]) == 1:
                        if commandslist[1].isnumeric():
                            rescount = int(commandslist[1])
                    else:
                        for i in commandslist[1:]:
                            if i.isnumeric():
                                if int(i)-1 not in indices:
                                    indices.append(int(i)-1)


                if indices:
                    results = [_sound_files_names_only[index] for index in indices]
                    results_enum = list(zip(indices, results))
                    if order_results:
                        results_enum = sorted(results_enum, key = lambda x: x[0], reverse = not order_type)

                if len([i for i in commandslist if i.isnumeric()]) == 0 and '-' not in command and len(commandslist) != 1:
                    # List files matching provided regex pattern
                    # Need to implement a check to validate the provided regex pattern
                    print(f'Regex search is still in progress... The developer {colored.fg("magenta_3a")}@{SYSTEM_SETTINGS["about"]["author"]}{colored.attr("reset")} will add this feature shortly...')
                    # regex_pattern
                    # regexp = re.compile(regex_pattern)

                else:
                    if len([i for i in commandslist if i.isnumeric()]) in [0, 1] and '-' not in command:
                        results_enum = list(enumerate(_sound_files_names_only[:rescount]))
                        if order_results:
                            results_enum = sorted(results_enum, key = lambda x: x[0], reverse = not order_type)

                    if indices or len([i for i in commandslist if i.isnumeric()]) in [0, 1]:
                        if range_command_is_valid:
                            rows = []
                            for i, name in results_enum:
                                media = _library_media(i + 1)
                                size, media_type = _media_listing_fields(media)
                                rows.append((
                                    i + 1,
                                    _active_media_marker(media),
                                    _blocked_label(name, media),
                                    *_preference_markers(media),
                                    size,
                                    media_type,
                                ))
                            IPrint(
                                tbl(
                                    rows,
                                    headers=('#', 'Now', 'Media', 'Fav', 'Rating', 'Size', 'Media format'),
                                    tablefmt='plain',
                                ),
                                visible=visible,
                            )


            else:
                SAY(visible=visible,
                    log_message='User attempted to play local audio, even though there are no audios in library',
                    display_message='There are no audios in library',
                    log_priority=2)

        elif commandslist[0] == '/open':
            if current_media_type is None:
                if len(commandslist) == 1: # To open current audio
                    if currentsong:
                        try:
                            open_in_youtube(currentsong)
                        except OSError:
                            SAY(visible=visible,
                                display_message="Video Load Error: Could not load video... (Maybe check your VPN?)", say=False)
                    else:
                        SAY(visible=visible,
                            display_message = 'No audio playing currently, try using "/open" with a audio number or path instead',
                            log_message = 'User issued "/open" as an isolated command even when no audio is currently playing',
                            log_priority = 2)

                elif len(commandslist) == 2: # To open custom audio
                    if commandslist[1].isnumeric(): # To open custom audio by index
                        song_index = int(commandslist[1])-1
                        songfile = _sound_files[song_index]
                        open_in_youtube(songfile)
                    else:
                        if os.path.isfile(commandslist[1]): # To open custom audio by absolute filepaths
                            songfile = commandslist[1]
                            open_in_youtube(songfile)
                        else:
                            SAY(visible=visible,
                                display_message = 'File path provided for "/open" is inexistent or invalid',
                                log_message = 'File path provided for "/open" is inexistent or invalid',
                                log_priority = 2)

            else:
                SAY(visible=visible,
                    display_message = '"/open" can only be used for local streaming, try "open" intead',
                    log_message = '"/open" cannot be used for online streaming, only local',
                    log_priority = 2)

        elif commandslist == ['last']:
            _refresh_scanned_library()
            if not _sound_files_names_enumerated:
                IPrint('The library is empty.', visible=visible)
                return True
            last_index, last_name = _sound_files_names_enumerated[-1]
            IPrint(
                f">| {last_index} | {_blocked_label(last_name, _library_media(last_index))}",
                visible=visible,
            )

        elif commandslist[0] in ['/rss', '/rss-link']:
            if len(commandslist) == 2:
                rss_link = commandslist[1]
                if url_is_valid(rss_link):
                    IPrint(f"Attempting to play {colored.fg('green_1')}rss link{colored.attr('reset')}", visible=visible)
                    latest_podbeans = get_latest_podbean_data(rss_link=rss_link)
                    display_and_choose_podbean(latest_podbeans=latest_podbeans,
                                               commandslist=commandslist,
                                               result_count=FALLBACK_RESULT_COUNT,
                                               is_rss=True)
                else:
                    SAY(visible=visible,
                        display_message = 'Invalid rss url provided',
                        log_message = 'Url for RSS media invalid',
                        log_priority = 2)
            else:
                SAY(visible=visible,
                    display_message = 'Invalid rss command provided. Must have exactly 1 argument, i.e. rss link',
                    log_message = 'Invalid rss command provided',
                    log_priority = 2)

        # Misspelled podbean commands
        elif commandslist[0] in ['pod', 'podbean', '.pods', '.podbeans']:
            warn_msg = None
            if commandslist[0].startswith('.'):
                warn_msg=f'/? Invalid command {commandslist[0]}, perhaps you meant "{commandslist[0][:-1]}"'
            else:
                if len(commandslist) in [2, 3]:
                    if commandslist[1] == 'vendors':
                        result_count=FALLBACK_RESULT_COUNT
                        if len(commandslist) == 3:
                            if commandslist[2] == 'all': result_count=None
                            if commandslist[2].isnumeric(): result_count=int(commandslist[2])
                        if result_count and len(pod_vendors) > result_count:
                            IPrint("{0}Showing the first {1} vendors (you may change this 'fallback' result count in settings){2}".format(colored.fg('orange_1'), result_count, colored.attr('reset')), visible=visible)
                        for pod_vendor in list(pod_vendors.keys())[:result_count]: print(f"  {colored.fg('aquamarine_3')}--> {colored.attr('reset')}{pod_vendor}")
                    else:
                        warn_msg=f'/? Invalid command {commandslist[0]}, perhaps you meant "{commandslist[0]}s"'
                else:
                    warn_msg=f'/? Invalid command {commandslist[0]}, perhaps you meant "{commandslist[0]}s"'

            if warn_msg:
                SAY(visible=visible,
                    display_message=warn_msg,
                    log_message="podbean command assumed to be misspelled",
                    log_priority=3)

        # Podbean music: default vendor => 1001tracklists
        # '1001tracklists'

        elif commandslist[0] in ['pods', 'podbeans', '.pod', '.podbean']:
            result_count = FALLBACK_RESULT_COUNT
            podbean_vendor = '1001tracklists'

            if len(commandslist) in [2, 3]: # Either pod[bean]s <count> or
                                            # pod[bean]s <count> <vendor>
                podbean_command_numbers_at = [i for i,j in enumerate(commandslist) if j.isnumeric()]

                if len(podbean_command_numbers_at) == 0:
                    podbean_vendor = commandslist[1]
                elif len(podbean_command_numbers_at) == 1:
                    result_count = int(commandslist[podbean_command_numbers_at[0]])
                    if len(commandslist) == 3:
                        podbean_vendor = commandslist[3-podbean_command_numbers_at[0]]
                else:
                    SAY(visible=visible,
                        display_message = 'Too many numbers provided, try using only 1',
                        log_message = 'Too many numbers provided for pod family of command',
                        log_priority = 2)

            IPrint(f"{['Show', 'Play'][commandslist[0][0] == '.']}ing from {colored.fg('green_1')}{podbean_vendor}{colored.attr('reset')}", visible=visible)
            latest_podbeans = get_latest_podbean_data(vendor=podbean_vendor)

            if latest_podbeans is not None:
                display_and_choose_podbean(latest_podbeans=latest_podbeans,
                                           commandslist=commandslist,
                                           result_count=result_count,
                                           is_rss=False)
            elif podbean_vendor in ['vendor', 'vendors']: # No podcasts found for provided vendor
                SAY(visible=visible,
                    display_message = 'Podbean vendor unknown. List vendors with "pod[bean] vendors"',
                    log_message = 'Unknown pod vendor mentioned',
                    log_priority = 2)

        elif commandslist[0] in {'recent', 'recents'} and commandslist[1:2] == ['play']:
            if len(commandslist) != 3 or not re.fullmatch(r'[1-9][0-9]{0,7}', commandslist[2]):
                raise ValueError('Use recent play N, where 1 is the latest start.')
            from mariana.listening_history import JOIN, ORDER
            row = DATABASE.fetchone('SELECT e.id' + JOIN + ORDER + 'LIMIT 1 OFFSET ?', (int(commandslist[2])-1,))
            if row is None:
                raise ValueError('No recording at that recent position.')
            _play_history(str(row['id']))

        elif commandslist[0] in {'recent', 'recents'} and (
                len(commandslist) == 1 or (len(commandslist) == 2 and re.fullmatch(r'[0-9]{1,7}', commandslist[1]))):
            count = int(commandslist[1]) if len(commandslist) > 1 else 15
            for offset in range(0, count, 40):
                data = _listening_page('history', offset)
                for number, row in enumerate(data['rows'][:count-offset], offset + 1):
                    IPrint(f"{number}. {row['title']}  ·  {row['detail']}  ·  history play {row['key']}", visible=visible)
                if not data['more']:
                    if not offset and not data['rows']:
                        IPrint('No saved plays yet. Older entries are under history archive.', visible=visible)
                    break

        elif commandslist in [['recent', 'count'], ['recents', 'count']]:
            from mariana.listening_history import JOIN
            IPrint(f"Recents count: {DATABASE.fetchone('SELECT COUNT(*) AS n' + JOIN)['n']}", visible=visible)

        elif commandslist[0] in ['recent', 'recents']:
            # TODO: Get values for `order_results` and `order_type` from SETTINGS
            indices = [] # Indices of audios to be displayed
            rescount = FALLBACK_RESULT_COUNT
            order_results = False
            order_type = 1 # Default value (1): Display in ascending order

            if 'o' in commandslist[1:]:
                order_results = True
            if 'desc' in commandslist[1:]:
                order_type = 0

            range_command_is_valid = True
            if '-' in command:

                _command = command.replace('o', '').replace('desc', '')
                _command = _command.strip().lstrip(commandslist[0]).split('-')

                if len(_command) == 2:
                    try:
                        recents_x_to_y = list(map(lambda i:int(i.strip()), _command))
                        recents_x_to_y[0] -= 1
                        if recents_x_to_y[0] < recents_x_to_y[1]:
                            indices = list(range(*recents_x_to_y))
                        else:
                            SAY(visible=visible,
                                display_message = 'Range order is reversed. It should be lower to upper',
                                log_message = 'Invalid order of bounds for listing range of recents',
                                log_priority = 2)
                            range_command_is_valid = False
                    except Exception:
                        SAY(visible=visible,
                            display_message = 'Invalid bounds for listing recents range',
                            log_message = 'Invalid bounds for listing range of recents',
                            log_priority = 2)
                        range_command_is_valid = False
                else:
                    SAY(visible=visible,
                        display_message = 'Invalid command for listing recents range',
                        log_message = 'Invalid command for listing a range of recents',
                        log_priority = 2)
                    range_command_is_valid = False
            else:
                _commandslist = commandslist.copy()

                if 'o' in commandslist: _commandslist.remove('o')
                if 'desc' in commandslist: _commandslist.remove('desc')
                if len([i for i in commandslist if i.isnumeric()]) == 1:
                    if commandslist[1].isnumeric():
                        rescount = int(commandslist[1])
                else:
                    for i in commandslist[1:]:
                        if i.isnumeric():
                            if int(i)-1 not in indices:
                                indices.append(int(i)-1)


            if indices:
                results = get_prettified_recents(indices)
                results_enum = list(zip(indices, results))

                if order_results:
                    results_enum = sorted(results_enum, key = lambda x: x[0], reverse = not order_type)

            if len([i for i in commandslist if i.isnumeric()]) == 0 and '-' not in command and len(commandslist) != 1:
                # List files matching provided regex pattern
                # Need to implement a check to validate the provided regex pattern
                print(f'Regex search is still in progress... The developer {colored.fg("magenta_3a")}@{SYSTEM_SETTINGS["about"]["author"]}{colored.attr("reset")} will add this feature shortly...')
                # regex_pattern
                # regexp = re.compile(regex_pattern)

            else:
                if len([i for i in commandslist if i.isnumeric()]) in [0, 1] and '-' not in command:
                    if rescount > len(RECENTS_QUEUE):
                        rescount = len(RECENTS_QUEUE)
                    results = get_prettified_recents(list(range(rescount)))
                    results_enum = list(enumerate(results))
                    if order_results:
                        results_enum = sorted(results_enum, key = lambda x: x[0], reverse = not order_type)

                if indices or len([i for i in commandslist if i.isnumeric()]) in [0, 1]:
                    if range_command_is_valid:
                        IPrint(tbl([(-(i+1), j) for i, j in results_enum], tablefmt='plain'), visible=visible)

        elif commandslist == ['last', 'played']:
            if RECENTS_QUEUE:
                if currentsong and len(RECENTS_QUEUE) >= 2:
                    IPrint(get_prettified_recents([1])[0], visible=visible)
                else:
                    IPrint(get_prettified_recents([0])[0], visible=visible)
            else:
                SAY(visible=visible,
                    display_message='No recents recorded yet for the current session',
                    log_message='No recents to display',
                    log_priority=2)

        elif commandslist[0] in {'hist', 'history'}:
            if commandslist[1:] == ['count']:
                from mariana.listening_history import JOIN
                count = DATABASE.fetchone('SELECT COUNT(*) AS n' + JOIN)['n']
                IPrint(f'History count: {count}', visible=visible)
            elif commandslist[1:] == ['log']:
                reveal_path(RUNTIME_PATHS.logs / 'history.log')
            else:
                _history_command(commandslist[1:])

        elif commandslist[0] in {'include', 'exclude'}:
            if len(commandslist) == 2 and commandslist[1] in {'download', 'downloads', 'dl', 'dls'}:
                set_download_library_inclusion(commandslist[0] == 'include')
            else:
                SAY(visible=visible, display_message='Usage: include|exclude downloads', log_message='Invalid download library command', log_priority=2)

        elif commandslist[0] == 'reload':
            option = ''.join(commandslist[1:]).replace('-', '')
            include_options = {'includedl', 'includedls', 'includedownload', 'includedownloads'}
            exclude_options = {'excludedl', 'excludedls', 'excludedownload', 'excludedownloads'}
            if option in include_options | exclude_options:
                set_download_library_inclusion(option in include_options)
            elif option:
                SAY(visible=visible, display_message='Invalid reload option', log_message='Invalid reload option', log_priority=2)
                return None
            else:
                IPrint("Reloading sounds", visible=visible)
                reload_sounds(quick_load = False)

            IPrint(f"Loaded {len(_sound_files)}", visible=visible)
            IPrint('Done', visible=visible)

        elif commandslist[0] == 'refresh' and (len(commandslist) == 1 or commandslist[1] == 'all'):
            if len(commandslist) > 1:
                try:
                    yes, values = _confirmation_bypass(commandslist[2:])
                except ValueError as error:
                    SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)
                    return None
                if values:
                    SAY(
                        visible=visible,
                        display_message='Usage: refresh all [y|yes|--yes]',
                        log_message='Invalid refresh-all confirmation bypass',
                        log_priority=2,
                    )
                    return None
                confirm_refresh = 'yes' if yes else input(
                    "Confirm refresh all? (This will refresh data of your library files) (y/n): "
                ).lower().strip()
                while confirm_refresh not in ['y', 'n', 'yes', 'no']:
                    confirm_refresh = input("[INVALID RESPONSE] Do you wish to confirm refresh? (y/n): ").lower().strip()

                if confirm_refresh in ['yes', 'y']:
                    IPrint("Reloading settings (1/4)", visible=visible)
                    refresh_settings()

                    IPrint("Refreshing lyrics  (2/4)", visible=visible)
                    purge_old_lyrics_if_exist()
                    lyrics_saved_for_song = False
                    lyrics_ops(show_window=False)

                    IPrint("Reloading sounds   (3/4)", visible=visible)
                    reload_sounds(quick_load = False, full = True)
                    IPrint(f"  > Loaded {len(_sound_files)} sounds", visible=visible)

                    IPrint("Library profiling jobs queued (4/4)", visible=visible)

                    IPrint("Done", visible=visible)

            else:
                IPrint("Reloading settings (1/3)", visible=visible)
                refresh_settings()

                IPrint("Refreshing lyrics  (2/3)", visible=visible)
                purge_old_lyrics_if_exist()
                lyrics_saved_for_song = False
                lyrics_ops(show_window=False)

                IPrint("Reloading sounds   (3/3)", visible=visible)
                reload_sounds(quick_load = False)
                IPrint(f"  > Loaded {len(_sound_files)} sounds", visible=visible)

                IPrint("Done", visible=visible)

        elif commandslist in [['refresh', 'lyrics'], ['refresh', 'lyr']]:
            IPrint("Refreshing lyrics...", visible=visible)
            purge_old_lyrics_if_exist()
            lyrics_saved_for_song = False
            lyrics_ops(show_window=False)

            IPrint("Done", visible=visible)

        elif commandslist == ['vis']:
            visible = not visible
            IPrint('visibility on', visible=visible)


        elif commandslist == ['now']:
            _print_playback_status(now=True)

        elif commandslist == ['now*']:
            _print_playback_status(detailed=True, now=True)

        elif commandslist[0].lower() == 'play':
            local_play_commands(commandslist=commandslist)

        elif len(commandslist) == 2 and commandslist[1] == 'device' and commandslist[0] in {'output', 'input', 'out', 'in'}:
            device_kind = {'out': 'output', 'in': 'input'}.get(commandslist[0], commandslist[0])
            if device_kind == 'output':
                try:
                    selected = vas.controller.default_output_device()
                    active = vas.controller.active_output_device
                    detail = f' via {selected.route}'
                    if active and active.key != selected.key:
                        detail += f'; switching from {active.name}'
                    IPrint(
                        f"{colored.fg('navajo_white_1')}output device: "
                        f"{colored.attr('reset')}{selected.name}{detail}; auto-follow: on",
                        visible=visible,
                    )
                except OutputDeviceError as error:
                    IPrint(f'Output device unavailable: {error}', visible=visible)
            elif device_name := sounddevice.query_devices(kind = device_kind).get('name'):
                IPrint(f"{colored.fg('navajo_white_1')}{device_kind} device: {colored.attr('reset')}{device_name}", visible=visible)

        elif commandslist[:2] in [['fade', 'in'], ['fade', 'out']]:
            try:
                """
                fade in  --> fade_type = 0
                fade out --> fade_type = 1
                """

                fade_type=(['in', 'out'].index(commandslist[1]))
                if len(commandslist) == 2:
                    fade_in_out(fade_type=fade_type)

                elif len(commandslist) == 3:
                    try:
                        fade_duration = parse_fade_duration(commandslist[2])
                        fade_in_out(fade_type=fade_type, fade_duration=fade_duration)
                    except ValueError as error:
                        SAY(visible=visible,
                            display_message=_command_rejection(raw_command, str(error)),
                            log_message=str(error),
                            log_priority=2)

                else:
                    SAY(visible=visible,
                        display_message='Invalid use of fade command. Need to specify a single integer for fade duration',
                        log_message='Invalid use of fade in/out',
                        log_priority=2)

            except Exception:
                SAY(visible=visible,
                    display_message='Failed to fade in/out',
                    log_message='Failed to fade in/out',
                    log_priority=2)

        elif commandslist[0] == 'fade':
            try:
                initvol, finalvol, fade_duration = parse_fade_arguments(commandslist, cached_volume)
                fade_in_out(
                    initvol=initvol,
                    finalvol=finalvol,
                    fade_type=isplaying,
                    fade_duration=fade_duration,
                )
            except ValueError as error:
                SAY(
                    visible=visible,
                    display_message=f'Invalid fade command: {error}',
                    log_message=f'Invalid fade command: {error}',
                    log_priority=2,
                )

        elif commandslist[0].lower() in ['m?', 'ism?', 'ismute?']:
            # TODO - Make more reliable...?
            IPrint(int(ismuted), visible=visible)

        elif commandslist[0].lower() in ['isp?', 'ispl', 'isp']:
            SAY(visible=visible,
                display_message='/? Invalid command, perhaps you meant "ispl?" for "is playing?"',
                log_message="\"ispl[aying]?\" command assumed to be misspelled",
                log_priority=3)

        elif commandslist[0].lower() in ['ispl?', 'isplaying?']:
            # TODO - Make more reliable...?
            IPrint(int(isplaying), visible=visible)

        elif commandslist[0].lower() in ['isl?', 'isloaded?']:
            # TODO - Make more reliable...?
            if current_media_type is not None:
                IPrint(vas.current_media, visible=visible)
            IPrint(int(bool(currentsong)), visible=visible)

        elif commandslist[0].lower() == 'seek':
            if currentsong_length not in (None, 0, -1):
                try:
                    target = parse_seek_target(
                        commandslist[1:],
                        position=get_current_progress(),
                        duration=float(currentsong_length),
                    )
                    if song_seek(timeval=target.seconds):
                        IPrint(f"Seeking to: {target.display}", visible=visible)
                    else:
                        raise SeekSyntaxError(f"Could not seek to {target.display}.")
                except SeekSyntaxError as error:
                    SAY(
                        visible=visible,
                        display_message=f"Error: {error}",
                        log_message=f"Seek command rejected: {error}",
                        log_priority=2,
                    )
            else:
                if currentsong_length == -1:
                    SAY(visible=visible,
                        display_message="Error: Can't seek audio, as audio length could not be loaded",
                        log_message="Song length could not be loaded, cannot seek",
                        log_priority=2)
                else:
                    SAY(visible=visible,
                        display_message="Error: No audio to seek",
                        log_message="Seeked audio w/o playing any",
                        log_priority=2)

        elif commandslist in [['prog'], ['progress'], ['prog*'], ['progress*']]:
            _print_playback_status(detailed=commandslist[0].endswith('*'))

        elif commandslist[0].lower().split('-', 1)[0] in DOWNLOAD_TYPOS:
            IPrint('Unknown command. Did you mean "download"?', visible=visible)

        elif commandslist[0].lower() in ['download',  'download-yt',  'download-au',  'download-a',
                                         '/download', '/download-yt', '/download-au', '/download-a']:
            SAY(visible=visible,
                display_message=f'/? Invalid command, perhaps you meant one of:\n'
                f'  {colored.fg("magenta_3a")}download-yv:{colored.fg("light_sky_blue_1")} Download YouTube video\n'
                f'  {colored.fg("magenta_3a")}download-ya:{colored.fg("light_sky_blue_1")} Download YouTube audio\n'
                f'  {colored.fg("magenta_3a")}download-ml:{colored.fg("light_sky_blue_1")} Download custom media link'
                f'{colored.attr("reset")}\n',
                log_message="\"download-('ys'|'yv'|'ml')\" command assumed to be misspelled", log_priority=3)

        elif commandslist[0].lower() == 'download-ya':
            # TODO - Add way for user to customize download settings...
            continue_dl = False
            confirm_dl = False
            url = None

            if len(commandslist) == 1: # Download current/custom YouTube media
                if current_media_type is None:
                    SAY(visible=visible,
                        log_message='Cannot download locally available audios',
                        display_message='Whoops! Looks like you\'re trying to download a audio already present in your local storage',
                        log_priority = 3)

                else:
                    if currentsong is not None:
                        url = currentsong[1]
                        continue_dl = True
                    else:
                        url = None
                        IPrint("No audio currently playing", visible=visible)

            elif len(commandslist) == 2:
                url = commandslist[1]
                if id_if_url_is_of_yt_format(url) is not None:
                    IPrint('Attempting to download YouTube audio from:\n  '
                          f'{colored.fg("sandy_brown")}@ {colored.fg("orchid_2")}{url}{colored.attr("reset")}',
                          visible=visible)
                    continue_dl = True
                else:
                    SAY(visible=visible,
                        log_message=f'Invalid YouTube URL for audio download: {url}',
                        display_message=f'Invalid YouTube URL for audio download: {url}',
                        log_priority = 3)

            if len(commandslist) in [1, 2] and url:
                download_parmeters = {
                    "SETTINGS": SETTINGS,
                    "SYSTEM_SETTINGS": SYSTEM_SETTINGS,
                    "media_urls": url,
                    "typ": 0,
                    "quality": None,
                    "make_separate_mariana_dl_dir": None,
                    "dry_run": False,
                }

                if continue_dl:
                    confirm_dl = input("Do you want to confirm AUDIO download? (y/n): ").lower().strip()
                    while confirm_dl not in ['y', 'n', 'yes', 'no']:
                        confirm_dl = input("[INVALID RESPONSE] Do you want to confirm AUDIO download? (y/n): ").lower().strip()

                    if confirm_dl in ['yes', 'y']:
                        confirm_dl = True
                    else:
                        confirm_dl = False

                if confirm_dl:
                    SAY(visible=visible,
                        log_message='Download confirmed and initiated',
                        display_message='YouTube audio download started in this Mariana session.',
                        log_priority = 3)
                    start_youtube_download(download_parmeters)

        elif commandslist[0].lower() in {'dl', 'download-ml'}:
            try:
                if commandslist[0].lower() == 'dl':
                    download_shortcut_command(commandslist[1:])
                else:
                    download_media_link_command(commandslist[1:])
            except (DownloadError, ValueError) as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist == ['t']:
            IPrint(convert(get_current_progress()), visible=visible)

        # TODO - Add interactive help commands (similar to the following for rand command)
        # with syntax ?<command-name> ...
        # elif commandslist == ['? rand']:  # Random comand help
        #     IPrint("", visible=visible)

        elif commandslist == ['.rand']:  # Play random audio
            rand_song_index = rand_song_index_generate()
            if rand_song_index is not None:
                local_play_commands(commandslist=[None, str(rand_song_index + 1)])
        elif commandslist == ['=rand']:  # Print random audio number
            rand_song_index = rand_song_index_generate()
            if rand_song_index is not None:
                IPrint(rand_song_index + 1, visible=visible)
        elif commandslist == ['rand']:  # Print random audio name
            rand_song_index = rand_song_index_generate()
            if rand_song_index is not None:
                IPrint(_sound_files_names_only[rand_song_index], visible=visible)
        elif commandslist == ['rand*']:  # Print random audio path
            rand_song_index = rand_song_index_generate()
            if rand_song_index is not None:
                IPrint(_sound_files[rand_song_index], visible=visible)
        elif commandslist == ['/rand']:  # Print random audio number+name
            rand_song_index = rand_song_index_generate()
            if rand_song_index is not None:
                IPrint(f"{rand_song_index+1}: {_sound_files_names_only[rand_song_index]}", visible=visible)

        elif commandslist in (['reset'], ['.reset']):
            snapshot = vas.controller.snapshot()
            try:
                if not reset_playback(start_playing=commandslist == ['.reset']):
                    raise RuntimeError('No seekable audio is loaded')
            except Exception as error:
                media = snapshot.media
                if media is None:
                    message = 'Nothing to rewind. Select a track first.'
                else:
                    title = project_playback_status(snapshot).title
                    if media.capabilities.live or not media.capabilities.seekable or not media.capabilities.finite:
                        message = f'“{title}” cannot be rewound because this source does not support seeking.'
                    else:
                        message = f'Could not rewind “{title}”. Select the track again or check that the source is available.'
                SAY(visible=visible, display_message=message,
                    log_message=f'Playback rewind failed ({type(error).__name__})', log_priority=2)

        elif is_search_command(commandslist[0]):
            try:
                advanced_search_command(commandslist)
            except ValueError as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif command[0] == '.':
            try:
                # Play by index
                if len(commandslist) == 1:
                    # Get info of currently loaded audio and display pleasantly...
                    # The info params displayed depend on those specified in the settings...
                    # getstats() # TODO - Make such a function...???
                    if commandslist[0][1:].isnumeric():
                        local_play_commands(commandslist=[None, ''.join(commandslist[0][1:])])

                # Play/find by path
                elif command.startswith('. '):
                    path = ' '.join(commandslist[1:])
                    if os.path.isfile(path):
                        if os.path.splitext(path)[1] in supported_file_types:
                            IPrint(1, visible=visible)
                        else:
                            IPrint(0, visible=visible)
                    else:
                        IPrint(0, visible=visible)

                elif command.startswith('.'):
                    if os.path.isfile(command.strip()[1:]):
                        local_play_commands(commandslist=[None, command[1:]], _command=command)
                    else:
                        IPrint(_command_rejection(raw_command, 'Unknown command or file. Type help for commands.'), visible=visible)

            except Exception:
                raise

        elif commandslist in [['clear'], ['cls']]:
            from mariana.terminal_io import current_session
            terminal = current_session()
            if terminal is not None:
                terminal.clear_output()
            else:
                clear_terminal()
                if visible:
                    showbanner(compact=True)

        elif commandslist == ['pause']:
            from mariana.playback import UnsupportedAction
            controller = vas.controller
            try:
                controller.pause(origin='cli')
            except UnsupportedAction:
                if controller.snapshot().state != PlaybackState.PAUSED:
                    IPrint('Nothing is currently playing.', visible=visible)
                    return None
            isplaying = False
            IPrint('|| Paused', visible=visible)

        elif commandslist == ['p']:
            playpausetoggle()

        elif commandslist == ['ph']:
            playpausetoggle(softtoggle=False)

        # TODO: Refactor to replace two `err` funcs with one
        elif commandslist[0].isnumeric():  # Check if only a number is entered
            # global _sound_files
            if len(commandslist) == 1:
                if int(commandslist[0]) > 0:
                    try:
                        song_index_entered = int(commandslist[0])
                        IPrint(colored.fg('aquamarine_3')+\
                               f'@{song_index_entered}'+\
                               colored.fg('orange_1')+\
                               ' | '+\
                               colored.fg('medium_orchid_1a')+\
                               _blocked_label(
                                   _sound_files_names_only[(song_index_entered)-1],
                                   _library_media(song_index_entered),
                               )+\
                               colored.attr('reset'), visible=visible)
                    except IndexError:
                        SAY(visible=visible,
                            display_message = f'Please input audio number between 1 and {len(_sound_files)}',
                            log_message = 'Invalid song index provided for listing name',
                            log_priority = 2)
                else:
                    SAY(visible=visible,
                        display_message = f'Please input audio number between 1 and {len(_sound_files)}',
                        log_message = 'Invalid song index provided for listing name',
                        log_priority = 2)

        elif commandslist in [['count'], ['howmany'], ['total']]:
            _refresh_scanned_library()
            IPrint(len(_sound_files_names_only), visible=visible)

        elif commandslist[0] == 'weblinks':
            IPrint(
                'The legacy Google Drive weblinks collection is retired; use radio search/list or the persistent queue.',
                visible=visible,
            )

        elif commandslist[0] == 'open':
            if commandslist == ['open']:
                if isinstance(currentsong, str) and currentsong and current_media_type is None:
                    if os.path.isfile(currentsong):
                        if os.path.splitext(currentsong)[1] in supported_file_types:
                            if sys.platform == 'win32':
                                reveal_path(currentsong)
                                IPrint(f"Opening currently playing audio: {currentsong}", visible=visible)
                            else:
                                currentsong = currentsong.replace('\\', '/')
                        else:
                            IPrint(0, visible=visible)
                    else:
                        IPrint(0, visible=visible)
                else:
                    if current_media_type is not None: # Online media
                        if current_media_type == 0:
                            webbrowser.open(f"{currentsong[1]}&t={int(get_current_progress())}s")
                        elif current_media_type == 1:
                            webbrowser.open(currentsong)
                        elif current_media_type == 2:
                            webbrowser.open(vas.radio_stream_url(currentsong))
                        elif current_media_type == 3:
                            webbrowser.open(currentsong[1])
                        else:
                            SAY(visible=visible,
                                display_message = '',
                                log_message = 'Received invalid type for current media',
                                log_priority = 2,
                                format_style = 1)
                    else:
                        SAY(visible=visible,
                            display_message = "No audio playing, no file selected to open",
                            log_message = "No audio playing, no file selected to open",
                            log_priority = 2)

            elif len(commandslist) > 1 and commandslist[1] in ['lib', 'library']:
                IPrint('Opening library file in editor', visible=visible)
                _restore_cli_editor()
                _open_text_document(RUNTIME_PATHS.library_file, 'Library')

            elif len(commandslist) > 1 and commandslist[1] in ['lyr', 'lyrics']:
                IPrint('Opening lyrics file in editor', visible=visible)
                lyrics_ops(show_window = False)
                _restore_cli_editor()
                if LYRICS_TEXT_PATH.is_file():
                    _open_text_document(LYRICS_TEXT_PATH, 'Lyrics')
                else:
                    SAY(visible=visible,
                        log_message = 'No lyrics available to view',
                        display_message = 'No lyrics available to view',
                        log_priority = 2)

            elif commandslist[1:] in (['hist'], ['history']):
                history_path = RUNTIME_PATHS.logs / 'history.log'
                _open_text_document(history_path, 'Command history', read_only=True)

            else:
                if len(commandslist) == 2 and commandslist[1].isnumeric():
                    user_entered_song_index = int(commandslist[1])-1
                    if user_entered_song_index in range(len(_sound_files_names_only)):
                        path = _sound_files[user_entered_song_index]
                        if sys.platform == 'win32': path=path.replace('/', '\\')
                        else: path=path.replace('\\', '/')
                        IPrint(f"Opening audio at index {user_entered_song_index+1}: {_sound_files_names_only[user_entered_song_index]}", visible=visible)
                        reveal_path(_sound_files[user_entered_song_index])
                else:
                    path = ' '.join(commandslist[1:])
                    if os.path.isfile(path):
                        if os.path.splitext(path)[1] in supported_file_types:
                            if sys.platform == 'win32': path=path.replace('/', '\\')
                            else: path=path.replace('\\', '/')
                            IPrint(f"Opening audio via path at: {path}", visible=visible)
                            reveal_path(path)
                        else:
                            SAY(visible=visible,
                                display_message = 'File type is unsupported, file existence cannot be guaranteed. (Will always be shown as 0)',
                                log_message = 'Existence of file of unsupported type cannot be guaranteed, will show as 0',
                                log_priority = 2)
                            IPrint(0, visible=visible)
                    else:
                        IPrint(0, visible=visible)

        elif commandslist in [['sm'], ['sync'], ['sync', 'media']]:
            IPrint("Syncing current media...", visible=visible)
            if current_media_type == 0: # If YT vid is playing...
                IPrint('YouTube audio cannot be synced, only seeked', visible=visible)
            elif current_media_type == 1: # If audio is playing...
                IPrint('media url cannot be synced, only seeked', visible=visible)
            elif current_media_type == 2: # If radio is playing...
                vas.media_player(action='resync') # Resync radio to live stream
            elif current_media_type == 3: # If reddit-session is streaming...
                # TODO - Find a way to get the current stream timestamp of current RPAN session
                print(f'Reddit session sync: The developer {colored.fg("magenta_3a")}@{SYSTEM_SETTINGS["about"]["author"]}{colored.attr("reset")} will add this feature shortly...')

        elif commandslist[0] == 'path':
            if len(commandslist) == 1:
                media = vas.controller.snapshot().media
                if media is not None and media.source == MediaSource.LOCAL:
                    if Path(media.original_uri).is_file():
                        IPrint(f":: {colored.fg('plum_1')}{media.original_uri}{colored.attr('reset')}", visible=visible)
                    else:
                        IPrint("The loaded local file is no longer available.", visible=visible)
                else:
                    IPrint(f"{colored.fg('red')}({colored.fg('aquamarine_1b')}Not Playing{colored.fg('red')}){colored.attr('reset')}", visible=visible)

            elif len(commandslist) == 2:
                if not commandslist[1].isnumeric():
                    SAY(visible=visible,
                        display_message='Audio number must be a positive integer',
                        log_message='Invalid non-numeric audio number provided for path lookup',
                        log_priority=2)
                elif int(commandslist[1]) > 0:
                    try:
                        IPrint(_sound_files[int(commandslist[1])-1], visible=visible)
                    except IndexError:
                        SAY(visible=visible,
                            display_message = f'Please input audio number between 1 and {len(_sound_files)}',
                            log_message = 'Invalid song index provided for listing name',
                            log_priority = 2)
                else:
                    SAY(visible=visible,
                        display_message = f'Please input audio number between 1 and {len(_sound_files)}',
                        log_message = 'Invalid song index provided for listing name',
                        log_priority = 2)

        elif commandslist[0] in {'bl', 'blacklisted'}:
            try:
                preference_command(
                    commandslist[1:],
                    PreferenceState.BLOCKED,
                )
            except ValueError as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist[0] in {'favs', 'blacklist'}:
            try:
                arguments = commandslist[1:]
                if commandslist[0] == 'favs' and arguments == ['list']:
                    arguments = []
                list_preferences(
                    PreferenceState.FAVORITE if commandslist[0] == 'favs' else PreferenceState.BLOCKED,
                    arguments,
                    default_limit=None if commandslist[0] == 'favs' else MAX_RESULT_COUNT,
                )
            except ValueError as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist[0] == 'beta':
            if len(commandslist) <= 2 and (len(commandslist) == 1 or commandslist[1] in {'on', 'off'}):
                IPrint('Former beta features are stable and always available; no toggle is required.', visible=visible)
            else:
                SAY(visible=visible, display_message='Usage: beta [on|off]', log_message='Invalid beta command', log_priority=2)

        elif commandslist == ['check_dev']:
            IPrint(f'Development mode: {"on" if ISDEV else "off"}', visible=visible)

        elif commandslist[0] in {'rm', 'del'}:
            try:
                recycle_library_media(commandslist[1:])
            except MediaRemovalError as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist in [['s'], ['stop']]:
            stopsong()

        elif commandslist[0].lower() in ['sleep', 'timer']:
            try:
                sleep_command(commandslist[1:])
            except ValueError as error:
                SAY(
                    visible=visible,
                    display_message=f'Invalid sleep timer: {error}',
                    log_message=f'Invalid sleep timer command: {error}',
                    log_priority=2,
                )

        elif commandslist[0].lower() == 'replaygain':
            try:
                replaygain_command(commandslist[1:])
            except (LibraryError, ValueError) as error:
                SAY(
                    visible=visible,
                    display_message=f'ReplayGain command failed: {error}',
                    log_message=f'ReplayGain command failed: {error}',
                    log_priority=2,
                )

        elif commandslist[0].lower() == 'wall':
            from mariana.music_wall import wall_command
            try:
                current = vas.controller.snapshot().media if commandslist[1:] == ['listen', 'current'] else None
                IPrint(wall_command(DATABASE, commandslist[1:], current), visible=visible)
            except (ValueError, OSError) as error:
                IPrint(f'Music wall: {error}', visible=visible)

        elif commandslist[0].lower() == 'broadcast':
            try:
                broadcast_command(commandslist[1:])
            except (BroadcastError, CredentialError, ValueError) as error:
                SAY(
                    visible=visible,
                    display_message=f'Broadcast command failed: {error}',
                    log_message=f'Broadcast command failed: {error}',
                    log_priority=2,
                )

        elif commandslist == ['update', 'prepare']:
            try:
                prepare_update()
            except Exception as error:
                SAY(
                    visible=visible,
                    display_message=f'Update backup failed: {error}',
                    log_message=f'Update backup failed: {error}',
                    log_priority=2,
                )

        elif commandslist[0].lower() == 'tools':
            try:
                tools_command(commandslist[1:])
            except (ValueError, ToolchainError) as error:
                SAY(
                    visible=visible,
                    display_message=f'Media tools error: {error}',
                    log_message=f'Media tools error: {error}',
                    log_priority=2,
                )

        elif commandslist[0].lower() == 'extractor':
            try:
                message = extractor_command(commandslist[1:])
            except ImportError:
                message = 'Install yt-dlp in the native Mariana environment to inspect its registered extractors.'
            except ValueError as error:
                message = str(error)
            IPrint(message, visible=visible)

        elif commandslist[0].lower() == 'youtube':
            try:
                if len(commandslist) < 2 or commandslist[1].lower() != 'auth':
                    raise ValueError(
                        _YOUTUBE_AUTH_USAGE
                    )
                youtube_auth_command(commandslist[2:])
            except (OSError, ValueError, YouTubeError, MediaFailure) as error:
                report_youtube_error(error, 'authentication')

        elif commandslist[0].lower() == 'setup':
            try:
                setup_command(commandslist[1:])
            except (ValueError, SetupStateError) as error:
                SAY(
                    visible=visible,
                    display_message=f'Setup command failed: {error}',
                    log_message=f'Setup command failed: {error}',
                    log_priority=2,
                )

        elif commandslist[0].lower() == 'strudel':
            try:
                strudel_command(commandslist[1:])
            except StrudelProjectError as error:
                SAY(
                    visible=visible,
                    display_message=_command_rejection(raw_command, str(error)),
                    log_message=f'Strudel project command failed: {error}',
                    log_priority=2,
                )

        elif commandslist == ['m']:
            ismuted = not ismuted

            if ismuted:
                vas.player.audio_set_mute(1)
            else:
                vas.player.audio_set_mute(0)
                vas.player.audio_set_volume(cached_volume*100)

        elif commandslist[0] in {'lyr', 'lyrics'}:
            if commandslist[1:2] == ['detect']:
                try:
                    speech_command(['transcribe', *commandslist[2:]])
                except (ValueError, PlaybackBlockedError) as error:
                    IPrint(_command_rejection(raw_command, str(error)), visible=visible)
            elif commandslist[1:2] == ['credits']:
                from mariana import lyric_credits
                from mariana.output_targets import OutputTargetError
                try:
                    reply = lyric_credits.command(DATABASE, KARAOKE.recording, vas.controller.snapshot(), commandslist[2:])
                    IPrint(reply, visible=visible)
                except (OSError, ValueError, OutputTargetError) as error:
                    IPrint(_command_rejection(raw_command, str(error)), visible=visible)
            elif commandslist[1:2] == ['voices']:
                try:
                    if len(commandslist) not in (2, 3):
                        raise ValueError('Usage: lyrics voices [FILE.ttml]')
                    from mariana.karaoke_ttml import attributed_lyrics
                    verses = attributed_lyrics(Path(commandslist[2]).expanduser()) if len(commandslist) == 3 else None
                    rows = KARAOKE.lyrics(vas.controller.snapshot(), verses)
                    for singer, line in rows:
                        IPrint(f'{singer}  ·  {line}', visible=visible)
                except (OSError, ValueError) as error:
                    IPrint(_command_rejection(raw_command, str(error)), visible=visible)
            elif len(commandslist) == 1 or commandslist[1] in {'current', 'status', 'offset', 'hide', 'search', 'pick'}:
                try:
                    state = timed_lyrics_command(commandslist[1:] or ['current'])
                    if len(commandslist) == 1:
                        if DESKTOP_CONTROL.enabled:
                            IPrint('Lyrics requested in the player. Use lyrics status to inspect or lyrics hide to close.', visible=visible)
                        else:
                            from mariana.terminal_io import current_session
                            from mariana.lyrics_display import show_terminal_lyrics
                            show_terminal_lyrics(TIMED_LYRICS, current_session(), state,
                                                 lambda line: IPrint(line, visible=visible))
                except (ValueError, RuntimeError, OSError, PlaybackBlockedError) as error:
                    IPrint(_command_rejection(raw_command, str(error)), visible=visible)
            elif commandslist[1] == 'edit':
                try:
                    yes, values = _confirmation_bypass(commandslist[2:])
                    if values:
                        raise ValueError('Usage: lyrics edit [y|yes|--yes]')
                    edit_current_lyrics(assume_yes=True) if yes else edit_current_lyrics()
                except ValueError as error:
                    SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)
            else:
                SAY(
                    visible=visible,
                    display_message='Usage: lyrics [edit [y|yes|--yes]]',
                    log_message='Invalid lyrics command',
                    log_priority=2,
                )

        elif commandslist[0].lower() in ['v', 'vol', 'volume']:
            try:
                player_volume_command(commandslist[1:], native_terminal=native_terminal)
            except ValueError as error:
                IPrint(str(error), visible=visible)
            except Exception:
                IPrint('Could not change playback volume.', visible=visible)

        elif commandslist[0].lower() in ['mv', 'mvol', 'mvolume']:
            # '''
            try:
                if len(commandslist) == 2 and commandslist[1].isnumeric():
                    if '.' in commandslist[1]:
                        SAY(visible=visible, display_message='System volume must not have decimal point precision',
                            log_message='System volume set to decimal percentage', log_priority=2)
                    else:
                        volper = int(commandslist[1])
                        if volper in range(101):
                            setmastervolume(value=volper)
                        else:
                            SAY(visible=visible, display_message='System volume percentage is out of range, it must be between 0 and 100',
                                log_message='System volume percentage out of range', log_priority=2)

                elif len(commandslist) == 1:
                    if comtypes_load_error:
                        SAY(visible=visible,
                            log_message="comtypes functionality used even when not available",
                            display_message="This functionality is unavailable",
                            log_priority=3)
                    else:
                        try:
                            IPrint(f"}}}} {get_master_volume()} %", visible=visible)
                        except Exception:
                            SAY(visible=visible, display_message='ERROR: Couldn\'t get system master volume', log_message=f'Unknown error while getting master volume as percent: {currentsong}', log_priority=2)

            except Exception:
                SAY(visible=visible,
                    display_message = 'Some internal issue occured while setting the system volume',
                    log_message = 'Some internal issue occured while setting the system volume',
                    log_priority = 2)

            # '''

            # print('Sorry, system volume commands have been (temporarily) disabled...\n...due to some internal issue (Issue #244, #180 comtypes)')

        elif commandslist in [['l'], ['len'], ['length']]:
            if currentsong and currentsong_length != -1:
                if currentsong_length:
                    IPrint(convert(currentsong_length), visible=visible)
                else:
                    IPrint(convert(get_currentsong_length()), visible=visible)

        elif commandslist in [['lib'], ['library']]:
            IPrint("Opening location of library file", visible=visible)
            reveal_path(RUNTIME_PATHS.library_file)

        elif commandslist[0] == 'view':
            if len(commandslist) == 2:
                if commandslist[1] in ['lib', 'library']:
                    IPrint("Opening library file in browser for viewing", visible=visible)
                    if webbrowser._tryorder in [['windows-default', 'C:\\Program Files\\Internet Explorer\\IEXPLORE.EXE'], ['windows-default'], None]:
                        for brave_path in SYSTEM_SETTINGS['system_settings']['brave_paths']:
                            if os.path.exists(brave_path):
                                break

                        try:
                            webbrowser.register('brave', None, webbrowser.BackgroundBrowser(brave_path))
                            webbrowser.get('brave').open_new(RUNTIME_PATHS.library_file.as_uri())
                        except Exception:
                            webbrowser.open(RUNTIME_PATHS.library_file.as_uri())

                    else:
                        try:
                            webbrowser.get('brave').open_new(RUNTIME_PATHS.library_file.as_uri())
                        except Exception:
                            webbrowser.open(RUNTIME_PATHS.library_file.as_uri())

                elif commandslist[1] in ['lyr', 'lyrics']:
                    IPrint("Attempting to open lyrics file in browser for viewing", visible=visible)
                    lyrics_ops(show_window = False)
                    if webbrowser._tryorder in [['windows-default'], None]:
                        for brave_path in SYSTEM_SETTINGS['system_settings']['brave_paths']:
                            if os.path.exists(brave_path):
                                break

                        webbrowser.register('brave', None, webbrowser.BackgroundBrowser(brave_path))
                        if LYRICS_HTML_PATH.is_file():
                            webbrowser.get('brave').open_new(LYRICS_HTML_PATH.as_uri())
                        else:
                            SAY(visible=visible,
                                log_message = 'No lyrics available to view',
                                display_message = 'No lyrics available to view',
                                log_priority = 2)
                    else:
                        if LYRICS_HTML_PATH.is_file():
                            try:
                                webbrowser.get('brave').open_new(LYRICS_HTML_PATH.as_uri())
                            except Exception:
                                webbrowser.open(LYRICS_HTML_PATH.as_uri())
                        else:
                            SAY(visible=visible,
                                log_message = 'No lyrics available to view',
                                display_message = 'No lyrics available to view',
                                log_priority = 2)

        elif commandslist in [['music-downloads'], ['md']]:
            from beta import mediadl
            dl_dir_setup_code = mediadl.setup_dl_dir(SETTINGS, SYSTEM_SETTINGS)
            if dl_dir_setup_code not in range(4):
                dl_dir = dl_dir_setup_code
                if sys.platform == 'win32': dl_dir=dl_dir.replace('/', '\\')
                else: dl_dir=dl_dir.replace('\\', '/')
                IPrint(f"Opening downloads directory: {dl_dir}", visible=visible)
                open_path(dl_dir)
            else:
                # ERRORS have already been handled and logged by `mediadl.setup_dl_dir()`
                pass

        # E.g. /ys "The Weeknd Blinding Lights"
        #                       or
        #      /ys "The Weeknd Blinding Lights" 4
        elif commandslist[0] in ['/ys', '/youtube-search']:
            YOUTUBE_PLAY_TYPE = 1
            try:
                query_parts = commandslist[1:]
                origin = paired_picture.browser()
                if origin is not None and len(query_parts) == 3 and query_parts[0] == 'pick':
                    selected = origin.choose_video('/ys', *query_parts[1:])
                    choose_media_url([selected], **_presentation_options(presentation))
                    return None
                # Presentation flags have already been removed by the typed parser.
                # --new skips canonical-history reconciliation for deliberate duplicates.
                allow_fresh_results = '--new' in query_parts
                if allow_fresh_results:
                    query_parts = [part for part in query_parts if part != '--new']
                # Keep the established quoted-query/count distinction.
                quoted_query = re.search(r'["\']', command)
                if quoted_query and query_parts:
                    qr_val = query_parts[0]
                    rescount = ' '.join(query_parts[1:])
                else:
                    rescount = query_parts[-1] if len(query_parts) > 1 and query_parts[-1].isnumeric() else ''
                    qr_val = ' '.join(query_parts[:-1] if rescount else query_parts)

                if not allow_fresh_results and rescount in {'', '1'} and query_parts:
                    canonical = find_canonical_media(DATABASE, qr_val)
                    if canonical is not None and _play_canonical_match(canonical, qr_val, presentation):
                        return None

                ytv_choices = None

                if rescount == '':
                    ytv_choices = [YT_query.search_youtube(search=qr_val)]

                elif rescount.isnumeric():
                    if int(rescount) == 1:
                        ytv_choices = [YT_query.search_youtube(search=qr_val)]
                    elif int(rescount) in range(2, max_yt_search_results_threshold+1):
                        options = {} if origin is None else {'display_results': False}
                        ytv_choices = YT_query.search_youtube(
                            search=qr_val, rescount=int(rescount), **options)
                    else:
                        if int(rescount) <= 0:
                            SAY(visible=visible,
                                log_message = 'Subceeded lower threshold for YT search result count',
                                display_message = "YT result count should be > 0, please retry",
                                log_priority = 2)

                        if int(rescount) > max_yt_search_results_threshold:
                            SAY(visible=visible,
                                log_message = 'Exceeded upper threshold for YT search result count',
                                display_message = f'YT results limit exceeded, retry with result count <= {max_yt_search_results_threshold} (can be changed in settings)',
                                log_priority = 2)

                else:
                    SAY(visible=visible,
                        log_message = 'Invalid value for YT search result count',
                        display_message = "Invalid value for YT search result count",
                        log_priority = 2)

                if origin is not None and ytv_choices and len(ytv_choices) > 1:
                    origin.offer_videos('/ys', ytv_choices)
                    return None
                if ytv_choices:
                    choose_media_url(media_url_choices=ytv_choices,
                                     **_presentation_options(presentation))

            except PlaybackBlockedError as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)
            except Exception as error:
                if offer_youtube_signin and _offer_youtube_signin(error, native_terminal=native_terminal):
                    return process(raw_command, native_terminal=native_terminal, offer_youtube_signin=False)
                report_youtube_error(error, 'search/playback')

        elif commandslist[0].lower() in ['/yl', '/youtube-link']:
            usage = 'Use /yl <YouTube URL> [--audio|--video|--auto].'
            if len(commandslist) == 1 or (len(commandslist) == 2 and not commandslist[1].strip()):
                message = 'Missing YouTube URL. ' + usage
            elif len(commandslist) > 2:
                message = 'Expected one YouTube URL. Remove the extra arguments. ' + usage
            else:
                media_url = commandslist[1]
                try:
                    valid_link = bool(id_if_url_is_of_yt_format(media_url))
                except ValueError:
                    valid_link = False
                if valid_link:
                    YOUTUBE_PLAY_TYPE = 0
                    try:
                        play_vas_media(media_url=media_url, single_video=True,
                                       **_presentation_options(presentation))
                    except PlaybackBlockedError as error:
                        SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)
                    except Exception as error:
                        if offer_youtube_signin and _offer_youtube_signin(error, native_terminal=native_terminal):
                            return process(raw_command, native_terminal=native_terminal, offer_youtube_signin=False)
                        report_youtube_error(error, 'playback')
                    return None
                message = 'Invalid YouTube URL. ' + usage
            SAY(visible=visible, display_message=message, log_message=message, log_priority=2)

        elif commandslist[0] in ['/ml', '/media-link']:
            if len(commandslist) == 2:
                user_aud_url = commandslist[1]
                if is_web_media_url(user_aud_url):
                    try:
                        play_vas_media(media_url=commandslist[1], media_type='general',
                                       **_presentation_options(presentation))
                    except PlaybackBlockedError as error:
                        SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)
                    except Exception as error:
                        if (not vas.controller.crossfade_seconds or vas.controller.snapshot().state
                                not in {PlaybackState.PLAYING, PlaybackState.CROSSFADING, PlaybackState.PAUSED}):
                            stopsong()
                        if isinstance(error, MediaFailure) and error.code != FailureCode.DECODE:
                            message = str(error)
                        else:
                            message = "The media link could not be decoded or played"
                        message = display_media_error(message)
                        SAY(
                            visible=visible,
                            display_message=message,
                            log_message=(
                                f"Custom media playback failed "
                                f"({getattr(error, 'code', type(error).__name__)})"
                            ),
                            log_priority=2,
                        )
                else:
                    SAY(visible=visible,
                        display_message = "Enter a valid HTTP(S) media link without embedded credentials",
                        log_message = "Invalid or unreachable media link",
                        log_priority = 2)
            else:
                SAY(visible=visible,
                    display_message = "Invalid media-link command (too long)",  # Too many args
                    log_message = "Invalid media-link command (too long)",
                    log_priority = 2)

        elif commandslist[0].lower() == 'library' and len(commandslist) > 1:
            try:
                library_command(commandslist[1:])
            except (LibraryError, ValueError, IndexError) as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist[0].lower() == 'queue':
            try:
                queue_command(commandslist[1:])
            except (QueueError, MediaFailure, ValueError, IndexError) as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist[0].lower() == 'playlist':
            try:
                playlist_command(commandslist[1:])
            except (PlaylistError, QueueError, MediaFailure, ValueError, IndexError) as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist[0].lower() == 'hotspots':
            try:
                hotspots_command(commandslist[1:])
            except (ValueError, OSError, SQLiteError) as error:
                IPrint(_command_rejection(raw_command, str(error)), visible=visible)

        elif commandslist[0].lower() == 'tag':
            try:
                tag_command(commandslist[1:])
            except (TagError, ValueError, PlaybackBlockedError) as error:
                IPrint(_command_rejection(raw_command, str(error)), visible=visible)

        elif commandslist[0].lower() == 'transfer':
            try:
                transfer_command(commandslist[1:])
            except (CollectionTransferError, PlaylistError, ValueError, IndexError) as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist[0].lower() == 'album':
            try:
                album_command(commandslist[1:])
            except (AlbumError, PlaylistError, QueueError, MediaFailure, ValueError, IndexError) as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist[0].lower() == 'radio':
            try:
                radio_command(commandslist[1:])
            except (RadioError, QueueError, MediaFailure, ValueError, IndexError) as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist[0].lower() in {'recommend', 'recommendations'}:
            try:
                recommendation_command(commandslist[1:])
            except (QueueError, ValueError, IndexError) as error:
                SAY(visible=visible, display_message=_command_rejection(raw_command, str(error)), log_message=str(error), log_priority=2)

        elif commandslist[0].lower() in {'like', 'dislike'}:
            media = _preference_media(vas.controller.snapshot().media)
            if media:
                if commandslist[0].lower() == 'like':
                    changed = PREFERENCES.set(media, PreferenceState.FAVORITE)
                else:
                    changed = PREFERENCES.set_blocked(media)
                if changed:
                    RECOMMENDER.record_event(media, commandslist[0].lower(), candidate=Candidate(media))
                IPrint(f'{commandslist[0].title()} {"recorded" if changed else "already set"}', visible=visible)
            else:
                IPrint('No active media', visible=visible)

        elif commandslist[0] in ['/wra', '/webradio']:
            if len(commandslist) == 1: # Default station is coffee if not stated otherwise
                r_station = 'coffee'
            elif len(commandslist) == 2:
                r_station = commandslist[1].strip()

            if len(commandslist) in [1, 2]:
                r_stations = ['coffee', 'chillout', 'lounge']

                radio_media = None
                if r_station.isnumeric():
                    if int(r_station)-1 in range(len(r_stations)):
                        r_station = r_stations[int(r_station)-1]
                        radio_media = r_station
                elif r_station in r_stations: # TODO - print these values in help...
                    radio_media = r_station

                if radio_media:
                    play_vas_media(media_url=None, media_type='radio', media_name=r_station)
                else:
                    SAY(visible=visible,
                        display_message = f'Unknown webradio station {colored.fg("navajo_white_1")}"{r_station}"{colored.fg("magenta_3a")} selected'+\
                                           '\n'+f'Choose one of the following stations ({colored.fg("navajo_white_1")}index or name{colored.fg("magenta_3a")}):',
                        log_message=f'Unknown webradio station "{r_station}" selected',
                        log_priority = 2)
                    IPrint(tbl([(f"{colored.fg('light_red')}/wra {i+1}{colored.attr('reset')}", j) for i, j in enumerate(r_stations)], tablefmt='plain'), visible=visible)
            else:
                SAY(visible=visible,
                    display_message = "Unknown webradio command (too long)",
                    log_message = "Unknown webradio command (too long)",
                    log_priority = 2)


        elif commandslist[0] in ['/rs', '/reddit-sessions']:
            IPrint(REDDIT_RETIRED_MESSAGE, visible=visible)

        elif commandslist in [['vivojay', 'favourite'], ['vivojay', 'fav']]:
            IPrint(
                'The legacy hard-coded favorite shortcut is retired; use fav, favs, or recommend related.',
                visible=visible,
            )

        else:
            IPrint(_command_rejection(raw_command, 'Unrecognized command or arguments. Type help for commands.'), visible=visible)


def prompt_text(web_badge=''):
    """Build the testing snapshot's richer two-line prompt from live state."""
    palette = resolved_theme(SETTINGS.get('appearance', {}))['terminal']
    def ink(key):
        return ansi_foreground(palette[key]) if sys.stdout.isatty() and 'NO_COLOR' not in os.environ else ''

    status_projection = _playback_status_projection()
    has_active_label = status_projection.media_id is not None and status_projection.display_state != 'Stopped'
    if has_active_label:
        title = _status_media_label(status_projection)
        prefix = f'[{status_projection.library_index}] ' if status_projection.library_index else ''
        first = (
            ink('magenta') + '┏━' +
            ink('foreground') +
            f' {prefix}{text_overflow_prettify(str(title), 64)} '
            f'[{_status_source_label(status_projection).lower()}]'
        )
        state = {
            'Playing': 'playing ▶',
            'Paused': 'paused Ⅱ',
            'Buffering': 'buffering …',
            'Resolving': 'resolving …',
            'Seeking': 'seeking …',
            'Crossfading': 'crossfading',
            'Failed': 'failed !',
            'Stopping': 'stopping …',
            'Finished': 'finished',
        }.get(status_projection.display_state, status_projection.display_state.lower())
        if status_projection.live:
            status = f'LIVE ━ {_status_time(status_projection.position_seconds)} ━ {state}'
        elif status_projection.duration_seconds is not None:
            status = (
                f'{_status_time(status_projection.position_seconds)} ━ '
                f'{_status_time(status_projection.duration_seconds)} ━ '
                f'{status_projection.percent:>3.0f}% ━ {state}'
            )
        else:
            status = f'{_status_time(status_projection.position_seconds)} ━ duration ? ━ {state}'
        if status_projection.queue_position is not None:
            status += f' ━ Q {status_projection.queue_position}/{status_projection.queue_count}'
        if chapter_label := _status_chapter_label(status_projection.chapter):
            status += f' ━ {truncate_display_cells(chapter_label, 36)}'
        if status_projection.safe_error:
            status += f' ━ {truncate_display_cells(status_projection.safe_error, 48)}'
    else:
        first = ink('magenta') + '┏━' + ink('foreground') + ' (Not Playing)'
        status = 'ready'
    if web_badge:
        status += ' ━ ' + web_badge
    room = LIVE_ROOMS.room
    if room and not room.done.is_set():
        status += ' ━ ' + ('ON AIR' if room.url.startswith('https:') else 'LOCAL PREVIEW')
        if getattr(getattr(room, 'health', None), 'warning', False) is True:
            status += ' · CHECK LIVE LINK'
    elif isinstance(getattr(LIVE_ROOMS, 'failure', None), str) and LIVE_ROOMS.failure:
        status += ' ━ LIVE OFFLINE · live status'
    second = (
        ink('magenta') + '┗━ ' +
        ink('cyan') + status + ' ' +
        ink('yellow') + '❱ ' +
        colored.attr('reset') + ink('foreground')
    )
    return f'{first}{colored.attr("reset")}\n{second}'


def mainprompt():
    global visible
    if _START_IN_TUI:
        COMMAND_BUSY.set()
        try:
            tui_command([], direct=True)
        finally:
            COMMAND_BUSY.clear()
            exitplayer()
        return

    from mariana.command_prompt import read_command
    from mariana.command_values import make_value_provider

    value_provider = make_value_provider(sys.modules[__name__])
    while True:
        try:
            prompt = prompt_text()
            command = read_command(prompt, value_provider=value_provider) if visible else getpass(prompt)
            print(colored.attr('reset'), end='')
            COMMAND_BUSY.set()
            try:
                outcode = process(command, native_terminal=True)
            finally:
                COMMAND_BUSY.clear()

            if isinstance(outcode, bool) and not outcode:
                exitplayer()
                break
        except KeyboardInterrupt:
            IPrint('\n', visible=visible)


def showversion():
    global visible, SYSTEM_SETTINGS
    if visible and SYSTEM_SETTINGS:
        try:
            print(colored.fg('aquamarine_3')+\
                  f"v {__version__}"+\
                  colored.attr('reset'))
            print()
        except Exception:
            pass


def banner_command(arguments):
    """Configure occasion greetings independently of overall banner visibility."""
    normalized = [value.casefold() for value in arguments]
    section = SETTINGS.get('banner') if isinstance(SETTINGS.get('banner'), dict) else {}
    enabled = bool(section.get('occasion greetings', True))
    country_setting = section.get('country', 'auto')
    if normalized == ['help']:
        IPrint('banner status|show|preview YYYY-MM-DD|occasions on|off|country auto|ISO|detect|subdivision CODE|none\n'
               'Country detection contacts ipapi.co only after confirmation and saves its country code. '
               'Automatic region uses OS settings. Calendars are offline; lunar dates can vary locally.', visible=visible)
        return None
    if len(arguments) == 2 and normalized[0] == 'preview':
        from datetime import date
        showbanner(current=date.fromisoformat(arguments[1]))
        return None
    if not normalized or normalized == ['status']:
        country = configured_country(country_setting)
        IPrint(
            f'Occasion greetings: {"enabled" if enabled else "disabled"}; '
            f'country: {country or "unresolved"} '
            f'({"operating-system region" if str(country_setting).casefold() == "auto" else "explicit"})',
            visible=visible,
        )
        IPrint(f'Subdivision: {section.get("subdivision") or "none"}; calendar: offline; '
               'use banner help for controls.', visible=visible)
        return {'enabled': enabled, 'country': country, 'country_setting': country_setting}
    if normalized == ['show']:
        showbanner()
        return None
    requested_enabled = None
    requested_country = None
    requested_subdivision = section.get('subdivision')
    subdivision_changed = False
    if len(normalized) == 2 and normalized[0] == 'occasions' and normalized[1] in {
        'on', 'off', 'enable', 'disable',
    }:
        requested_enabled = normalized[1] in {'on', 'enable'}
    elif normalized[:2] == ['country', 'detect']:
        yes, extra = _confirmation_bypass(arguments[2:])
        if extra:
            raise ValueError('Usage: banner country detect [--yes]')
        if not _confirm_action('Contact ipapi.co with your public network address to detect and save only your country?', assume_yes=yes):
            return None
        requested_country = detect_country()
        requested_subdivision = None
        subdivision_changed = True
    elif len(arguments) == 2 and normalized[0] == 'country':
        requested_country = arguments[1]
        validate_region(configured_country(requested_country))
        requested_subdivision = None
        subdivision_changed = True
    elif len(arguments) == 2 and normalized[0] == 'subdivision':
        requested_subdivision = validate_region(configured_country(country_setting), arguments[1])
        subdivision_changed = True
    else:
        raise ValueError('Usage: banner status|show|help|preview YYYY-MM-DD|occasions on|off|country auto|ISO|detect|subdivision CODE|none')
    with _SETTINGS_WRITE_LOCK:
        previous = SETTINGS.get('banner')
        updated = dict(previous) if isinstance(previous, dict) else {}
        if requested_enabled is not None:
            updated['occasion greetings'] = requested_enabled
        if requested_country is not None:
            updated['country'] = requested_country.casefold() if requested_country.casefold() == 'auto' \
                else requested_country.upper()
        if subdivision_changed:
            updated['subdivision'] = requested_subdivision
        SETTINGS['banner'] = updated
        try:
            save_user_settings(SETTINGS, RUNTIME_PATHS.settings)
        except Exception:
            if previous is None:
                SETTINGS.pop('banner', None)
            else:
                SETTINGS['banner'] = previous
            raise
    if DESKTOP_CONTROL.enabled:
        DESKTOP_CONTROL.emit('theme', {'occasion': visual_occasion(SETTINGS), 'verse': desktop_verse(SETTINGS)})
    return banner_command(['status'])


def showbanner(*, current=None, compact=False):
    global visible
    banner_lines = []

    if visible:
        banner_settings = SETTINGS.get('banner')
        banner_settings = banner_settings if isinstance(banner_settings, dict) else {}
        greeting = None
        palette = None
        occasions = ()
        _country = None
        if bool(banner_settings.get('occasion greetings', True)):
            try:
                greeting, occasions, _country = occasion_greeting(
                    current=current,
                    country_setting=banner_settings.get('country', 'auto'),
                    subdivision=banner_settings.get('subdivision'),
                )
                palette = occasion_palette(occasions)
            except ValueError:
                pass
        if greeting:
            styled = bool(sys.stdout and sys.stdout.isatty() and 'NO_COLOR' not in os.environ
                          and os.environ.get('TERM') != 'dumb')
            greeting = banner_line(greeting, occasions, _country, compact=compact, styled=styled)
        if compact:
            IPrint(f'Mariana {__version__} · help · tui', visible=visible)
            if greeting:
                IPrint(greeting, visible=visible)
            return
        try:
            with RUNTIME_PATHS.resource('res', 'banner.banner').open(encoding='utf-8') as file:
                banner_lines = file.read().splitlines()
                maxlen = len(max(banner_lines, key=len))
                if maxlen % 10 != 0:
                    maxlen = (maxlen // 10 + 1) * 10 # Smallest multiple of 10 >= maxlen,
                                                     # Since 10 is the length of cols...
                                                     # So lines will be printed with full olor range
                                                     # and would be more visually pleasing...
                banner_lines = [(x + ' ' * (maxlen - len(x))) for x in banner_lines]
                for logo_line in banner_lines:
                    blue_gradient_print(logo_line, palette or cols+cols[::-1])
        except OSError:
            pass

        if greeting:
            IPrint(greeting, visible=visible)

    if visible: showversion()


def initialize_audio_output():
    if os.environ.get('MARIANA_E2E') == '1':
        return
    try:
        default_output_device()
    except Exception as error:
        raise RuntimeError(
            "Mariana Player could not initialize an audio output device. "
            "Connect or enable speakers and verify the operating-system audio settings."
        ) from error


_process_command = process


def run():
    global enforce_os_requirement, visible, USER_DATA

    if not FOCUS_MODE.recovery_required:
        initialize_audio_output()
    if PRESENCE.mode != PresencePrivacyMode.OFF:
        PRESENCE.start()
    DESKTOP_CONTROL.start_request_listener(_desktop_control_request)
    DESKTOP_CONTROL.start_playback_monitor(_playback_status_projection)
    def update_safety():
        reasons = []
        if COMMAND_BUSY.is_set():
            reasons.append('command-active')
        if SLEEP_TIMER.status().active:
            reasons.append('sleep-timer')
        if vas.controller.snapshot().state not in {PlaybackState.IDLE, PlaybackState.PAUSED, PlaybackState.FAILED}:
            reasons.append('playback-active')
        if BROADCASTER.snapshot().state != BroadcastState.IDLE or LIVE_ROOMS.room is not None:
            reasons.append('broadcast-active')
        jobs = LIBRARY_SERVICE.status().get('jobs', [])
        if any(job.get('status') == 'leased' for job in jobs):
            reasons.append('profiler-transaction')
        download_jobs = DOWNLOADS.status()
        if any(job.get('state') in {'queued', 'running', 'paused'} for job in download_jobs):
            reasons.append('download-active')
        return not reasons, reasons
    DESKTOP_CONTROL.start_safety_monitor(update_safety)
    DESKTOP_CONTROL.emit('ready', {
        'listener_profile_id': RUNTIME_PATHS.profile_id,
        'workspace_id': RUNTIME_PATHS.workspace_id,
        'runtime_directory': str(RUNTIME_PATHS.data),
        'version': __version__,
        'theme': active_theme(SETTINGS.get('appearance', {})),
        'theme_colors': saved_colors(SETTINGS.get('appearance', {}), active_theme(SETTINGS.get('appearance', {}))),
        'occasion': visual_occasion(SETTINGS),
        'verse': desktop_verse(SETTINGS),
        'close_button_behavior': _configured_desktop_close_behavior(SETTINGS),
    })
    homepage_projection = HOMEPAGE.snapshot()
    DESKTOP_CONTROL.emit('homepage', dict(homepage_projection))
    DESKTOP_CONTROL.emit('artwork', ARTWORK.projection().to_dict())
    SCHEDULE.start()
    if homepage_projection['online_enabled'] and not FOCUS_MODE.recovery_required and not SCHEDULE.enabled():
        HOMEPAGE.refresh_async()
    _emit_queue_desktop_state()
    DESKTOP_CONTROL.emit('download', {'jobs': DOWNLOADS.status()})
    LIBRARY_SERVICE.start(initial_scan=True)
    USER_DATA['default_user_data']['stats']['log_ins'] += 1
    save_user_data()

    if FIRST_BOOT and not FOCUS_MODE.recovery_required:
        startup_sound_path = RUNTIME_PATHS.resource('res', 'first_boot_startup_sound.mp3')
        if startup_sound_path.is_file():
            vas.set_media(_type='local', localpath=startup_sound_path)
            vas.media_player(action='play')
        if not _START_IN_TUI:
            notify(Time = 6000) # For 6 seconds

    if visible and not _START_IN_TUI:
        showbanner(compact=True)
        if FOCUS_MODE.recovery_required:
            IPrint(_focus_status_text(FOCUS_MODE.status()), visible=visible)
        if homepage_projection['show_on_startup'] and not getattr(DESKTOP_CONTROL, 'enabled', False):
            _print_home_summary(homepage_projection, startup=True)
    mainprompt()


def startup():
    global enforce_os_requirement, SOFT_FATAL_ERROR_INFO

    if enforce_os_requirement and sys.platform not in {'win32', 'darwin', 'linux'}:
        sys.exit(f'ABORTING: Mariana Player does not support {sys.platform}')
    if FOCUS_MODE.recovery_required:
        # A locked recovery shell needs neither audio tools nor first-run
        # downloads. Preserve all non-playback fatal checks and explicit aborts.
        playback_only = (
            FATAL_ERROR_INFO == '; '.join(RUNTIME_REPORT.errors)
            and set(RUNTIME_REPORT.errors) <= PLAYBACK_PREREQUISITE_ERRORS
        )
        if not SOFT_FATAL_ERROR_INFO and (not FATAL_ERROR_INFO or playback_only):
            run()
        elif FATAL_ERROR_INFO and not SOFT_FATAL_ERROR_INFO:
            if _START_IN_TUI:
                sys.exit(f'FATAL ERROR ENCOUNTERED: {FATAL_ERROR_INFO}')
            IPrint(f'FATAL ERROR ENCOUNTERED: {FATAL_ERROR_INFO}', visible=visible)
            sys.exit(1)
        return

    was_first_boot = FIRST_BOOT
    if was_first_boot:
        DESKTOP_CONTROL.emit('desktop-open', {'panel': 'console'})
    try: first_startup_greet(FIRST_BOOT)
    except Exception: raise

    if not was_first_boot and not SOFT_FATAL_ERROR_INFO:
        ensure_managed_tool_migration()

    if not SOFT_FATAL_ERROR_INFO: # End program silently if SOFT_FATAL_ERROR_INFO is set
        if FATAL_ERROR_INFO:
            if _START_IN_TUI:
                sys.exit(f'FATAL ERROR ENCOUNTERED: {FATAL_ERROR_INFO}')
            IPrint(f"FATAL ERROR ENCOUNTERED: {FATAL_ERROR_INFO}", visible=visible)
            IPrint("Exiting program...", visible=visible)
            sys.exit(1) # End program...forcefully...
        else: run()


if __name__ == '__main__':
    if _START_IN_TUI:
        from mariana.setup_terminal import direct_screen

        with direct_screen():
            try:
                startup()
            except (EOFError, KeyboardInterrupt):
                pass
    else:
        startup()
else:
    print(' '*30, end='\r')  # Get rid of the current '\r'...

# Way to convert chars outside BMP to unicode:
# out_str = test_str.encode('utf-16','surrogatepass').decode('utf-16')
