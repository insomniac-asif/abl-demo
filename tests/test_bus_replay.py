"""Deterministic replay and defensive transcript list coverage."""

from functools import partial

import abl_demo.bus as bus_module
from abl_demo.bus import PeerBus
from abl_demo.protocol import AgentID, Message


def test_replay_preserves_publication_order_and_format(monkeypatch):
    bus = PeerBus()
    messages = []
    for sender, topic, payload, timestamp in (
        (AgentID.AURORA, "proposals", "sample proposal", 1000.1234),
        (AgentID.BOREA, "challenges", "sample review", 1000.5),
        (AgentID.LIS, "decisions", "sample decision", 1000.5),
        (AgentID.AURORA, "updates", "sample update", 999.9876),
    ):
        # publish() looks up Message in the bus module; keep the real envelope.
        monkeypatch.setattr(bus_module, "Message", partial(Message, created_at=timestamp))
        message = bus.publish(sender, topic, payload)
        assert message.created_at == timestamp
        messages.append(message)

    # Timestamps round to three decimals; sender names align right in six columns.
    # Tied timestamps and a clock rollback must preserve publication order.
    expected = (
        "1000.123  aurora  proposals\n"
        "1000.500   borea  challenges\n"
        "1000.500     lis  decisions\n"
        "999.988  aurora  updates"
    )
    assert bus.transcript == messages
    assert bus.replay() == expected
    assert bus.transcript == messages
    assert bus.replay() == expected
    assert bus.transcript == messages


def test_replay_is_empty_before_publication():
    bus = PeerBus()
    assert bus.replay() == ""
    assert bus.transcript == []


def test_transcript_list_is_isolated_from_caller_mutation(monkeypatch):
    monkeypatch.setattr(bus_module, "Message", partial(Message, created_at=2000.0))
    bus = PeerBus()
    foreign = Message(AgentID.LIS, "external", "fictional entry", created_at=2001.0)
    empty_transcript = bus.transcript
    empty_transcript.append(foreign)
    assert bus.transcript == []
    assert bus.replay() == ""

    first = bus.publish(AgentID.AURORA, "proposals", "sample proposal")
    second = bus.publish(AgentID.BOREA, "challenges", "sample review")
    assert empty_transcript == [foreign]
    original_replay = bus.replay()
    transcript = bus.transcript
    assert transcript == [first, second]

    # Exercise list-container isolation without requiring deep copies of messages.
    transcript.append(foreign)
    assert bus.transcript == [first, second]
    transcript[0] = foreign
    assert bus.transcript == [first, second]
    transcript[:] = [foreign]
    assert bus.transcript == [first, second]
    transcript.clear()
    assert bus.transcript == [first, second]
    assert bus.replay() == original_replay

    third = bus.publish(AgentID.LIS, "decisions", "sample decision")
    assert transcript == []
    assert bus.transcript == [first, second, third]
