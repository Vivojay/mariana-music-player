"""Privacy-preserving occasion greetings for the startup banner."""

from __future__ import annotations

import locale
import os
import re
import sys
import threading
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

COUNTRY_CODE = re.compile(r"^[A-Za-z]{2}$")
_WARMUP_LOCK = threading.Lock()
_CALENDAR_LOCK = threading.RLock()
_warmup_thread: threading.Thread | None = None


def prewarm_occasion_calendars(settings: Mapping[str, object]) -> threading.Thread | None:
    """Overlap offline calendar preparation with remaining application startup.

    This never prints or looks up a location. The normal banner remains the
    authority for today's settings and presentation; completed calendars reuse
    the existing bounded in-memory caches. Only one warmup runs at a time.
    """
    global _warmup_thread
    section = settings.get("banner")
    section = section if isinstance(section, Mapping) else {}
    if not settings.get("visible", True) or not section.get("occasion greetings", True):
        return None
    country_setting = section.get("country", "auto")
    raw_subdivision = section.get("subdivision")
    subdivision = raw_subdivision if isinstance(raw_subdivision, str) else None

    def prepare() -> None:
        # Optional calendar preparation must not change startup availability.
        with suppress(Exception):
            occasion_greeting(country_setting=country_setting, subdivision=subdivision)

    with _WARMUP_LOCK:
        if _warmup_thread is not None and _warmup_thread.is_alive():
            return _warmup_thread
        worker = threading.Thread(target=prepare, name="occasion-calendar", daemon=True)
        _warmup_thread = worker
        try:
            worker.start()
        except (RuntimeError, OSError):
            _warmup_thread = None
            return None
        return worker


@dataclass(frozen=True, slots=True)
class Occasion:
    name: str
    greeting: str
    month: int
    day: int
    countries: frozenset[str] = frozenset()
    duration_days: int = 1
    priority: int = 50
    year: int | None = None
    calendar: str | None = None

    @property
    def international(self) -> bool:
        return not self.countries

    def applies(self, current: date, country: str | None) -> bool:
        active = any(
            date(year, self.month, self.day) <= current
            < date(year, self.month, self.day) + timedelta(days=self.duration_days)
            for year in ([self.year] if self.year is not None else [current.year - 1, current.year])
            if year >= 1
        )
        return active and (self.international or country in self.countries)


INTERNATIONAL_OCCASIONS = (
    Occasion("New Year's Eve", "Counting down together", 12, 31, priority=100),
    Occasion("International Day of Education", "Celebrating lifelong learning", 1, 24),
    Occasion("World Poetry Day", "Celebrating poets and lyricists", 3, 21),
    Occasion("Earth Day", "Celebrating our shared planet", 4, 22),
    Occasion("World Book Day", "Celebrating authors and listeners", 4, 23),
    Occasion("World Environment Day", "Caring for our environment", 6, 5, priority=65),
    Occasion("International Youth Day", "Celebrating young voices", 8, 12),
    Occasion("World Teachers' Day", "Celebrating teachers", 10, 5),
    Occasion("New Year", "Wishing you a joyful year of listening and discovery", 1, 1, priority=100),
    Occasion("World Radio Day", "Celebrating radio's power to connect cultures", 2, 13),
    Occasion("International Women's Day", "Celebrating women shaping music, art, and culture", 3, 8),
    Occasion("International Jazz Day", "Celebrating jazz and its worldwide dialogue", 4, 30),
    Occasion("Pride Month", "Celebrating LGBTQ+ artists, listeners, and communities", 6, 1, duration_days=30),
    Occasion("World Music Day", "Wishing everyone a day filled with music", 6, 21, priority=80),
    Occasion(
        "International Day of the World's Indigenous Peoples",
        "Honouring Indigenous cultures, voices, and music",
        8,
        9,
    ),
    Occasion("International Peace Day", "Wishing for peace through culture and connection", 9, 21),
    Occasion("World Audiovisual Heritage Day", "Celebrating preserved sound and moving-image heritage", 10, 27),
    Occasion("Christmas", "Wishing you a peaceful Christmas", 12, 25, priority=90),
)

