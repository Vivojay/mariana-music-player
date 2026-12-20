
import os
import re
import threading
from html import escape
from pathlib import Path

from config_manager import load_system_settings, load_user_settings
from logger import SAY
from mariana.content_advisories import source_advisories
from mariana.models import IdentityStatus, MediaRef, MediaSource, TrackIdentity
from mariana.paths import runtime_paths

APP_DIR = Path(__file__).resolve().parents[1]
TEMP_DIR = runtime_paths().temporary
RES_DIR = runtime_paths().resource('res')
WALLPAPER_DIR = RES_DIR / 'lyrics-wallpapers'
STYLE_PATH = TEMP_DIR / 'lyrics.css'

IDENTIFICATION_SERVICE = None
PLAYBACK_CONTROLLER = None


def configure(identification_service, playback_controller):
    global IDENTIFICATION_SERVICE, PLAYBACK_CONTROLLER
    IDENTIFICATION_SERVICE = identification_service
    PLAYBACK_CONTROLLER = playback_controller
def get_settings():
    SYSTEM_SETTINGS = load_system_settings()
    SETTINGS = load_user_settings()

    SUPPORTED_FILE_TYPES = SYSTEM_SETTINGS["system_settings"]["supported_file_types"]
    LYRICS_SETTINGS = SETTINGS['lyrics']

    return SUPPORTED_FILE_TYPES, LYRICS_SETTINGS

# Settings are needed only for an explicit lyrics request. Loading them while
# importing the application duplicated startup I/O and could perform an atomic
# settings migration before the desktop had rendered.
SUPPORTED_FILE_TYPES = ()
LYRICS_SETTINGS = {}
FOOT_TEXT = "Lyrics provided by LRCLIB; identification by Chromaprint/AcoustID/MusicBrainz"

def atoi(text):
    return int(text) if text.isdigit() else text

def natural_keys(text):
    '''
    alist.sort(key=natural_keys) sorts in human order
    http://nedbatchelder.com/blog/200712/human_sorting.html
    (See Toothy's implementation in the comments)
    '''
    return [ atoi(c) for c in re.split(r'(\d+)', text) ]

def get_lyrics(max_wait_lim,
               get_related,
               songfile=None,
               weblink=None,
               isYT=False):

    """
    `lyr`: An intermediate string which is processed into `text_to_be_displayed`
    `head_text` and `text_to_be_displayed` are the important final results
    which are then returned as a tuple
    """
    global SUPPORTED_FILE_TYPES
    SUPPORTED_FILE_TYPES, _ = get_settings()

    head_text = "Lyrics N/A"
    text_to_be_displayed = "(Lyrics not available)"

    del max_wait_lim, get_related
    if IDENTIFICATION_SERVICE is None:
        return (text_to_be_displayed, head_text)
    if songfile:
        if not songfile.endswith(tuple(SUPPORTED_FILE_TYPES)):
            return (text_to_be_displayed, head_text)
        media = MediaRef(MediaSource.LOCAL, str(Path(songfile).resolve()))
        pcm = None
    elif weblink:
        source = MediaSource.YOUTUBE if isYT else MediaSource.URL
        media = MediaRef(source, weblink, resolver_data={"youtube": isYT})
        pcm = None
        if PLAYBACK_CONTROLLER is not None:
            snapshot = PLAYBACK_CONTROLLER.snapshot()
            if snapshot.media is not None:
                media = snapshot.media
                pcm = PLAYBACK_CONTROLLER.fingerprint_pcm()
    else:
        return (text_to_be_displayed, head_text)

    identity = IDENTIFICATION_SERVICE.identify(media, pcm=pcm)
    if identity.status != IdentityStatus.IDENTIFIED:
        identity = TrackIdentity(
            identity.status,
            title=media.title,
            artist=media.artist,
            album=media.album,
            duration=media.duration,
            confidence=identity.confidence,
            provenance=identity.provenance,
            metadata=identity.metadata,
        )
    result = IDENTIFICATION_SERVICE.lyrics(media, identity)
    if result.status == IdentityStatus.IDENTIFIED and (result.plain or result.synced):
        head_text = " — ".join(value for value in (identity.artist, identity.title) if value) or media.title or "Lyrics"
        if source_advisories(media)["explicit"] == "explicit":
            head_text = f"🅴 {head_text}"
        text_to_be_displayed = result.plain or result.synced
    elif identity.status == IdentityStatus.UNAVAILABLE:
        reason = identity.metadata.get("reason", "Audio identification is unavailable")
        head_text = "Lyrics identification unavailable"
        text_to_be_displayed = (f"{reason}. Use 'media identify key' for fingerprinting. "
                                "Try 'lyrics current --refresh' for a title and artist lookup."
                                if "ACOUSTID_API_KEY" in reason else f"{reason}. Try 'lyrics current --refresh'.")

    return (text_to_be_displayed, head_text)

