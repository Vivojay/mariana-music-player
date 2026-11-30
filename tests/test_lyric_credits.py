import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from mariana.database import MarianaDatabase
from mariana.karaoke import KaraokeSession, Score
from mariana.lyric_credits import command


@pytest.fixture
def library(tmp_path):
    audio = tmp_path/'take.wav'
    audio.write_bytes(b'recording A')
    digest = hashlib.sha256(audio.read_bytes()).hexdigest()
    snapshot = SimpleNamespace(position=1.5, duration=4, media=SimpleNamespace(source='local', original_uri=str(audio),
        stable_id='recording', duration=4, capabilities=SimpleNamespace(live=False)))
    db = MarianaDatabase(tmp_path/'state.db')
    draft = {'schema':'mariana.transcript-draft.v1', 'media_sha256':digest, 'duration':4, 'backend':'test transcription',
             'segments':[{'body':'First line','startTime':.5,'endTime':2,'speaker':'Speaker 1'},
                         {'body':'Second voice','startTime':1.0,'endTime':3,'speaker':None}]}
    src = tmp_path/'draft.json'
    src.write_text(json.dumps(draft))
    return db, snapshot, src, draft


def run(db, snapshot, *args):
    return command(db, KaraokeSession(db).recording, snapshot, list(args))


def test_review_simultaneous_voices_roundtrip_and_source_integrity(tmp_path, library):
    db, snapshot, src, draft = library
    original = src.read_bytes()
    run(db, snapshot, 'import', str(src))
    assert 'Speaker 1 (source)' in run(db, snapshot, 'list')
    run(db, snapshot, 'set', '1', 'Alto One', 'Tenor')
    run(db, snapshot, 'unknown', '2')
    current = run(MarianaDatabase(db.path), snapshot, 'current')
    assert 'Alto One + Tenor (reviewed)' in current and 'Unknown (reviewed)' in current
    snapshot.position = 2
    assert 'First line' not in run(db, snapshot, 'current')
    out = tmp_path/'reviewed.json'
    run(db, snapshot, 'export', str(out))
    reviewed = json.loads(out.read_bytes())
    assert reviewed['segments'] == draft['segments']
    assert reviewed['reviewRequired'] and reviewed['media_sha256'] == draft['media_sha256']
    assert src.read_bytes() == original
    with pytest.raises(ValueError, match='new filename'):
        run(db, snapshot, 'export', str(out))
    with pytest.raises(ValueError):
        Score(reviewed)
    second = MarianaDatabase(tmp_path/'second.db')
    run(second, snapshot, 'import', str(out))
    assert 'Alto One + Tenor' in run(second, snapshot, 'list')
    assert 'Speaker 1 (source)' in run(second, snapshot, 'reset', '1')
    assert 'Unknown (source)' in run(second, snapshot, 'reset', '2')


def test_binding_pagination_validation_and_edition_switch(tmp_path, library):
    db, snapshot, src, draft = library
    run(db, snapshot, 'import', str(src))
    run(db, snapshot, 'set', '1', 'Duo')
    draft['segments'][0]['body'] = 'Another edition'
    replacement = tmp_path/'other.json'
    replacement.write_text(json.dumps(draft))
    run(db, snapshot, 'import', str(replacement))
    assert 'Duo' not in run(db, snapshot, 'current')
    run(db, snapshot, 'import', str(src))
    assert 'Duo' in run(db, snapshot, 'list', '1')
    for args in [('list','2'), ('set','0','Wrong'), ('set','-1','Wrong'), ('set','1','Test','test'),
                 ('unknown','1','Name'), ('set','1','\x1b[m')]:
        with pytest.raises(ValueError):
            run(db, snapshot, *args)
    draft.pop('media_sha256')
    replacement.write_text(json.dumps(draft))
    with pytest.raises(ValueError, match='--bind'):
        run(db, snapshot, 'import', str(replacement))
    run(db, snapshot, 'import', str(replacement), '--bind')
    draft['media_sha256'] = '0'*64
    replacement.write_text(json.dumps(draft))
    with pytest.raises(ValueError, match='different recording'):
        run(db, snapshot, 'import', str(replacement), '--bind')
    snapshot.duration = 8
    draft.pop('media_sha256')
    replacement.write_text(json.dumps(draft))
    with pytest.raises(ValueError, match='duration'):
        run(db, snapshot, 'import', str(replacement), '--bind')


def test_two_database_clients_can_review_different_lines_without_losing_either(library):
    db, snapshot, src, _ = library
    run(db, snapshot, 'import', str(src))
    second = MarianaDatabase(db.path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(run, db, snapshot, 'set', '1', 'Singer A')
        other = pool.submit(run, second, snapshot, 'set', '2', 'Singer B')
        first.result()
        other.result()
    state = run(db, snapshot, 'current')
    assert 'Singer A (reviewed)' in state and 'Singer B (reviewed)' in state
