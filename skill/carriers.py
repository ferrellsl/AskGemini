"""Opening words for questions.

Alexa's free-text slot (AMAZON.SearchQuery) has to follow at least one fixed word in each sample
utterance, and that word is left out of the slot value. So each word below gets an intent of its
own, and the handler puts the word back in front of the rest of the question.
Used by both app.py and make_model.py; rerun make_model.py after editing this list.
"""
import re

CARRIERS = [
    "what", "what's", "who", "who's", "whose", "whom", "why", "how", "how's",
    "when", "when's", "where", "where's", "which",
    "is", "are", "was", "were", "am", "isn't", "aren't",
    "can", "could", "do", "does", "did", "don't", "will", "would", "should", "shall",
    "has", "have", "had", "may", "might", "must",
    "tell", "explain", "define", "describe", "give", "find", "compare", "translate",
    "calculate", "convert", "write", "list", "name", "suggest", "recommend", "help",
    "spell", "summarize", "show", "play", "make", "let's", "please",
    "i", "i'm", "my", "if", "in", "on", "at", "for", "the", "a", "an", "there",
    "say", "any", "anything", "hey", "okay", "so", "and", "but", "also",
]


def intent_name(carrier: str) -> str:
    return "Ask_" + re.sub(r"[^a-z]", "", carrier.lower())


def by_intent() -> dict:
    out = {}
    for c in CARRIERS:
        assert intent_name(c) not in out, f"two carriers share intent {intent_name(c)}"
        out[intent_name(c)] = c
    return out
