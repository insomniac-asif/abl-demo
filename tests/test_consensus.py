"""Consensus protocol: the core guarantee of the system."""

from unittest.mock import Mock

import pytest

from abl_demo.consensus import ConsensusManager
from abl_demo.orchestrator import Collective
from abl_demo.protocol import ALL_AGENTS, AgentID, Challenge, Proposal, Vote
from abl_demo.providers import MockProvider


def _proposal() -> Proposal:
    return Proposal(proposer=AgentID.AURORA, summary="do a thing", rationale="because")


@pytest.mark.parametrize("proposer", ALL_AGENTS)
def test_unanimous_approval_executes(proposer):
    p = Proposal(proposer=proposer, summary="do a thing", rationale="because")
    challenges = [
        Challenge(p.id, peer, Vote.APPROVE, "fine")
        for peer in ALL_AGENTS
        if peer != proposer
    ]
    tiebreaker = Mock(return_value=False)
    decision = ConsensusManager(tiebreaker=tiebreaker).evaluate(p, challenges)
    assert decision.proposal_id == p.id
    assert decision.votes == {peer: Vote.APPROVE for peer in ALL_AGENTS}
    assert decision.approved is True
    assert decision.unanimous is True
    assert decision.escalated_to_human is False
    tiebreaker.assert_not_called()


def test_single_reject_deadlocks_and_withholds_without_tiebreaker():
    p = _proposal()
    challenges = [
        Challenge(p.id, AgentID.BOREA, Vote.APPROVE, "fine"),
        Challenge(p.id, AgentID.LIS, Vote.REJECT, "contradicts precedent"),
    ]
    decision = ConsensusManager(tiebreaker=None).evaluate(p, challenges)
    assert decision.approved is False
    assert decision.escalated_to_human is True


@pytest.mark.parametrize("replying_peers", [(), (AgentID.BOREA,), (AgentID.LIS,)])
def test_missing_replies_are_not_consent(replying_peers):
    p = _proposal()
    challenges = [
        Challenge(p.id, peer, Vote.APPROVE, "ok") for peer in replying_peers
    ]
    decision = ConsensusManager(tiebreaker=None).evaluate(p, challenges)
    assert decision.votes == {
        peer: Vote.APPROVE if peer == p.proposer or peer in replying_peers else Vote.ABSTAIN
        for peer in ALL_AGENTS
    }
    assert decision.approved is False
    assert decision.unanimous is False
    assert decision.escalated_to_human is True


@pytest.mark.parametrize("human_approved", [False, True])
def test_human_tiebreaker_decides_deadlock(human_approved):
    p = _proposal()
    challenges = [
        Challenge(p.id, AgentID.BOREA, Vote.APPROVE, "fine"),
        Challenge(p.id, AgentID.LIS, Vote.REJECT, "no"),
    ]
    tiebreaker = Mock(return_value=human_approved)
    decision = ConsensusManager(tiebreaker=tiebreaker).evaluate(p, challenges)
    assert decision.approved is human_approved
    assert decision.unanimous is False
    assert decision.escalated_to_human is True
    tiebreaker.assert_called_once_with(p, {
        AgentID.AURORA: Vote.APPROVE,
        AgentID.BOREA: Vote.APPROVE,
        AgentID.LIS: Vote.REJECT,
    })


def test_proposer_implicitly_approves():
    p = _proposal()
    decision = ConsensusManager(tiebreaker=None).evaluate(p, [])
    assert decision.votes[AgentID.AURORA] is Vote.APPROVE


def test_explicit_abstention_is_not_consent():
    p = _proposal()
    challenges = [
        Challenge(p.id, AgentID.BOREA, Vote.APPROVE, "fine"),
        Challenge(p.id, AgentID.LIS, Vote.ABSTAIN, "uncertain"),
    ]
    decision = ConsensusManager().evaluate(p, challenges)
    assert decision.votes[AgentID.LIS] is Vote.ABSTAIN
    assert decision.approved is False
    assert decision.unanimous is False
    assert decision.escalated_to_human is True


@pytest.mark.parametrize("lis_replied", [False, True])
def test_duplicate_approval_counts_as_one_peer(lis_replied):
    p = _proposal()
    reply = Challenge(p.id, AgentID.BOREA, Vote.APPROVE, "fine")
    # Both re-delivery and a new message from Borea still represent one peer.
    challenges = [reply, reply, Challenge(p.id, AgentID.BOREA, Vote.APPROVE, "fine")]
    if lis_replied:
        challenges.append(Challenge(p.id, AgentID.LIS, Vote.APPROVE, "consistent"))
    decision = ConsensusManager().evaluate(p, challenges)
    assert decision.votes == {
        AgentID.AURORA: Vote.APPROVE,
        AgentID.BOREA: Vote.APPROVE,
        AgentID.LIS: Vote.APPROVE if lis_replied else Vote.ABSTAIN,
    }
    assert decision.approved is lis_replied
    assert decision.unanimous is lis_replied
    assert decision.escalated_to_human is not lis_replied


