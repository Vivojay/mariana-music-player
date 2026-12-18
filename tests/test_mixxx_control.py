import sys
from collections import deque
from types import SimpleNamespace
from xml.etree import ElementTree

import pytest

from mariana import mixxx_control


def test_midi_exchange_reads_hardware_state(monkeypatch):
    events = deque()
    messages = []
    values = {20: 0, 22: 127, 23: 127, 25: 100, 26: 64}
    closed = []

    def send(message):
        messages.append(message)
        events.append((message, 0.0))  # Loopback can deliver Mariana its own message.
        _, number, value = message
        if number == 119:
            events.extend(([0xB1, control, current], 0.0) for control, current in values.items())
            events.append(([0xB1, number, value], 0.0))
        else:
            values[number] = value

    port = {"get_ports": lambda: ["Mariana Mixxx 4"], "open_port": lambda _index: None,
                "close_port": lambda: closed.append(True)}
    midi_in = SimpleNamespace(**port, get_message=lambda: events.popleft() if events else None)
    midi_out = SimpleNamespace(**port, send_message=send)
    monkeypatch.setitem(sys.modules, "rtmidi", SimpleNamespace(MidiIn=lambda: midi_in, MidiOut=lambda: midi_out))
    assert mixxx_control._exchange((20, 127))[20] == 127
    assert [message[1] for message in messages] == [119, 20, 119]

    values[20] = 0  # Simulate a pause clicked in Mixxx itself.
    assert mixxx_control._exchange(None)[20] == 0
    assert mixxx_control._exchange(None)[25] == 100
    assert len(closed) == 6


def test_mapping_lists_only_the_bridge_commands():
    mapping = mixxx_control._mapping()
    root = ElementTree.fromstring(mapping["Mariana-Mixxx.midi.xml"])
    assert root.findtext("info/name") == mixxx_control.MAPPING_NAME
    controls = root.findall("./controller/controls/control")
    assert {int(control.findtext("midino"), 16) for control in controls} == {20, 21, 22, 23, 24, 25, 26, 119}
    assert all(control.findtext("status") == "0xb0" for control in controls)


def test_missing_custom_bridge_never_falls_through_to_stock_midi(monkeypatch):
    from mariana import mixxx_deck_controls

    monkeypatch.setattr(mixxx_deck_controls, "native_alias", lambda _args: None)
    monkeypatch.setattr(mixxx_control, "_exchange", lambda _args: pytest.fail("unexpected MIDI fallback"))
    with pytest.raises(ValueError, match="native bridge"):
        mixxx_control.command(["play", "a"])