COUNTRY_OCCASIONS = (
    Occasion("Republic Day", "Wishing India a happy Republic Day", 1, 26, frozenset({"IN"}), priority=90),
    Occasion("Independence Day", "Wishing India a happy Independence Day", 8, 15, frozenset({"IN"}), priority=90),
    Occasion("Gandhi Jayanti", "Remembering Mahatma Gandhi's legacy of non-violence", 10, 2, frozenset({"IN"})),
    Occasion("Australia Day", "Wishing Australia a thoughtful national day", 1, 26, frozenset({"AU"})),
    Occasion("Canada Day", "Wishing Canada a happy Canada Day", 7, 1, frozenset({"CA"})),
    Occasion("Bastille Day", "Wishing France a happy national day", 7, 14, frozenset({"FR"})),
    Occasion("German Unity Day", "Wishing Germany a happy Unity Day", 10, 3, frozenset({"DE"})),
    Occasion("Independence Day", "Wishing the United States a happy Independence Day", 7, 4, frozenset({"US"})),
    Occasion("Juneteenth", "Honouring freedom, history, and Black culture", 6, 19, frozenset({"US"})),
    Occasion("Mexico Independence Day", "Wishing Mexico a happy Independence Day", 9, 16, frozenset({"MX"})),
    Occasion("Brazil Independence Day", "Wishing Brazil a happy Independence Day", 9, 7, frozenset({"BR"})),
    Occasion("Freedom Day", "Wishing South Africa a meaningful Freedom Day", 4, 27, frozenset({"ZA"})),
    Occasion("Nigeria Independence Day", "Wishing Nigeria a happy Independence Day", 10, 1, frozenset({"NG"})),
    Occasion("Culture Day", "Celebrating culture, arts, and learning in Japan", 11, 3, frozenset({"JP"})),
)


def normalize_country(value: object) -> str | None:
    text = str(value or "").strip()
    if not text or text.casefold() == "auto":
        return None
    if not COUNTRY_CODE.fullmatch(text):
        raise ValueError("Banner country must be 'auto' or a two-letter ISO country code")
    return text.upper()


# Keep quotations short enough for a terminal. See help.md for the source poems.
# All uncredited lines are original invitations to listen.
_QUOTES = {
    "christmas": ("The minstrels played their Christmas tune", "William Wordsworth"),
    "new year's eve": ("Ring out, wild bells, to the wild sky", "Alfred Tennyson"),
    "new year": ("Ring out the old, ring in the new", "Alfred Tennyson"),
}
_LINES = {
    "international day of education": "A question opens a window in the wall.",
    "world poetry day": "A line ends. Its echo has other plans.",
    "earth day": "A blackbird counts the morning in clear notes.",
    "world book day": "A page turns softly. A whole sea moves.",
    "world environment day": "Rain plays every leaf a different way.",
    "international youth day": "The back row has a rhythm of its own.",
    "world teachers' day": "The hand that kept the beat lets go.",
    "world radio day": "A kitchen glows with voices from the coast.",
    "international women's day": "Her name belongs in every line of credit.",
    "international jazz day": "The bass walks home by a different street.",
    "pride month": "Two hands meet in the light of the stage.",
    "world music day": "One open window, and the street sings along.",
    "international day of the world's indigenous peoples": "Listen to the keepers of the oldest songs.",
    "international peace day": "May the loudest sound tonight be rain.",
    "world audiovisual heritage day": "The reel turns. A vanished street comes back.",
    "republic day": "Many tongues, one promise read aloud.",
    "independence day": "Let every voice find room in the square.",
    "gandhi jayanti": "The quiet tread of feet along the coast.",
    "australia day": "Take time to hear the stories of this land.",
    "canada day": "A song crosses the water before the ferry.",
    "bastille day": "The street fills up with dancing shoes.",
    "german unity day": "Two streets meet where the wall once stood.",
    "juneteenth": "Say the names. Let freedom ring in every voice.",
    "mexico independence day": "A bell at midnight, voices in the square.",
    "brazil independence day": "From balcony to street the rhythm travels.",
    "freedom day": "Each voice counts, even the quietest.",
    "nigeria independence day": "A hundred rhythms meet beneath one sky.",
    "culture day": "A brush, a breath, a string set humming.",
    "holi": "The drum begins. The sky forgets its colour.",
    "diwali": "One lamp becomes a street of little stars.",
    "eid al-fitr": "The door swings wide. Another place is set.",
    "eid al-adha": "A table grows each time a plate is shared.",
    "easter": "Daybreak slips a gold thread through the bells.",
    "lunar new year": "A lantern sways. A doorway fills with voices.",
    "thanksgiving": "A chair pulled close, a story told again.",
    "boxing day": "One last bright ribbon trailing down the stairs.",
    "hanukkah": "Another flame joins the window choir.",
    "nowruz": "Green shoots lean towards the morning.",
    "vesak": "A floating lamp, a ripple, then the stars.",
    "good friday": "Leave a little room for silence.",
    "baisakhi": "The wheat bows low. The drums answer.",
    "pongal": "The pot brims over in the morning sun.",
    "onam": "Petal by petal, a welcome at the door.",
    "navratri": "Nine nights turn in a circle of hands.",
    "dussehra": "The last spark climbs into the night.",
    "makar sankranti": "A string hums softly between earth and kite.",
    "labour day": "Let the hands that built the city rest.",
}
_ALIASES = {
    "christmas day": "christmas", "new year's day": "new year", "easter sunday": "easter",
    "deepavali": "diwali", "chinese new year": "lunar new year", "spring festival": "lunar new year",
    "id-ul-fitr": "eid al-fitr", "eid ul-fitr": "eid al-fitr", "eid ul-adha": "eid al-adha",
    "labor day": "labour day", "vaisakhi": "baisakhi", "vijaya dashami": "dussehra",
}
_INDEPENDENCE = ("Where the mind is without fear", "Rabindranath Tagore")


