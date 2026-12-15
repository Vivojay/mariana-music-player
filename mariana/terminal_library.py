"""Present indexed recordings in the TUI using the CLI's authoritative play numbers."""
import hashlib
import os
import secrets
from pathlib import Path


_DESKTOP_KEY = secrets.token_bytes(32)


def desktop_library_key(path):
    return hashlib.blake2s(os.fsencode(path), key=_DESKTOP_KEY).hexdigest()


def library_page(rows, query, offset, key_for_path):
    if not isinstance(query, str) or len(query) > 160 or type(offset) is not int or offset < 0:
        raise ValueError('Invalid library search.')
    words = query.casefold().split()
    page = []
    total = 0
    for number, (title, detail, _, path) in enumerate(rows, 1):
        if words:
            searchable = (title + ' ' + detail).casefold()
            if not all(word in searchable for word in words):
                continue
        if offset <= total < offset + 40:
            page.append({'number': number, 'title': title[:300], 'detail': detail[:300], 'key': key_for_path(path)})
        total += 1
    return {'rows': page, 'total': total, 'offset': offset}


def library_rows(database, names, paths, *, include_folder=True):
    # Select just the tags the view displays. One read avoids probing audio or querying per row.
    tagged = database.fetchall("""
        WITH labels AS (
            SELECT canonical_path, CASE WHEN json_valid(metadata_json) THEN metadata_json END AS tags
            FROM library_files WHERE state = 'available'
        )
        SELECT canonical_path, json_extract(tags, '$.title'), json_extract(tags, '$.artist'),
               json_extract(tags, '$.album') FROM labels
    """)
    tags_by_path = {os.path.normcase(path): (title, artist, album) for path, title, artist, album in tagged}
    rows = []
    for number, (name, path) in enumerate(zip(names, paths, strict=False), 1):
        title, artist, album = tags_by_path.get(os.path.normcase(path), (None, None, None))
        title = title if isinstance(title, str) and title.strip() else name
        detail = " · ".join(tag for tag in (artist, album) if isinstance(tag, str) and tag.strip())
        if not detail:
            file = Path(path)
            detail = " · ".join(filter(None, (file.suffix.lstrip(".").upper(), file.parent.name if include_folder else "")))
        rows.append((title, detail, f"play {number}", path))
    return rows
