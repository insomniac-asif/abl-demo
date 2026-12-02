"""Deterministic replay and defensive transcript list coverage."""

import pytest

from abl_demo.bus import PeerBus
from abl_demo.protocol import AgentID, Message


@pytest.fixture
def bus(monkeypatch):
    timestamps = iter([1000.1234, 1000.5, 1001.9876])

    def message_at_fake_time(**kwargs):
        return Message(**kwargs, created_at=next(timestamps))

    monkeypatch.setattr("abl_demo.bus.Message", message_at_fake_time)
    return PeerBus()


def test_replay_preserves_publication_order_and_format(bus):
    bus.publish(AgentID.AURORA, "proposals", "sample proposal")
    bus.publish(AgentID.BOREA, "challenges", "sample review")
    bus.publish(AgentID.LIS, "decisions", "sample decision")

    expected = (
        "1000.123  aurora  proposals\n"
        "1000.500   borea  challenges\n"
        "1001.988     lis  decisions"
    )
    assert bus.replay() == expected
    assert bus.replay() == expected


def test_replay_is_empty_before_publication(bus):
    assert bus.replay() == ""


def test_transcript_list_is_isolated_from_caller_mutation(bus):
    first = bus.publish(AgentID.AURORA, "proposals", "sample proposal")
    second = bus.publish(AgentID.BOREA, "challenges", "sample review")
    transcript = bus.transcript
    assert transcript == [first, second]

    transcript.clear()

    assert bus.transcript == [first, second]
    third = bus.publish(AgentID.LIS, "decisions", "sample decision")
    assert transcript == []
    assert bus.transcript == [first, second, third]
