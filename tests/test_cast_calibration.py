import json
import sys
import wave
from array import array

import pytest

from tools import cast_calibration as cal


def capture(tmp_path, rate=8000, *, offset=20, drift=0, missing_left=(), missing_right=(), echo=False, clipped=False):
    probe = tmp_path / 'probe.wav'
    cal.generate(probe, rate)
    with wave.open(str(probe), 'rb') as wav:
        raw = array('h')
        raw.frombytes(wav.readframes(wav.getnframes()))
    if sys.byteorder == 'big':
        raw.byteswap()
    stereo = array('h', [0]) * (len(raw) * 2)
    for i, mark in enumerate(cal.MARKERS_MS):
        start = round(mark * rate / 1000)
        burst = raw[start:start + round(rate * 0.006)]
        # Each channel starts at a different sample. A common recording delay cancels out.
        first = start + rate // 10
        second = first + round(rate * offset / 1000) + round(start * drift / 1_000_000)
        for n, val in enumerate(burst):
            if i not in missing_left:
                stereo[2 * (first + n)] = val
            if i not in missing_right:
                stereo[2 * (second + n) + 1] = -val // 2
                if echo:
                    stereo[2 * (second + n + rate // 8) + 1] = val // 2
    if clipped:
        stereo[2 * rate + 1] = -32768
    if sys.byteorder == 'big':
        stereo.byteswap()
    dest = tmp_path / 'capture.wav'
    with wave.open(str(dest), 'wb') as wav:
        wav.setparams((2, 2, rate, len(stereo) // 2, 'NONE', 'not compressed'))
        wav.writeframes(stereo.tobytes())
    return dest


@pytest.mark.parametrize(('rate', 'offset', 'ppm'), [(8000, 20, 0), (44100, -13, -100), (48000, 55, 180)])
def test_measures_signed_skew_and_relative_drift(tmp_path, rate, offset, ppm):
    recording = capture(tmp_path, rate, offset=offset, drift=ppm)
    report = cal.analyze(recording)
    assert report['status'] == 'measured'
    assert report['sample_rate_hz'] == rate
    assert report['coverage_percent'] == 100
    assert report['markers_paired'] == 12
    assert report['relative_drift_ppm'] == pytest.approx(ppm, abs=5)
    for mark, observation in zip(cal.MARKERS_MS, report['markers'], strict=True):
        assert observation['skew_ms'] == pytest.approx(offset + mark * ppm / 1_000_000, abs=1.5 * 1000 / rate)
    assert report['repeatability_floor_ms'] >= 1000 / rate


def test_distinguishes_dropped_markers_and_rejects_disjoint_pickups(tmp_path):
    recording = capture(tmp_path, missing_left=(1,), missing_right=(2,))
    report = cal.analyze(recording)
    assert report['markers_paired'] == 10
    assert report['coverage_percent'] == pytest.approx(83.33)
    assert {marker['number'] for marker in report['markers']} == set(range(1, 13)) - {2, 3}


@pytest.mark.parametrize(('kwargs', 'reason'), [
    ({'missing_right': tuple(range(7))}, 'Too few distinct'),
    ({'missing_left': (0, 1, 2), 'missing_right': (5, 6, 7)}, 'Too few markers'),
    ({'echo': True}, 'Multiple plausible'),
    ({'clipped': True}, 'clipping'),
    ({'missing_right': tuple(range(12))}, 'insufficient signal'),
])
def test_ambiguous_insufficient_or_clipped_never_report_skew(tmp_path, kwargs, reason, capsys):
    recording = capture(tmp_path, **kwargs)
    assert cal.main(['analyze', str(recording)]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'inconclusive' and reason in result['reason']
    assert 'median_right_minus_left_ms' not in result


def test_probe_is_repeatable_no_clobber_and_mono_fails_analysis(tmp_path):
    first, second = tmp_path / 'a.wav', tmp_path / 'b.wav'
    cal.generate(first, 8000)
    cal.generate(second, 8000)
    assert first.read_bytes() == second.read_bytes()
    with pytest.raises(FileExistsError):
        cal.generate(first, 8000)
    with pytest.raises(ValueError, match='stereo'):
        cal.analyze(second)
    with pytest.raises(ValueError, match='sample rates'):
        cal.generate(tmp_path / 'invalid.wav', 4000)


def test_long_or_truncated_capture_is_rejected(tmp_path):
    long = tmp_path / 'long.wav'
    with wave.open(str(long), 'wb') as wav:
        wav.setparams((2, 2, 8000, 0, 'NONE', 'not compressed'))
        wav.writeframes(bytes(4 * 8000 * 31))
    with pytest.raises(ValueError, match='exceeds'):
        cal.read_stereo(long)
    recording = capture(tmp_path)
    data = recording.read_bytes()
    recording.write_bytes(data[:-8])
    with pytest.raises(ValueError, match='declared frame count'):
        cal.analyze(recording)


def test_real_probe_with_noisy_background(tmp_path):
    recording = capture(tmp_path, offset=-17)
    with wave.open(str(recording), 'rb') as wav:
        params = wav.getparams()
        data = array('h')
        data.frombytes(wav.readframes(wav.getnframes()))
    if sys.byteorder == 'big':
        data.byteswap()
    for i in range(len(data)):
        data[i] += (17 * i) % 131 - 65
    if sys.byteorder == 'big':
        data.byteswap()
    with wave.open(str(recording), 'wb') as wav:
        wav.setparams(params)
        wav.writeframes(data.tobytes())
    assert cal.analyze(recording)['median_right_minus_left_ms'] == pytest.approx(-17, abs=0.25)
