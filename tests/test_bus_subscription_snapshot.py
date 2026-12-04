"""Subscriptions added during delivery start with the next publication."""

from abl_demo.bus import PeerBus
from abl_demo.protocol import AgentID, Message


def test_subscriptions_during_publish_take_effect_on_next_publish():
    bus = PeerBus()
    seen: list[tuple[str, Message]] = []

    def first_handler(msg: Message) -> None:
        assert bus.transcript[-1] is msg
        seen.append(("first", msg))
        if msg.payload == "one":
            bus.subscribe("topic", AgentID.LIS, lambda m: seen.append(("late", m)))

    bus.subscribe("topic", AgentID.BOREA, first_handler)
    bus.subscribe("topic", AgentID.AURORA, lambda m: seen.append(("sender", m)))
    bus.subscribe("topic", AgentID.LIS, lambda m: seen.append(("original", m)))

    first = bus.publish(AgentID.AURORA, "topic", "one")
    assert seen == [("first", first), ("original", first)]

    second = bus.publish(AgentID.AURORA, "topic", "two")
    assert seen == [
        ("first", first),
        ("original", first),
        ("first", second),
        ("original", second),
        ("late", second),
    ]
    assert bus.transcript == [first, second]
