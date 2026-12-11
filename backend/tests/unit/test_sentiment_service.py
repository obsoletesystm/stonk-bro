"""Ollama-backed sentiment analyzer: parsing, errors, and article weighting."""
import json
from unittest.mock import MagicMock, patch

import pytest

from app.services.sentiment_service import SentimentAnalyzer


def _ollama(label, confidence):
    resp = MagicMock()
    resp.json.return_value = {"message": {"content": json.dumps({"label": label, "confidence": confidence})}}
    return resp


def analyzer():
    return SentimentAnalyzer(base_url="http://x", model_name="m")


def test_positive_and_negative_scores_have_sign():
    with patch("app.services.sentiment_service.requests.post", side_effect=[_ollama("positive", 0.9), _ollama("negative", 0.8)]):
        assert analyzer().analyze_text("up")["normalized_score"] == pytest.approx(0.9)
        assert analyzer().analyze_text("down")["normalized_score"] == pytest.approx(-0.8)


def test_confidence_is_clamped():
    with patch("app.services.sentiment_service.requests.post", return_value=_ollama("positive", 7)):
        assert analyzer().analyze_text("x")["confidence"] == 1.0


def test_empty_text_is_neutral_without_calling_ollama():
    with patch("app.services.sentiment_service.requests.post") as post:
        assert analyzer().analyze_text("  ")["label"] == "neutral"
    post.assert_not_called()


def test_unknown_label_raises():
    with patch("app.services.sentiment_service.requests.post", return_value=_ollama("great", 0.5)):
        with pytest.raises(ValueError):
            analyzer().analyze_text("x")


def test_ollama_down_raises_not_fake_neutral():
    with patch("app.services.sentiment_service.requests.post", side_effect=ConnectionError("down")):
        with pytest.raises(ConnectionError):
            analyzer().analyze_text("x")


def test_article_is_weighted_average_of_parts():
    # title 0.4 * 1.0 + description 0.35 * -1.0, weights renormalized over 0.75
    with patch("app.services.sentiment_service.requests.post", side_effect=[_ollama("positive", 1.0), _ollama("negative", 1.0)]):
        r = analyzer().analyze_article(title="t", description="d")
    assert r["normalized_score"] == pytest.approx((0.4 - 0.35) / 0.75)


def test_company_extraction_uses_its_own_model():
    with patch("app.services.sentiment_service.requests.post", return_value=_company_answer()) as post:
        companies = analyzer().extract_companies("Apple beats estimates")
    assert companies == [{"name": "Apple", "ticker": "AAPL"}]
    assert post.call_args.kwargs["json"]["model"] == "llama3.2:3b"


def _company_answer():
    resp = MagicMock()
    resp.json.return_value = {"message": {"content": json.dumps({"companies": [{"name": "Apple", "ticker": "aapl"}]})}}
    return resp
