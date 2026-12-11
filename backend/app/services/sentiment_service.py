"""Sentiment analysis service using a local Ollama model"""
import json
import logging
from typing import Dict, Any, Optional, List

import numpy as np
import requests

from app.core.config import settings

logger = logging.getLogger(__name__)

LABELS = ("positive", "neutral", "negative")

SYSTEM_PROMPT = (
    "You classify the sentiment of financial text for an investor. "
    "Answer positive, negative or neutral for the likely effect on the mentioned company's stock, "
    "and give your confidence from 0 to 1."
)

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "label": {"type": "string", "enum": list(LABELS)},
        "confidence": {"type": "number"},
    },
    "required": ["label", "confidence"],
}

COMPANY_PROMPT = (
    "List the publicly traded companies that the text names, with their stock ticker. "
    "Only companies actually named in the text. Use an empty list if there are none."
)

COMPANY_SCHEMA = {
    "type": "object",
    "properties": {
        "companies": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "ticker": {"type": "string"}},
                "required": ["name", "ticker"],
            },
        }
    },
    "required": ["companies"],
}

NEUTRAL = {'label': 'neutral', 'score': 0.0, 'confidence': 0.0, 'normalized_score': 0.0}


class SentimentAnalyzer:
    """Sentiment analysis for financial text through Ollama's chat API"""

    def __init__(self, base_url: Optional[str] = None, model_name: Optional[str] = None):
        self.base_url = (base_url or settings.OLLAMA_URL).rstrip("/")
        self.model_name = model_name or settings.OLLAMA_MODEL

    def _chat(self, system: str, text: str, schema: dict, model: Optional[str] = None) -> dict:
        """One Ollama chat call that must answer with JSON matching schema."""
        response = requests.post(
            f"{self.base_url}/api/chat",
            json={
                "model": model or self.model_name,
                "stream": False,
                "format": schema,
                "options": {"temperature": 0},
                "keep_alive": "30m",
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": text[:2000]},
                ],
            },
            timeout=(5, 120),
        )
        response.raise_for_status()
        return json.loads(response.json()["message"]["content"])

    def extract_companies(self, text: str) -> List[Dict[str, str]]:
        """Companies named in text with the ticker Ollama believes they trade under.

        Only a proposal: a human approves each name (see CompanyAlias). Raises like analyze_text.
        """
        answer = self._chat(COMPANY_PROMPT, text, COMPANY_SCHEMA, settings.OLLAMA_EXTRACT_MODEL)
        return [
            {"name": str(c["name"]).strip(), "ticker": str(c["ticker"]).strip().upper()}
            for c in answer["companies"]
        ]

    def analyze_text(self, text: str) -> Dict[str, Any]:
        """
        Analyze sentiment of text

        Returns a dict with label, score, confidence and normalized_score (-1 to 1).
        Raises if Ollama cannot be reached or answers badly, so callers do not store a
        fake neutral score for an article that was never analyzed.
        """
        if not text or not text.strip():
            return dict(NEUTRAL)

        answer = self._chat(SYSTEM_PROMPT, text, RESPONSE_SCHEMA)

        label = str(answer["label"]).lower()
        if label not in LABELS:
            raise ValueError(f"Ollama returned unknown label: {label!r}")
        confidence = min(max(float(answer["confidence"]), 0.0), 1.0)

        normalized_score = {"positive": confidence, "negative": -confidence}.get(label, 0.0)
        return {
            'label': label,
            'score': confidence,
            'confidence': confidence,
            'normalized_score': normalized_score
        }

    def analyze_article(
        self,
        title: str,
        description: Optional[str] = None,
        content: Optional[str] = None,
        title_weight: float = 0.4,
        description_weight: float = 0.35,
        content_weight: float = 0.25
    ) -> Dict[str, Any]:
        """
        Analyze sentiment of news article with weighted components

        Args:
            title: Article title
            description: Article description
            content: Article content
            title_weight: Weight for title sentiment
            description_weight: Weight for description sentiment
            content_weight: Weight for content sentiment

        Returns:
            Dictionary with overall sentiment analysis
        """
        sentiments = []
        weights = []

        # Analyze title
        if title:
            title_sentiment = self.analyze_text(title)
            sentiments.append(title_sentiment)
            weights.append(title_weight)

        # Analyze description
        if description:
            desc_sentiment = self.analyze_text(description)
            sentiments.append(desc_sentiment)
            weights.append(description_weight)

        # Analyze content (first 512 chars)
        if content:
            content_preview = content[:512]
            content_sentiment = self.analyze_text(content_preview)
            sentiments.append(content_sentiment)
            weights.append(content_weight)

        # Normalize weights
        total_weight = sum(weights)
        normalized_weights = [w / total_weight for w in weights]

        # Calculate weighted average
        weighted_score = sum(
            s['normalized_score'] * w
            for s, w in zip(sentiments, normalized_weights)
        )

        weighted_confidence = sum(
            s['confidence'] * w
            for s, w in zip(sentiments, normalized_weights)
        )

        # Determine overall label
        if weighted_score > 0.15:
            overall_label = 'positive'
        elif weighted_score < -0.15:
            overall_label = 'negative'
        else:
            overall_label = 'neutral'

        return {
            'label': overall_label,
            'score': weighted_score,
            'confidence': weighted_confidence,
            'normalized_score': weighted_score,
            'components': {
                'title': sentiments[0] if len(sentiments) > 0 else None,
                'description': sentiments[1] if len(sentiments) > 1 else None,
                'content': sentiments[2] if len(sentiments) > 2 else None
            }
        }

    def get_sentiment_summary(self, sentiments: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Get summary statistics for a list of sentiments

        Args:
            sentiments: List of sentiment analysis results

        Returns:
            Summary statistics
        """
        if not sentiments:
            return {
                'avg_score': 0.0,
                'median_score': 0.0,
                'std_score': 0.0,
                'positive_count': 0,
                'neutral_count': 0,
                'negative_count': 0,
                'total_count': 0,
                'positive_ratio': 0.0,
                'negative_ratio': 0.0
            }

        scores = [s['normalized_score'] for s in sentiments]
        labels = [s['label'] for s in sentiments]

        positive_count = labels.count('positive')
        neutral_count = labels.count('neutral')
        negative_count = labels.count('negative')
        total_count = len(sentiments)

        return {
            'avg_score': float(np.mean(scores)),
            'median_score': float(np.median(scores)),
            'std_score': float(np.std(scores)),
            'positive_count': positive_count,
            'neutral_count': neutral_count,
            'negative_count': negative_count,
            'total_count': total_count,
            'positive_ratio': positive_count / total_count if total_count > 0 else 0.0,
            'negative_ratio': negative_count / total_count if total_count > 0 else 0.0
        }


# Global instance (lazy created)
_sentiment_analyzer: Optional[SentimentAnalyzer] = None


def get_sentiment_analyzer() -> SentimentAnalyzer:
    """Get or create global sentiment analyzer instance"""
    global _sentiment_analyzer

    if _sentiment_analyzer is None:
        _sentiment_analyzer = SentimentAnalyzer()

    return _sentiment_analyzer
