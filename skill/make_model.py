"""Writes ..\\alexa-skill-model.json (paste it into the developer console's JSON Editor).

Usage: python make_model.py [invocation name]     (default: google)
"""
import json
import os
import sys

from carriers import CARRIERS, intent_name

invocation = " ".join(sys.argv[1:]).strip().lower() or "google"

intents = [
    {"name": "AMAZON.CancelIntent", "samples": []},
    {"name": "AMAZON.HelpIntent", "samples": []},
    {"name": "AMAZON.StopIntent", "samples": ["that's all", "that's it", "goodbye", "never mind"]},
    {"name": "AMAZON.NavigateHomeIntent", "samples": []},
    {"name": "AMAZON.FallbackIntent", "samples": []},
    {"name": "AMAZON.RepeatIntent", "samples": ["say that again", "repeat that", "come again"]},
    {"name": "AMAZON.NoIntent", "samples": ["no thanks", "no thank you", "nope"]},
]
for c in CARRIERS:
    intents.append({
        "name": intent_name(c),
        "slots": [{"name": "query", "type": "AMAZON.SearchQuery"}],
        "samples": [f"{c} {{query}}"],
    })

# Catch-all for questions that don't start with one of the words above. A custom slot type with
# varied example values makes Alexa accept almost any phrase as the slot value.
anything_values = [
    "the weather tomorrow", "jupiter", "best way to cook a turkey", "president of france",
    "latest news about the stock market", "spelling of necessary", "lyrics of a song",
    "difference between a crocodile and an alligator", "recipe for chili with beans and beef",
    "time in tokyo right now", "convert three cups to milliliters", "population of canada",
    "fifty five times twelve", "funny joke about cats", "meaning of serendipity",
    "symptoms of a cold versus the flu", "distance from new york to los angeles in miles",
    "movies playing this weekend", "score of the last packers game", "fun fact",
    "something interesting about octopuses", "history of the roman empire in short",
    "ideas for dinner tonight with chicken and rice", "phone number format in germany",
    "the boiling point of water at high altitude", "tips for sleeping better",
    "a poem about autumn leaves", "summary of the book moby dick", "capital of australia",
    "how many teaspoons are in a tablespoon",
]
intents.append({
    "name": "AskAnythingIntent",
    "slots": [{"name": "phrase", "type": "ANYTHING"}],
    "samples": ["{phrase}"],
})

model = {
    "interactionModel": {
        "languageModel": {
            "invocationName": invocation,
            "intents": intents,
            "types": [{"name": "ANYTHING", "values": [{"name": {"value": v}} for v in anything_values]}],
        }
    }
}

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "alexa-skill-model.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(model, f, indent=2)
print(f"Wrote {os.path.normpath(out)}: invocation '{invocation}', {len(intents)} intents")