@pytest.mark.parametrize("replies, expected", [
    ((Vote.REJECT, Vote.APPROVE), Vote.REJECT),
    ((Vote.APPROVE, Vote.REJECT), Vote.REJECT),
    ((Vote.ABSTAIN, Vote.APPROVE), Vote.ABSTAIN),
    ((Vote.APPROVE, Vote.ABSTAIN), Vote.ABSTAIN),
    ((Vote.REJECT, Vote.ABSTAIN), Vote.REJECT),
    ((Vote.ABSTAIN, Vote.REJECT), Vote.REJECT),
])
def test_duplicate_replies_cannot_erase_dissent(replies, expected):
    p = _proposal()
    challenges = [
        Challenge(p.id, AgentID.BOREA, vote, "review") for vote in replies
    ] + [Challenge(p.id, AgentID.LIS, Vote.APPROVE, "consistent")]
    decision = ConsensusManager().evaluate(p, challenges)
    assert decision.votes[AgentID.BOREA] is expected
    assert decision.approved is False
    assert decision.unanimous is False
    assert decision.escalated_to_human is True


def test_reply_for_another_proposal_does_not_supply_a_missing_vote():
    p = _proposal()
    challenges = [
        Challenge("another-proposal", AgentID.BOREA, Vote.APPROVE, "stale"),
        Challenge(p.id, AgentID.LIS, Vote.APPROVE, "consistent"),
    ]
    decision = ConsensusManager().evaluate(p, challenges)
    assert decision.votes[AgentID.BOREA] is Vote.ABSTAIN
    assert decision.approved is False
    assert decision.unanimous is False
    assert decision.escalated_to_human is True


def test_unrelated_replies_cannot_veto_three_valid_approvals():
    p = _proposal()
    challenges = [
        Challenge(p.id, AgentID.BOREA, Vote.APPROVE, "fine"),
        Challenge(p.id, AgentID.LIS, Vote.APPROVE, "consistent"),
        Challenge("another-proposal", AgentID.BOREA, Vote.REJECT, "stale"),
        Challenge(p.id, "outsider", Vote.REJECT, "not a peer"),
        Challenge(p.id, AgentID.AURORA, Vote.REJECT, "self-reply"),
    ]
    decision = ConsensusManager().evaluate(p, challenges)
    assert decision.votes == {peer: Vote.APPROVE for peer in ALL_AGENTS}
    assert decision.approved is True
    assert decision.unanimous is True
    assert decision.escalated_to_human is False


@pytest.mark.parametrize("human_approved", [False, True])
def test_missing_vote_requires_explicit_human_decision(human_approved):
    p = _proposal()
    challenges = [Challenge(p.id, AgentID.BOREA, Vote.APPROVE, "fine")]
    tiebreaker = Mock(return_value=human_approved)
    decision = ConsensusManager(tiebreaker=tiebreaker).evaluate(p, challenges)
    assert decision.approved is human_approved
    assert decision.unanimous is False
    assert decision.escalated_to_human is True
    tiebreaker.assert_called_once_with(p, {
        AgentID.AURORA: Vote.APPROVE,
        AgentID.BOREA: Vote.APPROVE,
        AgentID.LIS: Vote.ABSTAIN,
    })


@pytest.mark.parametrize("timed_out_peer", [AgentID.BOREA, AgentID.LIS])
def test_peer_timeout_stops_round_before_a_decision(monkeypatch, timed_out_peer):
    provider = MockProvider()

    def complete(system, prompt):
        if f"[{timed_out_peer.value}|challenge]" in prompt:
            raise TimeoutError("synthetic peer timeout")
        return "no concern"

    monkeypatch.setattr(provider, "complete", complete)
    tiebreaker = Mock(return_value=True)
    collective = Collective(provider=provider, tiebreaker=tiebreaker)
    with pytest.raises(TimeoutError, match="synthetic peer timeout"):
        collective.run_round("do a thing")
    assert not any(m.topic == "decisions" for m in collective.bus.transcript)
    assert collective.lis.memory == []
    tiebreaker.assert_not_called()


@pytest.mark.parametrize("missing_peer", ALL_AGENTS)
def test_missing_peer_refuses_round_before_proposing(missing_peer):
    tiebreaker = Mock(return_value=True)
    collective = Collective(provider=MockProvider(), tiebreaker=tiebreaker)
    del collective._agents[missing_peer]
    with pytest.raises(RuntimeError, match="all three peers must be online"):
        collective.run_round("do a thing")
    assert collective.bus.transcript == []
    assert collective.lis.memory == []
    tiebreaker.assert_not_called()
