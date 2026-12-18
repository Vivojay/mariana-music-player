"""Read replayable starts from the active profile, plus its older textual play log."""
import re
from datetime import datetime
from functools import lru_cache
from hashlib import sha256
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

JOIN = """ FROM interaction_events AS e JOIN media_items AS m ON m.stable_id=e.stable_id
           WHERE e.event_type='start' """
ORDER = ' ORDER BY e.created_at DESC, e.id DESC '
SIZE = 40


def clean(value):
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in str(value or '')).split())[:240]


def label(value, local=False):
    raw = str(value or '')
    if local or PureWindowsPath(raw).is_absolute() or Path(raw).is_absolute():
        return clean(PureWindowsPath(raw).stem) or 'Local recording'
    if raw.lower().startswith(('https://', 'http://')):
        try:
            return clean(urlsplit(raw).hostname) or 'Online recording'
        except ValueError:
            return 'Online recording'
    return clean(raw) or 'Recording'


@lru_cache(maxsize=2)
def _archive(path, stamp, size):
    rows = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        date, sep, value = line.partition(' => ')
        value = value if sep else line
        if not value.strip():
            continue
        key = 'log-' + sha256(line.encode()).hexdigest()[:32]
        rows.append((key, clean(date.strip('()')) if sep else '', value))
    return tuple(reversed(rows))


def archive(path):
    try:
        stat = path.stat()
        return _archive(path, stat.st_mtime_ns, stat.st_size)
    except FileNotFoundError:
        return ()


def page(db, path, mode, offset, extensions):
    if mode not in ('history', 'archive') or type(offset) is not int or not 0 <= offset < 2**31:
        raise ValueError('Invalid history page.')
    if mode == 'archive':
        source = archive(path)
        rows = []
        for key, date, value in source[offset:offset + SIZE]:
            file = Path(value)
            playable = file.is_absolute() and file.suffix.lower() in extensions
            rows.append({"key": key, "title": label(value), "detail": ' · '.join(filter(None, [date, 'Local file' if playable else 'Log entry'])), "playable": playable})
        return {"rows": rows, "more": offset + SIZE < len(source)}
    records = db.fetchall('SELECT e.id, e.created_at, m.source, m.title, m.artist, m.original_uri' +
                          JOIN + ORDER + 'LIMIT ? OFFSET ?', (SIZE + 1, offset))
    rows = []
    for row in records[:SIZE]:
        title = label(row['title'] or row['original_uri'], not row['title'] and row['source'] == 'local')
        date = datetime.fromtimestamp(row['created_at']).strftime('%d %b %Y %H:%M')
        detail = ' · '.join(filter(None, (clean(row['artist']), clean(row['source']), date)))
        rows.append({"key": str(row['id']), "title": title, "detail": detail, "playable": True})
    return {"rows": rows, "more": len(records) > SIZE}


def target(db, path, key, preferences, extensions):
    if re.fullmatch(r'log-[0-9a-f]{32}', str(key)):
        for identity, _, value in archive(path):
            if identity == key:
                file = Path(value)
                if file.is_absolute() and file.suffix.lower() in extensions and file.is_file():
                    return None, str(file)
                raise ValueError('This log entry has no available local recording.')
    elif re.fullmatch(r'[1-9][0-9]{0,17}', str(key)):
        row = db.fetchone('SELECT m.stable_id' + JOIN + ' AND e.id=?', (int(key),))
        media = preferences.media(row['stable_id']) if row else None
        if media is not None:
            return media, None
    raise ValueError('This history entry is unavailable.')