def _key(label: str) -> str:
    name = label.split(" (", 1)[0].casefold().replace("’", "'")
    return _ALIASES.get(name, name)


def occasion_verse(label: str, country: str | None = None) -> tuple[str, str]:
    """Return a line and optional attribution. Never infer a region from a title."""
    name = _key(label)
    if name == "independence day" and country == "IN":
        return _INDEPENDENCE
    if name in _QUOTES:
        return _QUOTES[name]
    if name in _LINES:
        return _LINES[name], ""
    if re.search(r"\b(memorial|remembrance|mourning|martyrs?|commemoration|armistice|fallen)\b", name):
        return "In the quiet, a familiar voice returns.", ""
    return "A moment to listen, a day to remember.", ""


def banner_line(greeting: str, matches: tuple[Occasion, ...], country: str | None, *,
                compact: bool, styled: bool) -> str:
    """Keep the compact banner to one verse. Full previews retain every calendar note."""
    if not matches:
        return f"♫ {greeting}" if compact else f"♫ {greeting} ♫"
    first = matches[0]
    line, poet = occasion_verse(first.name, country)
    title, body, credit, reset = "", "", "", ""
    if styled:
        from .theme_palette import ansi_foreground

        accent, ink = {
            "winter": ("#78e5b5", "#ffd29a"), "lights": ("#ffd472", "#ffb696"),
            "colour": ("#f4a6ff", "#8aeded"), "spring": ("#b6ecc0", "#ffbbdf"),
            "festival": ("#95d7ff", "#e4c1ff"),
        }[palette_name([first.name])]
        title = ansi_foreground(accent) + "\x1b[1;4m"
        body = ansi_foreground(ink) + "\x1b[3m"
        credit = ansi_foreground(accent)
        reset = "\x1b[0m"
    quote = f"“{line}”" if poet else line
    byline = f" {credit}— {poet}{reset}" if poet else ""
    verse = f"{body}{quote}{reset}{byline}"
    if compact:
        # Keep distinct celebrations and the caveat for reference-calendar dates.
        names = {_key(first.name): first.name}
        for item in matches[1:]:
            names.setdefault(_key(item.name), item.name)
        references = [m.calendar for m in matches if m.calendar and m.international]
        suffix = f" [{', '.join(references)} calendar · local dates may differ]" if references else ""
        return f"♫ {title}{' · '.join(names.values())}{reset}  {verse}{suffix}"
    label, _, message = greeting.partition(": ")
    return f"♫ {title}{label}{reset}  {credit}{message}{reset} ♫\n  {verse}"


