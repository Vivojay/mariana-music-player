"""Immutable, privacy-safe command metadata for future completion surfaces."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from mariana.commands import ALIAS_COMPATIBILITY


class CommandCategory(StrEnum):
    GETTING_STARTED = "Getting started"
    PLAYBACK = "Playback"
    SEEK_FADE = "Seek and fade"
    QUEUE = "Queue"
    ONLINE = "Search and online sources"
    DOWNLOADS = "Downloads"
    LIBRARY = "Library"
    FAVORITES = "Favourites and blocked media"
    PLAYLISTS = "Playlists and albums"
    COMPOSITION = "Composition"
    PAIRED_DESKTOPS = "Paired desktops"
    LYRICS = "Lyrics"
    RADIO = "Radio and stations"
    DISCORD = "Discord Presence"
    SETTINGS = "Settings"
    DIAGNOSTICS = "Diagnostics"
    DESTRUCTIVE = "Dangerous/destructive commands"


class CommandRisk(StrEnum):
    READ_ONLY = "read-only"
    STATE_CHANGING = "state-changing"
    DESTRUCTIVE = "destructive"
    EXTERNAL_ACTION = "external-action"


@dataclass(frozen=True, slots=True)
class CommandAlias:
    spelling: str
    scope: str
    status: str


@dataclass(frozen=True, slots=True)
class CommandForm:
    tokens: tuple[str, ...] = ()
    argument_kinds: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CommandSpec:
    key: str
    canonical: str
    category: CommandCategory
    summary: str
    risk: CommandRisk = CommandRisk.READ_ONLY
    forms: tuple[CommandForm, ...] = ()
    aliases: tuple[CommandAlias, ...] = ()
    availability: tuple[str, ...] = ()
    suggest: bool = True


def _aliases_for(canonical: str) -> tuple[CommandAlias, ...]:
    return tuple(
        CommandAlias(alias, entry.scope, entry.status)
        for entry in ALIAS_COMPATIBILITY
        if entry.canonical == canonical
        for alias in entry.aliases
    )


def _forms(*tokens: str, arguments: tuple[str, ...] = (), flags: tuple[str, ...] = ()) -> tuple[CommandForm, ...]:
    base = (CommandForm(argument_kinds=arguments, flags=flags),) if arguments or flags else ()
    return base + tuple(CommandForm((token,)) for token in tokens)


def _spec(
    key: str,
    canonical: str,
    category: CommandCategory,
    summary: str,
    *,
    risk: CommandRisk = CommandRisk.READ_ONLY,
    forms: tuple[CommandForm, ...] = (),
    availability: tuple[str, ...] = (),
    suggest: bool = True,
) -> CommandSpec:
    return CommandSpec(
        key,
        canonical,
        category,
        summary,
        risk,
        forms,
        _aliases_for(canonical),
        availability,
        suggest,
    )


COMMAND_CATALOG = (
    _spec("help", "help", CommandCategory.GETTING_STARTED, "Show command help", forms=_forms(arguments=("help-topic",))),
    _spec("library.all", "all", CommandCategory.GETTING_STARTED, "List indexed media"),
    _spec("library.list", "ls", CommandCategory.LIBRARY, "List or filter indexed media with a regular expression", forms=_forms(arguments=("count, indexes, range, or regex",), flags=("o", "desc"))),
    _spec("library.similar", "similar", CommandCategory.LIBRARY, "Find similar recordings in the local library",
          forms=_forms("help", arguments=("current-or-library-index",), flags=("--mode", "--limit"))),
    _spec("library.similar.scan", "similar scan", CommandCategory.LIBRARY, "Index short local audio excerpts for similarity",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("current-or-library-index",), flags=("--limit", "--retry"))),
    _spec("library.recents", "recents", CommandCategory.LIBRARY, "List or filter recently played media with a regular expression", forms=_forms(arguments=("count, indexes, range, or regex",), flags=("o", "desc"))),
    _spec("status.now", "now", CommandCategory.PLAYBACK, "Show current playback"),
    _spec("status.now-detail", "now*", CommandCategory.PLAYBACK, "Show detailed current playback"),
    _spec("status.progress", "progress", CommandCategory.PLAYBACK, "Show playback progress"),
    _spec("status.chapters", "chapters", CommandCategory.PLAYBACK, "Inspect, like or jump to a chapter", risk=CommandRisk.STATE_CHANGING, forms=_forms("list", "liked", "like", "unlike", "current", "show", "find", "goto", "next", "prev", "first", "last", "restart", "help"), availability=("current-media",)),
    _spec("wall", "wall", CommandCategory.LIBRARY, "Collect, review and exchange music walls", risk=CommandRisk.STATE_CHANGING,
          forms=_forms("help", "profile", "profiles", "list", "feed", "add", "listen", "review", "take", "article", "delete", "export", "import", "follow", "unfollow", "forget", "matches", "quiz", "answer", "badges", "history", "stats")),
    _spec("captions", "captions", CommandCategory.PLAYBACK, "Choose video captions; remember local track and timing preferences", risk=CommandRisk.STATE_CHANGING, forms=_forms("status", "tracks", "select", "auto", "load", "replace", "on", "off", "clear", "offset", "shift"), availability=("current-media",)),
    _spec("captions.language", "captions language", CommandCategory.SETTINGS, "Show or persist ordered caption language codes; auto clears them", risk=CommandRisk.STATE_CHANGING, forms=_forms("auto", arguments=("language-codes",))),
    _spec("avsync", "avsync", CommandCategory.PLAYBACK, "Adjust picture timing against current audio", risk=CommandRisk.STATE_CHANGING, forms=_forms("status", "set", "shift", "reset"), availability=("current-media",)),
    _spec("profile", "profile", CommandCategory.SETTINGS, "Create and choose local listener profiles",
          risk=CommandRisk.STATE_CHANGING, forms=_forms("list", "current", "create", "use", "rename", "help")),
    _spec("accounts", "accounts", CommandCategory.ONLINE, "Connect music and social accounts or save a public profile",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("list", "help", "setup", "connect", "finish", "cancel", "verify",
                                                        "activity", "link", "open", "unlink", "disconnect")),
    _spec("artist", "artist", CommandCategory.ONLINE, "Discover and follow artists by catalogue ID",
          forms=_forms("list", "help")),
    _spec("artist.discover", "artist discover", CommandCategory.ONLINE, "Find artists credited on recent and upcoming releases",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("optional-genre",))),
    _spec("artist.emerging", "artist emerging", CommandCategory.ONLINE, "Find recently formed groups, optionally by genre",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("optional-genre",))),
    _spec("artist.search", "artist search", CommandCategory.ONLINE, "Find artist identities by name",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("artist-name",))),
    _spec("artist.follow", "artist follow", CommandCategory.FAVORITES, "Save a verified artist identity",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("artist-id",))),
    _spec("artist.unfollow", "artist unfollow", CommandCategory.FAVORITES, "Remove a followed artist",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("artist-id",))),
    _spec("artist.releases", "artist releases", CommandCategory.ONLINE, "Recent and forthcoming releases by followed artists",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("optional-artist-id",))),
    _spec("artist.tracks", "artist tracks", CommandCategory.ONLINE, "Recent and forthcoming recordings by followed artists",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("optional-artist-id",))),
    _spec("artist.refresh", "artist refresh", CommandCategory.ONLINE, "Check followed artists and save new updates",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("optional-artist-id",))),
    _spec("artist.inbox", "artist inbox", CommandCategory.FAVORITES, "Read saved artist updates offline", forms=_forms("all")),
    _spec("artist.read", "artist read", CommandCategory.FAVORITES, "Mark saved artist updates as read",
          risk=CommandRisk.STATE_CHANGING, forms=_forms("all", arguments=("inbox-item-id",))),
    _spec("artist.news", "artist news", CommandCategory.ONLINE, "Find followed artist mentions in music press headlines",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("optional-artist-id",))),
    _spec("home", "home", CommandCategory.GETTING_STARTED, "Open the local-first homepage",
          forms=_forms("full", "status")),
    _spec("home.search", "home search", CommandCategory.GETTING_STARTED, "Search bundled programmes and stations offline",
          forms=_forms(arguments=("optional-query",))),
    _spec("home.details", "home details", CommandCategory.GETTING_STARTED, "Inspect a bundled source and its available actions",
          forms=_forms(arguments=("catalogue-id",))),
    _spec("home.sources", "home sources", CommandCategory.ONLINE, "Search the offline directory of official sources",
          forms=_forms(arguments=("optional-query",))),
    _spec("home.picks", "home picks", CommandCategory.ONLINE, "List current selectable release and catalogue cards", forms=_forms(arguments=("optional-query",))),
    _spec("home.pick", "home pick", CommandCategory.ONLINE, "Inspect a release edition or page of published media",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("card-id", "optional-page"))),
    _spec("home.choices", "home choices", CommandCategory.ONLINE, "Show the current selection, revision and numbered rows"),
    _spec("home.versions", "home versions", CommandCategory.ONLINE, "Find playable versions for a selected recording",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("revision", "track-number"))),
    _spec("home.play", "home play", CommandCategory.ONLINE, "Play the selected version", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("revision", "version-number"))),
    _spec("home.queue", "home queue", CommandCategory.ONLINE, "Append the selected version to the queue", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("revision", "version-number"))),
    _spec("home.cancel", "home cancel", CommandCategory.ONLINE, "Close the current version selection", risk=CommandRisk.STATE_CHANGING),
    _spec("home.enable", "home enable", CommandCategory.SETTINGS, "Show the homepage on startup", risk=CommandRisk.STATE_CHANGING),
    _spec("home.disable", "home disable", CommandCategory.SETTINGS, "Do not show the homepage on startup", risk=CommandRisk.STATE_CHANGING),
    _spec("home.online-enable", "home online enable", CommandCategory.SETTINGS, "Allow online homepage discovery", risk=CommandRisk.EXTERNAL_ACTION),
    _spec("home.online-disable", "home online disable", CommandCategory.SETTINGS, "Disable online homepage discovery", risk=CommandRisk.STATE_CHANGING),
    _spec("home.refresh", "home refresh", CommandCategory.ONLINE, "Refresh opted-in homepage discoveries", risk=CommandRisk.EXTERNAL_ACTION, availability=("homepage-online-enabled",)),
    _spec("thumb", "thumb", CommandCategory.SETTINGS, "Show current artwork status", forms=_forms("status")),
    _spec("thumb.enable", "thumb enable", CommandCategory.SETTINGS, "Enable automatic online artwork", risk=CommandRisk.EXTERNAL_ACTION),
    _spec("thumb.disable", "thumb disable", CommandCategory.SETTINGS, "Disable automatic online artwork", risk=CommandRisk.STATE_CHANGING),
    _spec("thumb.show", "thumb show", CommandCategory.SETTINGS, "Display current media artwork", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(flags=("--fetch",)), availability=("current-media",)),
    _spec("playback.play", "play", CommandCategory.PLAYBACK, "Play an indexed item", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("library-index",))),
    _spec("forward", "forward", CommandCategory.PLAYBACK, "Show named media routing commands", forms=_forms("help")),
    _spec("forward.bind", "forward bind", CommandCategory.PLAYBACK, "Bind a route to an indexed or YouTube recording",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("name", "library-index-or-url"))),
    _spec("forward.unbind", "forward unbind", CommandCategory.PLAYBACK, "Remove a route's destination binding",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("name",))),
    _spec("forward.add", "forward add", CommandCategory.PLAYBACK, "Add a forwarding edge",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("from", "to"))),
    _spec("forward.remove", "forward remove", CommandCategory.PLAYBACK, "Remove a forwarding edge",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("from", "to"))),
    _spec("forward.resolve", "forward resolve", CommandCategory.PLAYBACK, "Explain the shortest path to a bound destination",
          forms=_forms(arguments=("name",))),
    _spec("forward.viewgraph", "forward viewgraph", CommandCategory.PLAYBACK, "Show forwarding rules as text or a diagram",
          forms=_forms(arguments=("name",), flags=("--visual",))),
    _spec("forward.play", "forward play", CommandCategory.PLAYBACK, "Play the destination of a named request",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("name",))),
    _spec("playback.pause", "pause", CommandCategory.PLAYBACK, "Pause playback", risk=CommandRisk.STATE_CHANGING, availability=("current-media",)),
    _spec("playback.stop", "stop", CommandCategory.PLAYBACK, "Stop playback", risk=CommandRisk.STATE_CHANGING, availability=("current-media",)),
    _spec("playback.next", "next", CommandCategory.PLAYBACK, "Preview ahead; optionally choose a collection without changing the active scope", forms=_forms("library", "queue", "favorites", "playlist", "results", arguments=("positive-count", "collection"), flags=("--in",))),
    _spec("playback.previous", "prev", CommandCategory.PLAYBACK, "Preview behind; optionally choose a collection without changing the active scope", forms=_forms("library", "queue", "favorites", "playlist", "results", arguments=("positive-count", "collection"), flags=("--in",))),
    _spec("playback.next-immediate", ".next", CommandCategory.PLAYBACK, "Advance and play within the current or explicitly chosen collection", risk=CommandRisk.STATE_CHANGING, forms=_forms("library", "queue", "favorites", "playlist", "results", arguments=("positive-count", "collection"), flags=("--in",))),
    _spec("playback.previous-immediate", ".prev", CommandCategory.PLAYBACK, "Return and play within the current or explicitly chosen collection", risk=CommandRisk.STATE_CHANGING, forms=_forms("library", "queue", "favorites", "playlist", "results", arguments=("positive-count", "collection"), flags=("--in",))),
    _spec("playback.mute", "m", CommandCategory.PLAYBACK, "Toggle mute", risk=CommandRisk.STATE_CHANGING),
    _spec("playback.volume", "volume", CommandCategory.PLAYBACK, "Set playback volume up to 100% or confirm up to 200% at the standalone host prompt", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("volume",))),
    _spec("playback.autonext", "autonext", CommandCategory.PLAYBACK, "Configure automatic advance", risk=CommandRisk.STATE_CHANGING, forms=_forms("on", "off", "status")),
    _spec("catalog.play", "catalog play", CommandCategory.PLAYBACK, "Play a private Mariana catalog edition",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("recording-id/edition-id",))),
    _spec("playback.random", "rand", CommandCategory.PLAYBACK, "Select random indexed media", risk=CommandRisk.STATE_CHANGING),
    _spec("playback.random-detail", "rand*", CommandCategory.PLAYBACK, "Inspect random indexed media"),
    _spec("playback.random-immediate", ".rand", CommandCategory.PLAYBACK, "Play random indexed media", risk=CommandRisk.STATE_CHANGING),
    _spec("playback.random-source", "/rand", CommandCategory.PLAYBACK, "Play random source media", risk=CommandRisk.STATE_CHANGING),
    _spec("playback.random-index", "=rand", CommandCategory.PLAYBACK, "Return a random library index"),
    _spec("speed", "speed", CommandCategory.SEEK_FADE, "Change pitch-preserving speed for this occurrence", risk=CommandRisk.STATE_CHANGING, forms=_forms("status", arguments=("rate",)), availability=("finite-media",)),
    _spec("seek", "seek", CommandCategory.SEEK_FADE, "Seek within finite media", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("seek-target",)), availability=("finite-media",)),
    _spec("fade", "fade", CommandCategory.SEEK_FADE, "Fade playback volume", risk=CommandRisk.STATE_CHANGING, forms=_forms("in", "out", "to", "from")),
    _spec("queue", "queue", CommandCategory.QUEUE, "Inspect or change the playback queue; next/previous accept 1-100 steps per command", risk=CommandRisk.STATE_CHANGING, forms=_forms("list", "tree", "add", "insert", "remove", "move", "jump", "next", "previous", "order", "repeat", "reset", "ys", "youtube")),
    _spec("queue.clear", "queue clear", CommandCategory.QUEUE, "Confirm and clear the playback queue", risk=CommandRisk.STATE_CHANGING, forms=_forms(flags=("--yes",))),
    _spec("queue.youtube", "queue ys", CommandCategory.QUEUE, "Queue an online search result", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("free-text",))),
    _spec("search.find", "find", CommandCategory.ONLINE, "Find tracks in index order, use --sort to reorder, or list sources with --in catalogue",
          forms=_forms(arguments=("free-text or regex",), flags=("--in", "--regex", "--re", "--fuzzy", "--exact", "--sort", "--order", "--asc", "--desc"))),
    _spec("search.raw", "rfind", CommandCategory.ONLINE, "Search terms and keep trailing numbers literal",
          forms=_forms(arguments=("free-text or regex",), flags=("--in", "--regex", "--re", "--fuzzy", "--exact", "--sort", "--order", "--asc", "--desc"))),
    _spec("search.loose", "lfind", CommandCategory.ONLINE, "Search a collection loosely",
          forms=_forms(arguments=("free-text or regex",), flags=("--in", "--regex", "--re", "--fuzzy", "--exact", "--sort", "--order", "--asc", "--desc"))),
    _spec("youtube.search", "/ys", CommandCategory.ONLINE, "Search and play YouTube media", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("free-text",))),
    _spec("youtube.link", "/yl", CommandCategory.ONLINE, "Play a YouTube link", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("url",))),
    _spec("media.link", "/ml", CommandCategory.ONLINE, "Play an extractor-supported link", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("url",))),
    _spec("extractor", "extractor", CommandCategory.ONLINE, "Inspect the installed yt-dlp registry without connecting",
          forms=_forms("list", "match", "help")),
    _spec("extractor.list", "extractor list", CommandCategory.ONLINE, "Browse installed extractor names",
          forms=_forms(arguments=("query",), flags=("--page",))),
    _spec("extractor.match", "extractor match", CommandCategory.ONLINE, "Identify a media page's dedicated extractor offline",
          forms=_forms(arguments=("url",))),
    _spec(
        "librivox",
        "librivox",
        CommandCategory.ONLINE,
        "Browse the official public-domain audiobook catalog",
        forms=_forms("status", "help"),
    ),
    _spec("archivebook", "archivebook", CommandCategory.ONLINE, "Browse Internet Archive audiobooks",
          forms=_forms("search", "chapters", "play", "queue", "help")),
    _spec("archivebook.search", "archivebook search", CommandCategory.ONLINE, "Search public-domain-labelled audiobook titles",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("title",), flags=("--page",))),
    _spec("archivebook.chapters", "archivebook chapters", CommandCategory.ONLINE, "List an item's public MP3 tracks",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("identifier", "page"))),
    _spec("archivebook.play", "archivebook play", CommandCategory.ONLINE, "Play an Internet Archive audiobook track",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("identifier", "track"))),
    _spec("archivebook.queue", "archivebook queue", CommandCategory.QUEUE, "Queue an Internet Archive audiobook track",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("identifier", "track"))),
    _spec("podbean", "podbean", CommandCategory.ONLINE, "Find, follow, browse and play public Podbean shows", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("search", "open", "episodes", "play", "queue", "follow", "list", "unfollow", "help", "vendors")),
    _spec("librivox.search", "librivox search", CommandCategory.ONLINE, "Search LibriVox audiobook titles", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("title",), flags=("--limit", "--offset"))),
    _spec("librivox.author", "librivox author", CommandCategory.ONLINE, "Find LibriVox audiobooks by author surname", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("surname",), flags=("--limit", "--offset"))),
    _spec("librivox.genre", "librivox genre", CommandCategory.ONLINE, "Find LibriVox audiobooks by genre", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("genre",), flags=("--limit", "--offset"))),
    _spec("librivox.recent", "librivox recent", CommandCategory.ONLINE, "List recently added LibriVox audiobooks", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("days",), flags=("--limit", "--offset"))),
    _spec("librivox.show", "librivox show", CommandCategory.ONLINE, "Inspect full LibriVox project metadata", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("result-or-id",))),
    _spec("librivox.chapters", "librivox chapters", CommandCategory.ONLINE, "List audiobook sections and volunteer readers", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("result-or-id",))),
    _spec("librivox.play", "librivox play", CommandCategory.ONLINE, "Play a LibriVox chapter with persistent book navigation", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("result-or-id", "chapter"))),
    _spec("librivox.current", "librivox current", CommandCategory.PLAYBACK, "Show the current audiobook and chapter position", availability=("current-media",)),
    _spec("librivox.goto", "librivox goto", CommandCategory.PLAYBACK, "Play a numbered chapter in the current LibriVox audiobook", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("chapter",)), availability=("current-media",)),
    _spec("librivox.next", "librivox next", CommandCategory.PLAYBACK, "Move forward within the current LibriVox audiobook", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("count",)), availability=("current-media",)),
    _spec("librivox.previous", "librivox previous", CommandCategory.PLAYBACK, "Move backward within the current LibriVox audiobook", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("count",)), availability=("current-media",)),
    _spec("librivox.first", "librivox first", CommandCategory.PLAYBACK, "Play the first chapter in the current LibriVox audiobook", risk=CommandRisk.STATE_CHANGING, availability=("current-media",)),
    _spec("librivox.last", "librivox last", CommandCategory.PLAYBACK, "Play the final chapter in the current LibriVox audiobook", risk=CommandRisk.STATE_CHANGING, availability=("current-media",)),
    _spec("librivox.restart", "librivox restart", CommandCategory.PLAYBACK, "Restart the current LibriVox chapter", risk=CommandRisk.STATE_CHANGING, availability=("current-media",)),
    _spec("librivox.resume", "librivox resume", CommandCategory.PLAYBACK, "Resume the selected persistent LibriVox chapter", risk=CommandRisk.STATE_CHANGING, availability=("current-media",)),
    _spec("librivox.queue", "librivox queue", CommandCategory.QUEUE, "Queue one section or a complete LibriVox audiobook", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("result-or-id", "chapter-or-all"))),
    _spec("librivox.download", "librivox download", CommandCategory.DOWNLOADS, "Confirm and download LibriVox audiobook sections", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("result-or-id", "chapter-or-all"), flags=("--format", "--to", "--yes"))),
    _spec("librivox.rss", "librivox rss", CommandCategory.ONLINE, "Open an audiobook's official LibriVox RSS feed", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("result-or-id",))),
    _spec("librivox.open", "librivox open", CommandCategory.ONLINE, "Open an official catalog, text, archive, ZIP, or RSS link", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("result-or-id", "link-kind"))),
    _spec(
        "reddit.retired",
        "/rs",
        CommandCategory.ONLINE,
        "Show retired Reddit command guidance",
        suggest=False,
    ),
    _spec("download.help", "download", CommandCategory.DOWNLOADS, "Show the supported video, audio and media-link download commands"),
    _spec("download.video", "download-yv", CommandCategory.DOWNLOADS, "Download video media", risk=CommandRisk.EXTERNAL_ACTION),
    _spec("download.audio", "download-ya", CommandCategory.DOWNLOADS, "Download audio media", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("status")),
    _spec(
        "download.default",
        "dl",
        CommandCategory.DOWNLOADS,
        "Confirm and download active or most-recent finite online media",
        risk=CommandRisk.EXTERNAL_ACTION,
        forms=_forms(flags=("--yes",)),
    ),
    _spec("download.media-link", "download-ml", CommandCategory.DOWNLOADS, "Download extractor-supported media", risk=CommandRisk.EXTERNAL_ACTION),
    _spec("library", "library", CommandCategory.LIBRARY, "Inspect indexed media",
          forms=_forms("roots", "status", "info", "jobs", "verify")),
    _spec("library.scan", "library scan", CommandCategory.LIBRARY, "Scan configured library roots", risk=CommandRisk.STATE_CHANGING),
    _spec("library.clean-missing", "library clean --missing", CommandCategory.LIBRARY, "Confirm removal of missing catalog records", risk=CommandRisk.DESTRUCTIVE, forms=_forms(flags=("--yes",))),
    _spec("library.reload", "reload", CommandCategory.LIBRARY, "Reload indexed media", risk=CommandRisk.STATE_CHANGING),
    _spec("library.rename", "rename", CommandCategory.LIBRARY, "Preview or apply a safe media rename", risk=CommandRisk.DESTRUCTIVE, forms=_forms("short")),
    _spec("rating", "rating", CommandCategory.FAVORITES, "Inspect or set a zero-to-five media rating", risk=CommandRisk.STATE_CHANGING, forms=_forms("current", "clear", "show")),
    _spec("rating.play", ".rating", CommandCategory.FAVORITES, "Play one entry from the rated-media list", risk=CommandRisk.STATE_CHANGING),
    _spec("ratings", "ratings", CommandCategory.FAVORITES, "List positively rated media"),
    _spec("favorite", "fav", CommandCategory.FAVORITES, "Save, inspect, or navigate favourite hearts independently of ratings", risk=CommandRisk.STATE_CHANGING, forms=_forms("current", "list", "next", "prev", "previous")),
    _spec("favorites", "favs", CommandCategory.FAVORITES, "List saved favourites, including unrated media", forms=_forms("list")),
    _spec("block", "block", CommandCategory.FAVORITES, "Block media from playback", risk=CommandRisk.STATE_CHANGING, forms=_forms("current")),
    _spec("unblock", "unblock", CommandCategory.FAVORITES, "Restore media playability", risk=CommandRisk.STATE_CHANGING),
    _spec("blocked", "blocked", CommandCategory.FAVORITES, "List blocked media", forms=_forms("list")),
    _spec(
        "region", "region", CommandCategory.FAVORITES,
        "Set only start: region current start <time>; only end: region current end <time>. "
        "Use a library index instead of current for another track; help region shows all forms.",
        risk=CommandRisk.STATE_CHANGING,
        forms=(
            CommandForm(argument_kinds=("current-or-library-index", "start-time", "end-time")),
            CommandForm(tokens=("current", "start"), argument_kinds=("time",)),
            CommandForm(tokens=("current", "end"), argument_kinds=("time",)),
            CommandForm(tokens=("help",)),
            *(CommandForm(tokens=(operation,), argument_kinds=("current-or-library-index",))
              for operation in ("show", "clear", "clear-start", "clear-end")),
        ),
    ),
    _spec("regions", "regions", CommandCategory.FAVORITES, "List preferred playback bounds"),
    _spec("playlist", "playlist", CommandCategory.PLAYLISTS, "Inspect or change playlists", risk=CommandRisk.STATE_CHANGING, forms=_forms("list", "create", "show", "add", "remove", "move", "order", "play", "next", "prev", "previous", "queue", "import")),
    _spec("playlist.history", "playlist history", CommandCategory.PLAYLISTS, "List current and retained playlist revisions", forms=_forms(arguments=("playlist-name",))),
    _spec("playlist.restore", "playlist restore", CommandCategory.PLAYLISTS, "Restore a retained tree as a new revision after confirmation", risk=CommandRisk.DESTRUCTIVE, forms=_forms(arguments=("playlist-name", "revision"), flags=("--yes",))),
    _spec(
        "collection.transfer-copy",
        "transfer copy",
        CommandCategory.PLAYLISTS,
        "Copy one or more ordered selections between playlists and favourites",
        risk=CommandRisk.STATE_CHANGING,
        forms=_forms(
            arguments=("to collection", "from collection", "items 1,2,6|3-5|all"),
            flags=("--dry-run",),
        ),
    ),
    _spec(
        "collection.transfer-move",
        "transfer move",
        CommandCategory.PLAYLISTS,
        "Atomically move ordered selections between playlists and favourites",
        risk=CommandRisk.DESTRUCTIVE,
        forms=_forms(
            arguments=("to collection", "from collection", "items 1,2,6|3-5|all"),
            flags=("--dry-run", "--yes"),
        ),
    ),
    _spec("playlist.export", "playlist export", CommandCategory.PLAYLISTS, "Export a playlist with bound overwrite approval", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("playlist-name", "output-path"), flags=("--yes",))),
    _spec("playlist.delete", "playlist delete", CommandCategory.PLAYLISTS, "Confirm deletion of a bound playlist revision", risk=CommandRisk.DESTRUCTIVE, forms=_forms(arguments=("playlist-name",), flags=("--yes",))),
    _spec("playlist.clear", "playlist clear", CommandCategory.PLAYLISTS, "Confirm clearing of a bound playlist revision", risk=CommandRisk.DESTRUCTIVE, forms=_forms(arguments=("playlist-name",), flags=("--yes",))),
    _spec("album", "album", CommandCategory.PLAYLISTS, "Search or inspect albums", forms=_forms("search", "show", "tracks", "play", "queue", "save")),
    _spec("soundbank", "soundbank", CommandCategory.COMPOSITION, "Browse and audition wavetables and studio samples",
          risk=CommandRisk.STATE_CHANGING, forms=_forms("list", "help", "play", "export", "export-all")),
    _spec("soundbank.sample", "soundbank sample", CommandCategory.COMPOSITION,
          "Catalog, audition and transfer local studio samples",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("help", "add", "list", "play", "export", "import")),
    _spec("fx", "fx", CommandCategory.COMPOSITION, "Shape pitch, tune vocals and apply effects in the local monitor",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("help", "status", "meters", "presets", "preset", "controls", "add", "set",
                       "tune", "move", "bypass", "remove", "save", "load", "mic", "off", "tempo", "plugin", "plugins", "pulse",
                       "duplicate", "replace", "label", "undo", "racks", "inspect", "create", "update", "rename", "copy", "delete", "restore")),
    _spec("dj", "dj", CommandCategory.COMPOSITION, "Mix two local decks, cue and loop audio, record or share the stereo master",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("status", "load", "play", "pause", "stop", "seek", "cue", "loop",
                                                       "gain", "rate", "crossfade", "record", "export", "share", "mixxx", "close")),
    _spec("live", "live", CommandCategory.PAIRED_DESKTOPS, "Host an anonymous listen-only room from this terminal",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("help", "status", "local", "start", "stop", "info", "fx", flags=("--info", "--private"))),
    _spec("duck", "duck", CommandCategory.PLAYBACK, "Lower local playback while an input is in use",
          risk=CommandRisk.STATE_CHANGING, forms=_forms("help", "on", "off", "status")),
    _spec("explore", "explore", CommandCategory.ONLINE, "Find artists, releases, editions and recordings",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("help", "search", "local", "apple", "artist", "open", "back", "next")),
    _spec("clip", "clip", CommandCategory.COMPOSITION, "Select, export and share part of the loaded recording",
          risk=CommandRisk.EXTERNAL_ACTION, forms=(
              *_forms("help", "status", "clear", "link", "social", "last", "save", "snap"), *_forms("start", "end", arguments=("time",)),
              *_forms("range", arguments=("start", "end")), *_forms("export", arguments=("filename",), flags=("--format",)),
              *_forms("share", flags=("--format",)))),
    _spec(
        "tone", "tone", CommandCategory.COMPOSITION,
        "Play tones, harmonies, sweeps, stored scores, live keys and synthesized effects",
        risk=CommandRisk.STATE_CHANGING,
        forms=_forms("help", "sine", "triangle", "square", "sawtooth", "harmony", "sweep",
                     "procedure", "voices", "synth", "sfx", "keys",
                     arguments=("frequency-hz",), flags=("--seconds", "--level", "--wave", "--curve", "--chord")),
    ),
    _spec(
        "strudel",
        "strudel",
        CommandCategory.COMPOSITION,
        "Open the local Strudel pattern studio",
    ),
    _spec("strudel.open", "strudel open", CommandCategory.COMPOSITION, "Open the local Strudel pattern studio"),
    _spec("strudel.list", "strudel list", CommandCategory.COMPOSITION, "List saved local pattern projects"),
    _spec("strudel.new", "strudel new", CommandCategory.COMPOSITION, "Create a starter pattern project", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("project-name",))),
    _spec("strudel.show", "strudel show", CommandCategory.COMPOSITION, "Show one saved project's source and revision", forms=_forms(arguments=("project-name-or-id",))),
    _spec("strudel.export", "strudel export", CommandCategory.COMPOSITION, "Export the project source into a new UTF-8 file",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("project-name-or-id", "new-file"))),
    _spec("strudel.import", "strudel import", CommandCategory.COMPOSITION, "Save edited source to a project at the specified revision",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("project-name-or-id", "revision", "file", "optional-preview-seconds"))),
    _spec("strudel.render", "strudel render", CommandCategory.COMPOSITION, "Render an offline synth pattern to a new WAV file",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("project-name-or-id", "new-wav-file"))),
    _spec("strudel.play", "strudel play", CommandCategory.COMPOSITION, "Render and play one saved project preview", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("project-name-or-id",))),
    _spec("strudel.delete", "strudel delete", CommandCategory.COMPOSITION, "Confirm deletion of one saved project", risk=CommandRisk.DESTRUCTIVE, forms=_forms(arguments=("project-name-or-id",), flags=("--yes",))),
    _spec("tag", "tag", CommandCategory.LIBRARY, "List durable media tags; tag help explains targets and search", forms=_forms("help", "list", "show", "find")),
    _spec("tag.create", "tag create", CommandCategory.LIBRARY, "Create a tag without changing media files", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("tag-name",), flags=("--description",))),
    _spec("tag.attach", "tag attach", CommandCategory.LIBRARY, "Attach tags to current media or a stable library selection", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("current-or-library-index", "tag-name"))),
    _spec("tag.detach", "tag detach", CommandCategory.LIBRARY, "Remove tag assignments without deleting definitions", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("current-or-library-index", "tag-name"))),
    _spec("tag.rename", "tag rename", CommandCategory.LIBRARY, "Rename a tag while preserving assignments", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("tag-name", "new-name"))),
    _spec("tag.delete", "tag delete", CommandCategory.LIBRARY, "Delete a tag; attached tags require confirmation", risk=CommandRisk.DESTRUCTIVE, forms=_forms(arguments=("tag-name",), flags=("--yes",))),
    _spec("tag.find", "tag find", CommandCategory.LIBRARY, "Search all, any, or excluded tags and reusable groups", forms=_forms(flags=("--all", "--any", "--not", "--group", "--source", "--limit"))),
    _spec("tag.play", "tag play", CommandCategory.LIBRARY, "Play an explicitly selected bound tag result", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("tag-result-number",))),
    _spec("tag.queue", "tag queue", CommandCategory.LIBRARY, "Append an explicitly selected tag result to the queue", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("tag-result-number",))),
    _spec("tag.group", "tag group", CommandCategory.LIBRARY, "Manage reusable tag groups", risk=CommandRisk.STATE_CHANGING, forms=_forms("create", "list", "show", "rename", "delete", "add", "remove")),
    _spec("speech", "speech", CommandCategory.COMPOSITION, "Record the microphone, follow offline speech captions, export and share a take",
          risk=CommandRisk.EXTERNAL_ACTION,
          forms=_forms("help", "record", "start", "speaker", "status", "live", "text", "stop", "export", "share",
                       "actions", "models", "preview", "suggest", "canary", "whisper", "review", "confirm", "cancel", "listen")),
    _spec("karaoke", "karaoke", CommandCategory.LYRICS, "Sing word-timed lyrics with multiple performers and a whole-recording confidence gate", risk=CommandRisk.STATE_CHANGING,
          forms=_forms("status", "demo", "start", "stop", "current", "singers", "part", "import", "export", "compare", "previous", "next", "clear", "vocals", "invite", "open", "accept")),
    _spec("lyrics", "lyrics", CommandCategory.LYRICS, "Show current lyrics"),
    _spec("lyrics.search", "lyrics search", CommandCategory.LYRICS, "Search LRCLIB by song title and optional artist",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("song-title",), flags=("--artist",))),
    _spec("lyrics.pick", "lyrics pick", CommandCategory.LYRICS, "Choose a recording from lyrics status",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("result-number",))),
    _spec("lyrics.status", "lyrics status", CommandCategory.LYRICS, "Show lyric text or numbered matches"),
    _spec("lyrics.voices", "lyrics voices", CommandCategory.LYRICS, "Read vocalist-labelled lyrics or import a TTML verse sheet", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("optional-ttml-path",))),
    _spec("lyrics.edit", "lyrics edit", CommandCategory.LYRICS, "Create or open an adjacent lyrics sidecar safely", risk=CommandRisk.STATE_CHANGING, forms=_forms(flags=("--yes",))),
    _spec("session", "session", CommandCategory.PLAYBACK, "Inspect local session recording/replay status", forms=_forms("status", "list")),
    _spec("session.record", "session record", CommandCategory.PLAYBACK, "Record structured listening intent locally", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("recipe-name",))),
    _spec("session.stop", "session stop", CommandCategory.PLAYBACK, "Seal a recording or stop active recipe replay", risk=CommandRisk.STATE_CHANGING),
    _spec("session.inspect", "session inspect", CommandCategory.PLAYBACK, "Inspect a validated recipe without executing it", forms=_forms(arguments=("recipe-name",))),
    _spec("session.play", "session play", CommandCategory.PLAYBACK, "Replay verified sources after confirming queue replacement", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("recipe-name",), flags=("--yes",))),
    _spec("session.seek", "session seek", CommandCategory.PLAYBACK, "Restore effective state at a recipe-relative time", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("time",))),
    _spec("jam", "jam", CommandCategory.ONLINE, "Host or join a private Matrix listening room and share playback cues", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("help", "login", "logout", "status", "rooms", "invites", "create", "invite", "join", "leave", "members", "suggest", "cue", "send", "current", "apply", "sync", "timeline")),
    _spec("fanroom", "fanroom", CommandCategory.ONLINE, "Use a chosen Matrix homeserver for artist-room conversations", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("help", "status", "login", "forget", "rooms", "join", "leave", "read", "wait", "post", "reply", "react", "thread", "thread-post", "poll", "poll-show", "vote", "poll-end", "report")),
    _spec("room", "room", CommandCategory.PAIRED_DESKTOPS, "Inspect cached companion status; no listener starts", forms=_forms("status", "help")),
    _spec("room.host", "room host", CommandCategory.PAIRED_DESKTOPS, "Start read-only TLS on an explicit private IPv4 interface for this run", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("private-ipv4", "optional-port"))),
    _spec("room.stop", "room stop", CommandCategory.PAIRED_DESKTOPS, "Stop the local listener and expire pending invitations", risk=CommandRisk.STATE_CHANGING),
    _spec("room.invite", "room invite", CommandCategory.PAIRED_DESKTOPS, "Save a five-minute single-use invitation to a new file", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("new-invitation-file",))),
    _spec("room.requests", "room requests", CommandCategory.PAIRED_DESKTOPS, "Inspect pending devices and verification proofs"),
    _spec("room.approve", "room approve", CommandCategory.PAIRED_DESKTOPS, "Approve status access after independently comparing the device proof", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("request-id", "device-proof"))),
    _spec("room.reject", "room reject", CommandCategory.PAIRED_DESKTOPS, "Reject one pending device", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("request-id",))),
    _spec("room.devices", "room devices", CommandCategory.PAIRED_DESKTOPS, "List trusted devices and their read-only permission"),
    _spec("room.revoke", "room revoke", CommandCategory.PAIRED_DESKTOPS, "Revoke one device's subsequent access", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("device-id",))),
    _spec("room.connect", "room connect", CommandCategory.PAIRED_DESKTOPS, "Request pairing after independently verifying the host fingerprint", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("invitation-file", "server-fingerprint", "optional-device-name"))),
    _spec("room.poll", "room poll", CommandCategory.PAIRED_DESKTOPS, "Check whether the host approved this device", risk=CommandRisk.EXTERNAL_ACTION),
    _spec("room.now", "room now", CommandCategory.PAIRED_DESKTOPS, "Fetch the paired host's sanitized playback status", risk=CommandRisk.EXTERNAL_ACTION),
    _spec("room.cancel", "room cancel", CommandCategory.PAIRED_DESKTOPS, "Cancel this device's pending pairing attempt", risk=CommandRisk.STATE_CHANGING),
    _spec("room.disconnect", "room disconnect", CommandCategory.PAIRED_DESKTOPS, "Forget this device's outgoing companion connection", risk=CommandRisk.STATE_CHANGING),
    _spec("radio", "radio", CommandCategory.RADIO, "Search, play, or inspect radio", risk=CommandRisk.STATE_CHANGING, forms=_forms("search", "list", "play", "add", "info", "metadata", "resync", "health", "leveling")),
    _spec("schedule", "schedule", CommandCategory.LIBRARY, "Refresh discovery mixes and Home on this computer",
          risk=CommandRisk.STATE_CHANGING, forms=_forms("help", "status", "on", "off", "run")),
    _spec("recommend", "recommend", CommandCategory.LIBRARY, "Show personal mixes or recommend music",
          risk=CommandRisk.STATE_CHANGING,
          forms=_forms("list", "show", "related", "daily", "weekly", "trending", "train", "autofill")),
    _spec("station", "station", CommandCategory.RADIO, "Control recommendation stations", risk=CommandRisk.STATE_CHANGING, forms=_forms("start", "stop", "pause", "resume", "status", "next")),
    _spec("discord", "discord", CommandCategory.DISCORD, "Configure Discord Rich Presence", risk=CommandRisk.STATE_CHANGING, forms=_forms("presence")),
    _spec("web.services", "web services", CommandCategory.SETTINGS,
          "Inspect or restrict service access at the paired host prompt",
          risk=CommandRisk.STATE_CHANGING, forms=_forms("allow", "deny", arguments=("service-or-all",))),
    _spec("web.session", "web session", CommandCategory.PLAYBACK,
          "Pair Console or Flow locally or use --public for host-approved devices",
          risk=CommandRisk.EXTERNAL_ACTION,
          forms=tuple(CommandForm(tokens, flags=("--trust", "--share-output", "--public"))
                      for tokens in ((), ("console",), ("flow",)))),
    _spec("web.devices", "web devices", CommandCategory.PLAYBACK, "List remote requests and device permissions"),
    _spec("web.invite", "web invite", CommandCategory.PLAYBACK, "Replace the private invitation and pending requests",
          risk=CommandRisk.EXTERNAL_ACTION),
    _spec("web.approve", "web approve", CommandCategory.PLAYBACK, "Approve a browser code with selected permissions",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("code", "permissions"))),
    _spec("web.permissions", "web permissions", CommandCategory.PLAYBACK, "Replace permissions for a remote browser",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("device", "permissions"))),
    _spec("web.revoke", "web revoke", CommandCategory.PLAYBACK, "Withdraw access for a browser",
          risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("device",))),
    _spec("web.close", "web close", CommandCategory.PLAYBACK, "End the current browser session",
          risk=CommandRisk.STATE_CHANGING),
    _spec("tui", "tui", CommandCategory.PLAYBACK, "Open the full terminal workspace, browse media and run any player command", risk=CommandRisk.STATE_CHANGING),
    _spec("theme", "theme", CommandCategory.SETTINGS, "Select or customize a player palette", risk=CommandRisk.STATE_CHANGING, forms=_forms("list", "current", "colors", "color", "reset", "aurora", "windows", "kitty", "gruvbox", "winamp", "napster", "dracula", "vampire", "vamp", "redblood")),
    _spec("banner", "banner", CommandCategory.SETTINGS, "Inspect occasion-aware startup greetings", forms=_forms("status", "show", "help", "preview")),
    _spec("banner.occasions", "banner occasions", CommandCategory.SETTINGS, "Enable or disable occasion greetings", risk=CommandRisk.STATE_CHANGING, forms=_forms("on", "off")),
    _spec("banner.country", "banner country", CommandCategory.SETTINGS, "Use the operating-system region or an explicit ISO country", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("auto-or-ISO-country",))),
    _spec("banner.country.detect", "banner country detect", CommandCategory.SETTINGS, "Confirm a country-only network lookup", risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(flags=("--yes",))),
    _spec("banner.subdivision", "banner subdivision", CommandCategory.SETTINGS, "Select a regional holiday calendar", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("subdivision-code-or-none",))),
    _spec("desktop", "desktop", CommandCategory.SETTINGS, "Configure desktop behavior", risk=CommandRisk.STATE_CHANGING, forms=_forms("close", "open")),
    _spec("desktop.open", "desktop open", CommandCategory.SETTINGS, "Open a panel in the attached Mariana desktop",
          risk=CommandRisk.STATE_CHANGING, forms=_forms("mini", "queue", "playlists", "albums", "downloads", "sleep", "station")),
    _spec("dj.mixxx.external", "dj mixxx external", CommandCategory.COMPOSITION,
          "Hand off loaded decks to standalone Mixxx and offer setup if missing",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("background", "foreground")),
    _spec("dj.mixxx.bridge", "dj mixxx", CommandCategory.COMPOSITION, "Connect to Mariana Decks or control its decks through a local MIDI port",
          risk=CommandRisk.STATE_CHANGING, forms=_forms("external", "setup", "jobs", "continue", "cancel", "midi", "status", "play", "pause", "cue", "volume", "crossfader", "audio",
                       "live-enable", "load", "receive", "state", "deck", "mixer", "fx", "record")),
    _spec("sleep", "sleep", CommandCategory.SETTINGS, "Configure the sleep timer", risk=CommandRisk.STATE_CHANGING, forms=_forms("status", "cancel")),
    _spec("media", "media", CommandCategory.DIAGNOSTICS, "Inspect current or indexed media",
          forms=_forms("info", "probe", "fingerprint", "identify", "local-match", "stream-url", "video-cache")),
    _spec("media.album", "media album", CommandCategory.DIAGNOSTICS,
          "Find and cache a verified album for the current YouTube recording",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("current")),
    _spec("media.identify", "media identify", CommandCategory.DIAGNOSTICS, "Look up a recording by audio fingerprint",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("current-or-library-index",), flags=("--candidates",))),
    _spec("media.identify.key", "media identify key", CommandCategory.DIAGNOSTICS,
          "Enter an AcoustID application key in the native terminal", risk=CommandRisk.STATE_CHANGING),
    _spec("media.advisory", "media advisory", CommandCategory.DIAGNOSTICS, "Read declared content advisories and your own labels",
          forms=_forms(arguments=("current-or-library-index",))),
    _spec("media.advisory.set", "media advisory set", CommandCategory.LIBRARY, "Set or clear your own label for a recording",
          risk=CommandRisk.STATE_CHANGING, forms=_forms("explicit", "nsfw")),
    _spec("tools", "tools", CommandCategory.DIAGNOSTICS, "Inspect managed tools", forms=_forms("status")),
    _spec("remove", "rm", CommandCategory.DESTRUCTIVE, "Move indexed media to trash", risk=CommandRisk.DESTRUCTIVE, forms=_forms(arguments=("library-index",), flags=("--yes",))),
    _spec("delete-alias", "del", CommandCategory.DESTRUCTIVE, "Move indexed media to trash", risk=CommandRisk.DESTRUCTIVE, forms=_forms(arguments=("library-index",), flags=("--yes",))),
    _spec("exit", "exit", CommandCategory.DESTRUCTIVE, "Exit Mariana", risk=CommandRisk.STATE_CHANGING, forms=_forms(flags=("--yes",))),
    _spec("streams", "streams", CommandCategory.PLAYBACK, "Show time per stream, listener XP or artists",
          forms=_forms("xp", "artists", arguments=("current-or-library-number",))),
    _spec("streams.export-xp", "streams export-xp", CommandCategory.PLAYBACK, "Save a local artist totals snapshot",
          risk=CommandRisk.STATE_CHANGING),
    _spec("streams.global", "streams global", CommandCategory.PLAYBACK, "Read shared artist XP",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms(arguments=("artist-uuid",))),
    _spec("streams.withdraw-xp", "streams withdraw-xp", CommandCategory.PLAYBACK, "Withdraw shared artist seconds",
          risk=CommandRisk.DESTRUCTIVE, forms=_forms("confirm")),
    _spec("streams.leaders", "streams leaders", CommandCategory.PLAYBACK, "Read the shared artist chart",
          risk=CommandRisk.EXTERNAL_ACTION),
    _spec("streams.shared-xp", "streams shared-xp", CommandCategory.PLAYBACK, "Read combined listening XP",
          risk=CommandRisk.EXTERNAL_ACTION),
    _spec("streams.preview-plays", "streams preview-plays", CommandCategory.PLAYBACK, "Inspect play sync locally"),
    _spec("streams.share-plays", "streams share-plays", CommandCategory.PLAYBACK, "Sync this host's play history",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("confirm")),
    _spec("streams.share-xp", "streams share-xp", CommandCategory.PLAYBACK, "Share artist seconds from the host",
          risk=CommandRisk.EXTERNAL_ACTION, forms=_forms("confirm")),
    _spec("hotspots", "hotspots", CommandCategory.SETTINGS, "Inspect local personal interaction hotspots", forms=_forms("status", "current")),
    _spec("hotspots.enable", "hotspots enable", CommandCategory.SETTINGS, "Enable local playback-event capture", risk=CommandRisk.STATE_CHANGING),
    _spec("hotspots.disable", "hotspots disable", CommandCategory.SETTINGS, "Disable local playback-event capture", risk=CommandRisk.STATE_CHANGING),
    _spec("hotspots.retention", "hotspots retention", CommandCategory.SETTINGS, "Set local playback-event retention", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("days",))),
    _spec("hotspots.logging", "hotspots logging", CommandCategory.SETTINGS, "Configure optional playback-event log forwarding", risk=CommandRisk.STATE_CHANGING, forms=_forms("on", "off")),
    _spec("hotspots.clear", "hotspots clear", CommandCategory.SETTINGS, "Clear local personal interaction history", risk=CommandRisk.DESTRUCTIVE, forms=_forms(flags=("--yes",))),
    _spec("eq", "eq", CommandCategory.SETTINGS, "Inspect local listening equalizer", forms=_forms("status")),
    _spec("eq.configure", "eq on", CommandCategory.SETTINGS, "Enable local listening equalizer", risk=CommandRisk.STATE_CHANGING),
    _spec("eq.off", "eq off", CommandCategory.SETTINGS, "Bypass local listening equalizer", risk=CommandRisk.STATE_CHANGING),
    _spec("eq.band", "eq band", CommandCategory.SETTINGS, "Set a graphic EQ band", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("frequency", "gain-db"))),
    _spec("eq.preamp", "eq preamp", CommandCategory.SETTINGS, "Set EQ preamp", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("gain-db",))),
    _spec("eq.deesser", "eq deesser", CommandCategory.SETTINGS, "Soften sharp S sounds in podcasts and audiobooks", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("off|gentle|balanced|strong",))),
    _spec("eq.reset", "eq reset", CommandCategory.SETTINGS, "Restore flat EQ without changing bypass", risk=CommandRisk.STATE_CHANGING),
    _spec("eq.preset-list", "eq preset list", CommandCategory.SETTINGS, "List factory and user EQ presets"),
    _spec("eq.preset-apply", "eq preset apply", CommandCategory.SETTINGS, "Apply a tonal preset", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("preset-name",))),
    _spec("eq.preset-save", "eq preset save", CommandCategory.SETTINGS, "Save a new user EQ preset", risk=CommandRisk.STATE_CHANGING, forms=_forms(arguments=("preset-name",))),
    _spec("eq.preset-delete", "eq preset delete", CommandCategory.SETTINGS, "Delete a named user EQ preset", risk=CommandRisk.DESTRUCTIVE, forms=_forms(arguments=("preset-name",))),
    _spec("playback.waveform", "waveform", CommandCategory.PLAYBACK, "Toggle the waveform on the desktop seek bar",
          risk=CommandRisk.STATE_CHANGING, availability=("current-media",)),
    _spec("playback.loop", "loop", CommandCategory.PLAYBACK, "Loop current finite media once or indefinitely", risk=CommandRisk.STATE_CHANGING, forms=_forms("status", "once", "infinite", "off", "1", "on", "forever"), availability=("current-media",)),
    _spec("playback.reset", "reset", CommandCategory.PLAYBACK, "Rewind finite media while preserving active play/pause state", risk=CommandRisk.STATE_CHANGING, availability=("finite-media",)),
    _spec("playback.reset-immediate", ".reset", CommandCategory.PLAYBACK, "Rewind finite media and play immediately", risk=CommandRisk.STATE_CHANGING, availability=("finite-media",)),
    _spec("playback.restart-immediate", "..", CommandCategory.PLAYBACK, "Play the current or just-finished track from its preferred start, or zero if unset", risk=CommandRisk.STATE_CHANGING, availability=("finite-media",)),
    _spec("playback.restart", "restart", CommandCategory.PLAYBACK, "Return to the preferred-region start, or absolute zero when no start is set", risk=CommandRisk.STATE_CHANGING, availability=("finite-media",)),
)


_ALLOWED_SCOPES = {"exact", "token", "both"}
_ALLOWED_STATUSES = {"native", "compatibility-only", "retired"}


def validate_command_catalog(catalog: tuple[CommandSpec, ...] = COMMAND_CATALOG) -> None:
    """Reject ambiguous or structurally unsafe command metadata."""
    keys: set[str] = set()
    canonical: set[str] = set()
    aliases: set[str] = set()
    covered_aliases: set[tuple[str, str, str, str]] = set()
    for spec in catalog:
        if not spec.key or spec.key in keys:
            raise ValueError(f"Duplicate command key: {spec.key}")
        keys.add(spec.key)
        normalized = spec.canonical.casefold()
        if not normalized or normalized in canonical:
            raise ValueError(f"Duplicate canonical command: {spec.canonical}")
        canonical.add(normalized)
        if not isinstance(spec.category, CommandCategory):
            raise ValueError(f"Unknown command category: {spec.category}")
        if not isinstance(spec.risk, CommandRisk):
            raise ValueError(f"Unknown command risk: {spec.risk}")
        if not spec.summary or len(spec.summary) > 240 or any(ord(character) < 32 for character in spec.summary):
            raise ValueError(f"Unsafe command summary: {spec.key}")
        structural_values = (
            spec.key,
            spec.canonical,
            *spec.availability,
            *(value for form in spec.forms for value in (*form.tokens, *form.argument_kinds, *form.flags)),
        )
        if any(not value or len(value) > 128 or any(ord(character) < 32 for character in value) for value in structural_values):
            raise ValueError(f"Unsafe command metadata: {spec.key}")
        for alias in spec.aliases:
            normalized_alias = alias.spelling.casefold()
            if (
                not normalized_alias
                or len(alias.spelling) > 128
                or any(ord(character) < 32 for character in alias.spelling)
                or normalized_alias in aliases
                or normalized_alias in canonical
            ):
                raise ValueError(f"Ambiguous command alias: {alias.spelling}")
            if alias.scope not in _ALLOWED_SCOPES or alias.status not in _ALLOWED_STATUSES:
                raise ValueError(f"Invalid command alias metadata: {alias.spelling}")
            aliases.add(normalized_alias)
            covered_aliases.add((alias.spelling, spec.canonical, alias.scope, alias.status))

    expected_aliases = {
        (alias, entry.canonical, entry.scope, entry.status)
        for entry in ALIAS_COMPATIBILITY
        for alias in entry.aliases
    }
    collision = aliases & canonical
    if collision:
        raise ValueError(f"Alias collides with canonical command: {sorted(collision)[0]}")
    if covered_aliases != expected_aliases:
        raise ValueError("Command catalog does not cover the compatibility alias registry")


def serialize_command_catalog(
    *,
    include_compatibility: bool = False,
    typed_prefix: str = "",
) -> tuple[dict[str, Any], ...]:
    """Return deterministic public metadata without handlers or private state."""
    validate_command_catalog()
    prefix = typed_prefix.casefold()
    rows = []
    for spec in sorted(COMMAND_CATALOG, key=lambda item: (item.category.value, item.canonical.casefold(), item.key)):
        if not spec.suggest:
            continue
        visible_aliases = [
            alias.spelling
            for alias in spec.aliases
            if alias.status == "native"
            or (
                alias.status == "compatibility-only"
                and (include_compatibility or bool(prefix and alias.spelling.casefold().startswith(prefix)))
            )
        ]
        rows.append(
            {
                "key": spec.key,
                "canonical": spec.canonical,
                "category": spec.category.value,
                "summary": spec.summary,
                "risk": spec.risk.value,
                "aliases": tuple(visible_aliases),
                "forms": tuple(
                    {
                        "tokens": form.tokens,
                        "argument_kinds": form.argument_kinds,
                        "flags": form.flags,
                    }
                    for form in spec.forms
                ),
                "availability": spec.availability,
            }
        )
    return tuple(rows)


validate_command_catalog()
