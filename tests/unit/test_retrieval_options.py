"""The optional retrieval steps: freshness, query rewriting, reranking, conflicts."""

from datetime import UTC, datetime, timedelta

import pytest

from sentinel.retrieval.conflict import detect_conflicts
from sentinel.retrieval.freshness import apply_freshness_policy
from sentinel.retrieval.query_rewrite import STRATEGIES, apply_strategy, rewrite_domain
from sentinel.retrieval.reranker import LexicalOverlapReranker
from sentinel.schemas.documents import Chunk

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _chunk(name: str, text: str = "text", **fields) -> Chunk:
    return Chunk(id=f"{name}::chunk0", document_id=name, text=text, **fields)


def test_freshness_policies_prefer_what_they_name():
    new_blog = _chunk("blog", authority=0.1, timestamp=NOW)
    old_policy = _chunk("policy", authority=1.0, timestamp=NOW - timedelta(days=3650))

    def scores(policy):
        return apply_freshness_policy([new_blog, old_policy], [1.0, 1.0], policy, now=NOW)

    assert scores("no-preference") == [1.0, 1.0]
    assert scores("latest")[0] > scores("latest")[1]
    assert scores("highest-authority")[0] < scores("highest-authority")[1]
    with pytest.raises(ValueError, match="unknown freshness policy"):
        scores("newest")


def test_freshness_treats_undated_documents_as_one_half_life_old():
    chunks = [_chunk("undated"), _chunk("year-old", timestamp=NOW - timedelta(days=365))]
    undated, year_old = apply_freshness_policy(chunks, [1.0, 1.0], "latest", now=NOW)
    assert undated == pytest.approx(year_old)


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_every_rewrite_keeps_the_original_question_first(strategy):
    question = "What is the refund policy and how do I cancel?"
    assert apply_strategy(strategy, question)[0] == question


def test_rewrites_add_what_they_promise():
    assert "reimbursement" in apply_strategy("expansion", "refund window")[1]
    assert apply_strategy("decompose", "Who pays and who approves?")[1:] == ["Who pays", "who approves"]
    assert apply_strategy("decompose", "Who pays?") == ["Who pays?"]
    assert rewrite_domain("Is PTO paid?", {"PTO": "paid leave"})[1] == "Is paid leave paid?"
    with pytest.raises(ValueError, match="unknown query rewrite"):
        apply_strategy("magic", "question")


def test_reranker_scores_shared_words_higher():
    chunks = [_chunk("a", "office opening hours"), _chunk("b", "refund window for annual plans"), _chunk("c", "")]
    unrelated, related, empty = LexicalOverlapReranker().rerank("annual refund window", chunks)
    assert related > unrelated
    assert empty == 0.0


def test_conflicts_need_a_shared_subject_and_a_different_value():
    thirty = _chunk("a", "Annual plans can be refunded within 30 days of purchase")
    sixty = _chunk("b", "Annual plans can be refunded within 60 days of purchase")
    unrelated = _chunk("c", "The office in Berlin has 12 meeting rooms")

    signals = detect_conflicts([thirty, sixty, unrelated])
    assert [(s.chunk_id_a, s.chunk_id_b) for s in signals] == [("a::chunk0", "b::chunk0")]
    assert sorted(signals[0].differing_values) == ["30", "60"]
    assert detect_conflicts([thirty, _chunk("d", thirty.text)]) == []
