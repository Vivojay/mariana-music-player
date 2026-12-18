"""Offline playback, DSP and control boundary checks for Pulse."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from mariana.models import MediaRef, MediaSource, PlaybackState
from mariana.playback import PlaybackController
from mariana.pulse import Pulse


def line(a,b):
    return [[0,a,"line"], [1,b,"line"]]

def settings(**custom):
    return {"bpm":120, "beats":4, "sync":"now", "timeSlot":0, "volumeSlot":0, "timeMix":1,
            "volumeMix":1, "scratch":0, "phase":0, "hold":False, "time":line(0,0),
            "volume":line(1,1), "hq":False, "dc":False, "declick":False, "tension":0,
            "attack":0, "release":0, "compensate":False, **custom}

def source(n,offset=0):
    return np.repeat((np.arange(n,dtype='f') + offset)[:,None],2,axis=1) / 10000

class PulseTests(unittest.TestCase):
    def setUp(self):
        self.fx=Pulse(1000)

    def start(self,**config):
        self.fx.control({"set":settings(**config)})

    def run_fx(self,n,offset=0,stamp="a"):
        y=self.fx.render(source(n,offset), stamp)
        self.assertFalse(self.fx.status()["fault"])
        self.assertEqual(y.dtype,np.float32)
        self.assertTrue(np.isfinite(y).all())
        return y

    def test_dry_and_bypass(self):
        dry=source(257)
        self.assertIs(self.fx.render(dry,0),dry)
        self.start()
        np.testing.assert_equal(self.run_fx(501),source(501))
        self.fx.control({"op":"off"})
        self.assertIs(self.fx.render(dry,0),dry)

    def test_time_half_reverse_and_history_boundary(self):
        self.start(time=line(0,2))
        y=self.run_fx(2000)
        np.testing.assert_allclose(y,source(2000)*.5,atol=1e-6)
        self.start(time=line(0,8))
        y=self.run_fx(2000,2000)
        np.testing.assert_allclose(y,source(2001)[1:][::-1],atol=1e-6)
        self.start(time=line(8,8))
        y=self.run_fx(100,4000)
        np.testing.assert_allclose(y,source(100),atol=1e-6)
        np.testing.assert_equal(self.run_fx(100,4200,"b"),source(100,4200))

    def test_hold_loops_and_resumes_at_live_position(self):
        self.start()
        self.run_fx(2500)
        self.start(hold=True)
        y=self.run_fx(4300,2500)
        np.testing.assert_allclose(y[:2000],source(2000,500),atol=1e-6)
        np.testing.assert_allclose(y[2000:4000],source(2000,500),atol=1e-6)
        self.start()
        np.testing.assert_equal(self.run_fx(100,6800),source(100,6800))

    def test_schedules_inside_audio_callback(self):
        self.start()
        self.run_fx(410)
        self.start(sync="beat",volumeSlot=2,volume=line(0,0))
        y=self.run_fx(210,410)
        np.testing.assert_equal(y[:90],source(90,410))
        np.testing.assert_equal(y[90:],0)
        self.assertFalse(self.fx.status()["pending"])

    def test_gate_attack_and_release(self):
        self.start(volume=[[0,1,"hold"],[.25,0,"hold"],[.5,1,"hold"],[1,1,"line"]],release=100,attack=50)
        y=self.fx.render(np.ones((1500,2),dtype="f"),0)
        self.assertAlmostEqual(float(y[549,0]),.5,places=4)
        self.assertAlmostEqual(float(y[1024,0]),.5,places=4)

    def test_history_rollover_and_hq(self):
        self.start(time=line(8,8),hq=True)
        y=self.run_fx(27000)
        np.testing.assert_allclose(y[4000:],source(23000),atol=1e-5)
        self.start(scratch=1,dc=True,hq=True,declick=True,compensate=True,attack=10)
        self.run_fx(300,27000)

    def test_invalid_requests_never_touch_current_state(self):
        self.start()
        original=self.fx.target
        for invalid in ({"bpm":0},{"timeSlot":36},{"volume":line(1,2)},{"time":line(1,float("nan"))},
                        {"dc":2},{"phase":True},{"time":[[0,0,"bad"],[1,0,"line"]]}):
            with self.assertRaises(ValueError):
                self.start(**invalid)
            self.assertIs(original,self.fx.target)

    def test_midi_only_on_request(self):
        port=Mock()
        port.get_ports.return_value=["Keys"]
        port.get_message.side_effect=[([144,60,127],0),([128,60,0],0),([144,23,22],0),None]
        with patch.dict(sys.modules,rtmidi=SimpleNamespace(MidiIn=lambda:port)):
            self.assertEqual(self.fx.control({"op":"ports"})["ports"],["Keys"])
            port.open_port.assert_not_called()
            self.fx.control({"midi":0})
            self.assertEqual(self.fx.control({"op":"status"})["notes"],[60])
            self.fx.control({"midi":-1})
            port.close_port.assert_called_once()

    def test_online_monitor_dry_capture_and_bypass(self):
        ctrl=PlaybackController(output_factory=lambda **kw:None)
        self.addCleanup(ctrl.close)
        ctrl._state=PlaybackState.PLAYING
        dry=source(1024)
        media=MediaRef(MediaSource.URL,"https://example.test/audio",duration=20)
        ctrl._active=SimpleNamespace(media=media,position=.1,eof=False,buffered_seconds=2,
                                    read=lambda frames:dry[:frames].tobytes(),stop=lambda:None)
        captures=[]
        ctrl.add_program_sink(lambda pcm,_:captures.append(np.asarray(pcm).copy()))
        ctrl.pulse.control({"set":settings(volume=line(.25,.25))})
        out=np.empty_like(dry)
        ctrl._render_ordinary_audio(out,len(out),None,None)
        np.testing.assert_allclose(out,dry*.25,atol=1e-6)
        np.testing.assert_equal(captures[0],dry)
        ctrl.pulse.control({"op":"off"})
        ctrl._render_ordinary_audio(out,len(out),None,None)
        np.testing.assert_allclose(out,dry,atol=1e-6)
        ctrl._active=None

    def test_eight_beat_downbeat_uses_audio_clock(self):
        self.start(beats=8)
        self.run_fx(2700)
        aligned = self.fx.control({"op":"align"})
        self.assertAlmostEqual(aligned["alignment"], -2.6)
        self.run_fx(1,2700)
        self.assertAlmostEqual(self.fx.status()["phase"], 0)

    def test_lost_scratch_gesture_resumes_automatically(self):
        self.start(scratch=.25)
        self.run_fx(800)
        self.fx._touch_time -= 5
        np.testing.assert_equal(self.run_fx(500,800),source(500,800))
