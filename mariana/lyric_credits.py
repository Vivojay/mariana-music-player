"""Review singer credits on timed transcript drafts without changing their timing or source."""
from __future__ import annotations

import hashlib
import json
import tempfile
import time
from pathlib import Path
from typing import Any

from .karaoke import _label
from .output_targets import bind_output_target

SCHEMA = 'mariana.lyric-credits.v1'
LIMIT = 8 * 1024 * 1024
USAGE = ('lyrics credits import FILE [--bind] | current | list [PAGE] | set LINE NAME [NAME ...] | '
         'unknown LINE | reset LINE | export NEW.json')


def _pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def _seconds(value):
    if type(value) not in (int, float) or not 0 <= value <= 86400:
        raise ValueError('Cue times must be finite seconds within one day.')
    return float(value)


def _names(value):
    if not isinstance(value, list) or len(value) > 16:
        raise ValueError('Use up to 16 singer names per line.')
    names = [_label(name, 80) for name in value]
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError('Each singer may appear only once on a line.')
    return names


def _line_id(value, size):
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 5:
        raise ValueError('Choose a line number from lyrics credits list.')
    index = int(value)
    if str(index) != value or not 1 <= index <= size:
        raise ValueError('Line number is outside this edition.')
    return str(index)


def _read(path, digest, duration_ms, bind):
    if not path.is_file():
        raise ValueError('Choose an existing transcript draft or lyric credits JSON file.')
    with path.open('rb') as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('This draft exceeds the 8 MiB limit.')
    try:
        data = json.loads(raw.decode('utf-8-sig'))
    except (UnicodeError, ValueError, RecursionError) as error:
        raise ValueError('Invalid lyric credits JSON.') from error
    if not isinstance(data, dict) or data.get('schema') not in ('mariana.transcript-draft.v1', SCHEMA):
        raise ValueError('Choose a Mariana transcript draft or lyric credits sheet.')
    reviewed = data['schema'] == SCHEMA
    binding = data.get('media_sha256')
    if binding != digest:
        if binding is not None or reviewed:
            raise ValueError('These cues belong to a different recording.')
        if not bind:
            raise ValueError('This draft has no recording fingerprint. Verify the audio, then import with --bind.')
    duration = _seconds(data.get('duration'))
    if not duration or duration_ms is None or abs(duration * 1000 - duration_ms) > 250:
        raise ValueError('The draft duration must match the loaded recording within 250 ms.')
    source = _label(data.get('backend'), 120)
    segments = data.get('segments')
    if not isinstance(segments, list) or not 1 <= len(segments) <= 20000:
        raise ValueError('A draft needs 1 to 20,000 timed lines.')
    cues: list[dict[str, Any]] = []
    for segment in segments:
        if not isinstance(segment, dict):
            raise ValueError('Invalid timed lyric line.')
        start, end = _seconds(segment.get('startTime')), _seconds(segment.get('endTime'))
        if not start < end <= duration or (cues and start < cues[-1]['startTime']):
            raise ValueError('Lines must be in start order with valid start and end times.')
        speaker = segment.get('speaker')
        cues.append({'startTime': start, 'endTime': end, 'body': _label(segment.get('body'), 2400),
                     'speaker': None if speaker is None else _label(speaker, 80)})
    sheet: dict[str, Any] = {'schema': SCHEMA, 'media_sha256': digest, 'reviewRequired': True, 'backend': source,
             'duration': duration, 'segments': cues}
    edition = hashlib.sha256(_pack(sheet).encode()).hexdigest()
    if reviewed and data.get('edition_sha256') != edition:
        raise ValueError('The edition fingerprint disagrees with the source cues.')
    corrections = data.get('corrections', {}) if reviewed else {}
    if not isinstance(corrections, dict) or len(corrections) > len(cues):
        raise ValueError('Invalid singer corrections.')
    sheet.update(edition_sha256=edition, corrections={_line_id(k, len(cues)): _names(v) for k, v in corrections.items()})
    return sheet


def _write(connection, key, sheet):
    payload = _pack(sheet)
    if len(payload.encode()) > LIMIT:
        raise ValueError('These credits exceed the 8 MiB limit.')
    connection.execute('INSERT INTO app_state(key,value_json,updated_at) VALUES(?,?,?) '
                       'ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at',
                       (key, payload, time.time()))


def _format(sheet, index):
    cue = sheet['segments'][index - 1]
    labels = sheet['corrections'].get(str(index))
    origin = 'reviewed' if labels is not None else 'source'
    names = labels if labels is not None else [cue['speaker']] if cue['speaker'] else []
    return (f"{index}. {cue['startTime']:.3f} to {cue['endTime']:.3f}s  "
            f"{' + '.join(names) or 'Unknown'} ({origin})  {cue['body']}")


def command(database, recording, snapshot, args):
    if args == ['help']:
        return USAGE
    action, *values = args or ['current']
    digest, duration_ms = recording(snapshot)
    active = 'lyrics.credits.' + digest
    if action == 'import' and (len(values) == 1 or (len(values) == 2 and values[1] == '--bind')):
        incoming = _read(Path(values[0]).expanduser(), digest, duration_ms, len(values) == 2)
        edition = incoming['edition_sha256']
        with database.transaction() as connection:
            key = active + '.' + edition
            existing = database.get_state(key)
            if existing is None:
                _write(connection, key, incoming)
            else:
                # Re-import a shared edition while retaining locally reviewed lines on conflicts.
                incoming['corrections'].update(existing['corrections'])
                _write(connection, key, incoming)
            _write(connection, active, edition)
        return f"Selected {len(incoming['segments'])} timed lines. Use lyrics credits list."
    if action in ('set', 'unknown', 'reset'):
        if (action == 'set' and len(values) < 2) or (action != 'set' and len(values) != 1):
            raise ValueError(USAGE)
        with database.transaction() as connection:
            key = _selected(database, active)
            sheet = database.get_state(key)
            index = _line_id(values[0], len(sheet['segments']))
            if action == 'reset':
                sheet['corrections'].pop(index, None)
            else:
                sheet['corrections'][index] = _names(values[1:])
            _write(connection, key, sheet)
        return _format(sheet, int(index))
    sheet = database.get_state(_selected(database, active))
    if action == 'list' and len(values) <= 1:
        pages = (len(sheet['segments']) + 19) // 20
        page = int(_line_id(values[0], pages)) if values else 1
        start = (page - 1) * 20
        rows = [_format(sheet, i + 1) for i in range(start, min(page * 20, len(sheet['segments'])))]
        return '\n'.join([f'Page {page}/{pages}', *rows])
    if action == 'current' and not values:
        position = snapshot.position or 0
        return '\n'.join(_format(sheet, i + 1) for i, cue in enumerate(sheet['segments'])
                         if cue['startTime'] <= position < cue['endTime']) or 'No timed lyric at this position.'
    if action == 'export' and len(values) == 1:
        target = bind_output_target(Path(values[0]).expanduser())
        if target.existed:
            raise ValueError('Choose a new filename for the reviewed credits.')
        with tempfile.TemporaryDirectory(dir=target.path.parent) as temporary:
            staged = Path(temporary) / 'credits.json'
            staged.write_text(_pack(sheet), encoding='utf-8')
            target.activate(staged)
        return f'Exported reviewed lyric credits to {target.path}.'
    raise ValueError(USAGE)


def _selected(database, active):
    edition = database.get_state(active)
    if not edition:
        raise ValueError('Import a transcript draft with lyrics credits import FILE first.')
    return active + '.' + edition
