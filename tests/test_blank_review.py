"""Single-agent review parsing with deterministic offline responses."""

import pytest

from abl_demo.agents import BaseAgent
from abl_demo.bus import PeerBus
from abl_demo.protocol import AgentID, Proposal, Vote
from abl_demo.providers import MockProvider


@pytest.mark.parametrize(
    "response, expected_vote",
    [
        pytest.param("", Vote.ABSTAIN, id="empty"),
        pytest.param(" \t\r\n ", Vote.ABSTAIN, id="whitespace"),
        pytest.param("\u2003\u00a0", Vote.ABSTAIN, id="unicode-whitespace"),
        pytest.param("no concern", Vote.APPROVE, id="no-concern"),
        pytest.param(" \tno concern\r\n ", Vote.APPROVE, id="padded-no-concern"),
        pytest.param("REJECT: unsafe", Vote.REJECT, id="reject-prefix"),
        pytest.param("reject: unsafe", Vote.REJECT, id="lowercase-reject"),
        pytest.param("A concern: rEjEcT this change", Vote.REJECT, id="reject-substring"),
    ],
)
def test_challenge_classifies_review_text(response, expected_vote):
    bus = PeerBus()
    provider = MockProvider({"[borea|challenge]": response})
    agent = BaseAgent(AgentID.BOREA, "Review synthetic proposals.", provider, bus)
    proposal = Proposal(
        proposer=AgentID.AURORA,
        summary="Sort fictional inventory",
        rationale="Keep the sample organized.",
    )

    challenge = agent.challenge(proposal)

    assert challenge.vote is expected_vote
    assert challenge.reasoning == response
    assert challenge.proposal_id == proposal.id
    assert challenge.challenger is AgentID.BOREA
    assert len(bus.transcript) == 1
    assert bus.transcript[0].topic == "challenges"
    assert bus.transcript[0].payload is challenge