def desktop_verse(settings: Mapping[str, object], *, current: date | None = None) -> dict[str, str]:
    """Local desktop event only. Remote devices get their own local selection."""
    section = settings.get("banner")
    opts = section if isinstance(section, Mapping) else {}
    if not opts.get("occasion greetings", True):
        return {}
    try:
        _, matches, code = occasion_greeting(current, country_setting=opts.get("country", "auto"),
                                              subdivision=opts.get("subdivision"))
    except (ValueError, ImportError):
        return {}
    names = visual_names(matches, code)
    if not names:
        return {}
    line, poet = occasion_verse(names[0], code)
    return {"label": names[0], "line": line, "poet": poet}


def _system_locale_name() -> str | None:
    """Read the local OS region without sending an address or identifier online."""
    if sys.platform == "win32":
        try:
            import ctypes

            buffer = ctypes.create_unicode_buffer(86)
            if ctypes.windll.kernel32.GetUserDefaultLocaleName(buffer, len(buffer)):
                return buffer.value
        except (AttributeError, OSError, ValueError):
            pass
    language, _encoding = locale.getlocale()
    return language or os.environ.get("LC_ALL") or os.environ.get("LANG")


def country_from_locale(locale_name: str | None) -> str | None:
    value = str(locale_name or "").split(".", 1)[0].replace("_", "-")
    parts = value.split("-")
    for part in reversed(parts[1:]):
        if COUNTRY_CODE.fullmatch(part):
            return part.upper()
    return None


def configured_country(value: object = "auto", *, locale_name: str | None = None) -> str | None:
    explicit = normalize_country(value)
    if explicit:
        return explicit
    return country_from_locale(_system_locale_name() if locale_name is None else locale_name)


def validate_region(country: str | None, subdivision: object = None) -> str | None:
    """Validate an explicit region using the installed offline calendar registry."""
    import holidays

    value = str(subdivision or "").strip().upper()
    value = None if value in {"", "NONE", "AUTO"} else value
    if country is None:
        if value:
            raise ValueError("Set a banner country before its subdivision")
        return None
    supported = holidays.list_supported_countries()
    if country not in supported:
        raise ValueError(f"No holiday calendar is available for country {country}")
    if value and value not in supported[country]:
        raise ValueError(f"Unsupported subdivision for {country}; use one of: {', '.join(supported[country]) or 'none'}")
    return value


def _calendar(country: str, subdivision: str | None, year: int) -> tuple[Occasion, ...]:
    # functools' cache alone permits duplicate computation on concurrent misses.
    # Recheck it after taking the lock when the banner races startup warmup.
    with _CALENDAR_LOCK:
        return _cached_calendar(country, subdivision, year)


@lru_cache(maxsize=16)
def _cached_calendar(country: str, subdivision: str | None, year: int) -> tuple[Occasion, ...]:
    import holidays

    calendar = holidays.country_holidays(
        country, subdiv=subdivision, years=year, expand=False, observed=False, language="en_US",
    )
    region = f"{country}-{subdivision}" if subdivision else country
    return tuple(
        Occasion(name, f"Observing {name}", day.month, day.day, frozenset({country}),
                 year=year, calendar=region)
        for day in sorted(calendar)
        for name in calendar.get_list(day)
        if not name.startswith("Day off")
    )


@lru_cache(maxsize=4)
def _international_movable(year: int) -> tuple[Occasion, ...]:
    """A small curated global selection with an explicit reference calendar."""
    from dateutil.easter import easter

    day = easter(year)
    result = [Occasion("Easter", "Wishing those celebrating a peaceful Easter", day.month,
                       day.day, year=year, calendar="Western Christian")]
    for country, prefixes in (("IN", ("Holi", "Diwali")), ("CN", ("Chinese New Year (",)),
                              ("SA", ("Eid al-Fitr", "Eid al-Adha"))):
        seen = set()
        for item in _calendar(country, None, year):
            for prefix in prefixes:
                if item.name.startswith(prefix) and prefix not in seen:
                    seen.add(prefix)
                    result.append(Occasion(
                        item.name, f"Warm wishes to those celebrating {item.name}",
                        item.month, item.day, year=year, calendar=country,
                    ))
    return tuple(result)


