"""The Dashboard's Ollama line: up with both models, up without one, or not answering."""
from unittest.mock import MagicMock, patch

import pytest
import requests

from app.api.v1.endpoints.health import ollama_status
from app.core.config import settings

BOTH = [settings.OLLAMA_MODEL, settings.OLLAMA_EXTRACT_MODEL]


@pytest.mark.parametrize("names, status", [(BOTH, "healthy"), (BOTH[:1], "model missing"), ([], "model missing")])
def test_both_models_must_be_pulled(names, status):
    reply = MagicMock(json=lambda: {"models": [{"name": n} for n in names]})
    with patch("requests.get", return_value=reply):
        assert ollama_status() == status


def test_no_answer_is_unreachable():
    with patch("requests.get", side_effect=requests.ConnectionError()):
        assert ollama_status() == "unreachable"