def create_lyrics_html():
    try:
        with (TEMP_DIR / 'lyrics.txt').open('r', encoding='utf-8') as fp:
            cached_lyrics = fp.read()

        cached_lyrics_lines = cached_lyrics.split('-'*80, 2)
        if len(cached_lyrics_lines) != 3:
            return 1
        head_text = escape(cached_lyrics_lines[1].strip())
        head_text = f"<h1 class = 'main'>{head_text}</h1>"

        lyrics_lines = cached_lyrics_lines[2].strip().splitlines()
        lyrics_lines = [f"<p>{escape(line)}</p>" if line else "</div>\n\n<br>\n\n<div>" for line in lyrics_lines]

        prefix = [
                    '<!DOCTYPE html>',
                    '<html>',
                    '<head>',
                    '    <meta charset="UTF-8">',
                    '    <meta name="viewport" content="width=device-width, initial-scale=1.0">',
                    f'    <link rel="stylesheet" href="{STYLE_PATH.as_uri()}">',
                    '    <link rel="preload" href="Elsie-Regular.ttf" as="font" type="font/ttf" crossorigin>',
                    '    <link rel="preconnect" href="https://fonts.googleapis.com">',
                    '    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
                    '    <link href="https://fonts.googleapis.com/css2?family=Arima+Madurai:wght@500&display=swap" rel="stylesheet">',
                    '</head>',
        ]

        lyrics_lines = prefix + ['\n', '<body>', head_text, '\n<hr>\n\n<div>'] + lyrics_lines + ['</div>', '</body>', '</html>']
        lyrics = '\n'.join(lyrics_lines)

        with (TEMP_DIR / 'lyrics.html').open('w', encoding='utf-8') as fp:
            fp.write(lyrics)

        return 0
    except OSError:
        return 1