def detect_country() -> str:
    """Explicit country-only lookup; never called during startup or redraw."""
    import requests

    try:
        with requests.get("https://ipapi.co/country/", timeout=(3.05, 5),
                          allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                raise ValueError("Country lookup is unavailable; set the country manually")
            payload = bytearray()
            for chunk in response.iter_content(chunk_size=16):
                payload.extend(chunk)
                if len(payload) > 16:
                    raise ValueError("Country lookup returned an invalid response")
            value = payload.decode("ascii").strip()
            country = normalize_country(value)
            if country is None:
                raise ValueError("Country lookup returned no country")
            validate_region(country)
            return country
    except (requests.RequestException, UnicodeError) as error:
        raise ValueError("Country lookup failed; set the country manually") from error


def occasion_palette(matches: tuple[Occasion, ...]) -> list[tuple[str, str]] | None:
    """Use the existing terminal banner renderer with readable occasion colours."""
    if not matches:
        return None
    names = " ".join(item.name.casefold() for item in matches)
    if any(word in names for word in ("holi", "pride")):
        colors = ("red", "yellow", "green", "cyan", "blue", "magenta")
    elif any(word in names for word in ("diwali", "new year", "christmas")):
        colors = ("red", "yellow", "white", "yellow", "red")
    elif any(word in names for word in ("eid", "easter")):
        colors = ("green", "cyan", "white", "cyan", "green")
    else:
        colors = ("magenta", "blue", "cyan", "blue", "magenta")
    return [(color, "black" if color in {"yellow", "white", "cyan", "green"} else "white") for color in colors]


def current_occasions(
    current: date | None = None,
    *,
    country: str | None = None,
    subdivision: str | None = None,
) -> tuple[Occasion, ...]:
    today = current or date.today()
    normalized = normalize_country(country) if country else None
    matches = [
        occasion
        for occasion in (*INTERNATIONAL_OCCASIONS, *COUNTRY_OCCASIONS)
        if occasion.applies(today, normalized)
    ]
    try:
        domestic = _calendar(normalized, subdivision, today.year) if normalized else ()
        known_names = {item.name.casefold() for item in matches}
        for item in domestic:
            if item.applies(today, normalized) and item.name.casefold() not in known_names:
                matches.append(item)
                known_names.add(item.name.casefold())
        for item in _international_movable(today.year):
            # Prefer the locally observed date when this country has its own rule.
            family = item.name.split(" (")[0]
            locally_defined = any(value.name.startswith(family) for value in domestic)
            if not locally_defined and item.applies(today, normalized) and item.name.casefold() not in known_names:
                matches.append(item)
    except (ImportError, KeyError, ValueError, NotImplementedError):
        # The fixed calendar still works when an optional platform calendar is unavailable.
        pass
    return tuple(sorted(matches, key=lambda item: (-item.priority, item.name)))


def occasion_greeting(
    current: date | None = None,
    *,
    country_setting: object = "auto",
    locale_name: str | None = None,
    subdivision: str | None = None,
) -> tuple[str | None, tuple[Occasion, ...], str | None]:
    country = configured_country(country_setting, locale_name=locale_name)
    matches = current_occasions(current, country=country, subdivision=subdivision)
    if not matches:
        return None, matches, country
    greeting = " | ".join(
        f"{item.name}: {item.greeting}"
        + (f" [{item.calendar} calendar; local dates may differ]" if item.calendar and item.international else "")
        for item in matches
    )
    return greeting, matches, country


def visual_occasion(settings, *, current=None) -> str:
    """Share a palette family only, never a location or the regional holiday name."""
    config = settings.get("banner")
    options = config if isinstance(config, dict) else {}
    if not options.get("occasion greetings", True):
        return ""
    try:
        _, matches, country = occasion_greeting(current=current, country_setting=options.get("country", "auto"),
                                           subdivision=options.get("subdivision"))
    except (ValueError, ImportError):
        return ""
    if not matches:
        return ""
    return palette_name(visual_names(matches, country))


def visual_names(matches, country):
    # A CLI reference-calendar greeting need not decorate an unrelated viewer.
    regions = {
        "Western Christian": {"US", "CA", "GB", "IE", "AU", "NZ", "DE", "FR", "ES", "IT", "PT", "BR",
                              "ZA", "PH", "MX", "AR", "AT", "BE", "CH", "NL", "SE", "DK", "FI", "NO", "PL"},
        "IN": {"IN", "NP", "MU", "FJ", "TT", "GY", "SG", "MY"},
        "CN": {"CN", "SG", "HK", "MO", "TW"},
        "SA": {"SA", "AE", "BH", "OM", "QA", "KW"},
    }
    return list(dict.fromkeys(item.name for item in matches
                              if not item.international or not item.calendar or country in regions.get(item.calendar, set())))


def palette_name(labels):
    if not labels:
        return ""
    names = " ".join(labels).casefold()
    if "christmas" in names:
        return "winter"
    if "diwali" in names or "new year" in names or "deepavali" in names:
        return "lights"
    if re.search(r"\bholi\b", names) or "pride" in names:
        return "colour"
    if "eid" in names or "easter" in names:
        return "spring"
    return "festival"


@lru_cache(maxsize=256)
def _visual_day(today, country, subdivision):
    matches = current_occasions(today, country=country, subdivision=subdivision)
    labels = visual_names(matches, country)
    return palette_name(labels), labels[:3]


def device_calendar(query, headers):
    """Use a relay's coarse country hint for decoration only. Ignore forwarded addresses."""
    match = re.fullmatch(r"day=([0-9-]{10})&auto=([01])&region=([A-Z]{0,2})(?:-([A-Z0-9]{1,4}))?", query)
    if not match:
        return {}
    try:
        day = date.fromisoformat(match[1])
    except ValueError:
        return {}
    if abs((day - date.today()).days) > 2:
        return {}
    code, area = match[3] or None, match[4]
    origin = "device" if match[2] == "1" else "chosen"
    if origin == "device":
        for key in ("CF-IPCountry", "CloudFront-Viewer-Country", "X-Vercel-IP-Country"):
            value = str(headers.get(key, "")).strip().upper()
            if COUNTRY_CODE.fullmatch(value) and value not in {"XX", "ZZ"}:
                code, area, origin = value, None, "network"
                break
    full = False
    if code:
        try:
            validate_region(code, area)
            full = True
        except (ImportError, ValueError, KeyError, NotImplementedError):
            area = None
    theme, names = _visual_day(day, code, area)
    verse = occasion_verse(names[0], code) if names else None
    return {"theme": theme, "names": names, "region": code or "", "origin": origin, "calendar": full, "verse": verse}


def portable_calendar(start_year: int) -> dict:
    """Bundle two years of observances for builds that run without the host."""
    available = {key for item in COUNTRY_OCCASIONS for key in item.countries}
    with suppress(ImportError):
        import holidays

        available.update(holidays.list_supported_countries())
    entries = {}
    for year in (start_year, start_year + 1):
        movable = ()
        with suppress(ImportError, ValueError, KeyError, NotImplementedError):
            movable = _international_movable(year)
        for code in ["", *sorted(available)]:
            events = [item for item in (*INTERNATIONAL_OCCASIONS, *COUNTRY_OCCASIONS)
                      if (item.international and not code) or code in item.countries]
            if code:
                with suppress(ImportError, ValueError, KeyError, NotImplementedError):
                    events.extend(_calendar(code, None, year))
                for item in movable:
                    if (visual_names([item], code)
                            and not any(event.name.startswith(item.name.split(" (")[0]) for event in events)):
                        events.append(item)
            region = entries.setdefault(code, {})
            for item in events:
                start = date(item.year or year, item.month, item.day)
                for offset in range(item.duration_days):
                    names = region.setdefault((start + timedelta(days=offset)).isoformat(), [])
                    if item.name not in names:
                        names.append(item.name)
    return {
        code: {day: [palette_name(names), names[:3], occasion_verse(names[0], code)] for day, names in days.items()}
        for code, days in entries.items()
    }