def show_window(max_wait_lim,
                show_window,
                get_related,
                refresh_lyrics = True,
                visible=True,
                songfile=None,
                weblink=None,
                isYT=False):

    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    PROVIDED_WALLPAPER_NAMES = os.listdir(WALLPAPER_DIR)
    PROVIDED_WALLPAPER_NAMES.sort(key=natural_keys)

    if refresh_lyrics:
        text_to_be_displayed, head_text = get_lyrics(songfile=songfile,
                                                     get_related=get_related,
                                                     weblink=weblink,
                                                     isYT=isYT,
                                                     max_wait_lim=max_wait_lim)

        # Create CSS file from default.css and the provided lyrics wallpaper image name (from settings file)

        with (RES_DIR / 'default.css').open('r', encoding='utf-8') as default_css_file:
            default_css = default_css_file.read()

        body_css = 'body {\n'
        DEFAULT_BG_PATH = 'lyrics-wallpapers/1.DEFAULT.jpg'
        _, LYRICS_SETTINGS = get_settings()

        # Using a solid color wallpaper
        if LYRICS_SETTINGS['use solid color bg']:
            body_css += '  background-color: {0};\n'.format(LYRICS_SETTINGS['solid color bg']['color'])

        # Using an image wallpaper
        else:
            # Initialize lyrics bg image path to the DEFAULT wallpaper (1.DEFAULT.jpg)
            lyrics_bg_image_abs_path = DEFAULT_BG_PATH
            lyrics_bg_image_dir = LYRICS_SETTINGS['webview wallpaper']['wallpaper folder']

            # Wallpaper directory is explicitly provided
            if lyrics_bg_image_dir and Path(lyrics_bg_image_dir).is_dir():
                lyrics_bg_image_file = LYRICS_SETTINGS['webview wallpaper']['wallpaper name or number']
                if not lyrics_bg_image_file.endswith('.jpg'):
                    lyrics_bg_image_file += '.jpg'

                if lyrics_bg_image_file:
                    lyrics_bg_image_file = Path(lyrics_bg_image_dir) / lyrics_bg_image_file
                    if lyrics_bg_image_file.is_file():
                        lyrics_bg_image_abs_path = str(lyrics_bg_image_file.resolve())
                    else:
                        SAY(visible=visible,
                            display_message = 'You entered invalid wallpaper file name. Reverting to default',
                            log_message = 'Wallpaper file name invalid, reverting to default',
                            log_priority = 2)

            # Wallpaper directory implicitly reverted to default
            else:
                lyrics_bg_image_dir = 'lyrics-wallpapers'
                lyrics_bg_image_file = LYRICS_SETTINGS['webview wallpaper']['wallpaper name or number']

                if isinstance(lyrics_bg_image_file, int):
                    lyrics_bg_image_index = int(lyrics_bg_image_file)-1
                    if lyrics_bg_image_index in range(len(PROVIDED_WALLPAPER_NAMES)):
                        lyrics_bg_image_file = PROVIDED_WALLPAPER_NAMES[lyrics_bg_image_index]
                    else:
                        SAY(visible=visible,
                            display_message = f'You entered wallpaper number {lyrics_bg_image_index + 1}. Try again with a number between 1 and {len(PROVIDED_WALLPAPER_NAMES)}.\n'\
                                              'Reverting to default',
                            log_message = 'Wallpaper index out of bounds, reverting to default',
                            log_priority = 2)
                        lyrics_bg_image_file = None

                if lyrics_bg_image_file:
                    if not lyrics_bg_image_file.endswith('.jpg'):
                        lyrics_bg_image_file += '.jpg'

                    if (RES_DIR / lyrics_bg_image_dir / lyrics_bg_image_file).is_file():
                        lyrics_bg_image_abs_path = os.path.join(lyrics_bg_image_dir, lyrics_bg_image_file)


            body_css += \
                '  background-image: linear-gradient(to right, rgba(0, 0, 0, 0.9), rgba(0, 0, 0, 0.3), rgba(255, 255, 255, 0.2)),\n'\
                '  url("{0}");\n\n'\
                \
                '  background-size: cover;\n'\
                '  background-repeat: no-repeat;\n'\
                '  background-position: center bottom;\n'\
                '  background-attachment: fixed;'.format(lyrics_bg_image_abs_path.replace('\\', '/'))

        body_css += '\n}'

        default_css += body_css

        STYLE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with STYLE_PATH.open('w', encoding='utf-8') as css_file:
            css_file.write(default_css)

        # try:
        # os.path.isdir('../temp/')
        with (TEMP_DIR / 'lyrics.txt').open('w', encoding='utf-8') as fp:
            fp.write('-'*80+'\n')
            fp.write(head_text+'\n')
            fp.write('-'*80+'\n\n')
            fp.write(text_to_be_displayed+'\n')
        # except Exception:
        #     raise

        _ = create_lyrics_html() # TODO - Do something with the value (0 or 1) ?

    else:
        try:
            with (TEMP_DIR / 'lyrics.txt').open('r', encoding='utf-8') as fp:
                cached_lyrics = fp.read()
            cached_lyrics_lines = cached_lyrics.split('-'*80, 2)
            head_text = cached_lyrics_lines[1].strip()
            text_to_be_displayed = cached_lyrics_lines[2].strip()

        except Exception:
            head_text = "Lyrics N/A"
            text_to_be_displayed = "(Lyrics not available)"

    if not show_window:
        return None

    from mariana.terminal_io import current_session
    if current_session() is not None:
        from mariana.terminal_text import view_text
        return view_text(head_text, text_to_be_displayed)

    lyrics_spawn_params = {
        'text_to_be_displayed': text_to_be_displayed,
        'head_text': head_text,
        'foot_text': FOOT_TEXT,
    }
    from .lyrics_window_spawn import spawn_lyrics_window

    # A frozen build's sys.executable is Mariana itself. Launching the helper with
    # it used to create a second full player session. A daemon UI thread keeps the
    # lyrics window independent without spawning the application recursively.
    worker = threading.Thread(
        target=spawn_lyrics_window,
        kwargs=lyrics_spawn_params,
        name='mariana-lyrics-window',
        daemon=True,
    )
    worker.start()
    return worker
