"""Screen output for Echo Show devices: a picture from Wikipedia and the APL layout that shows it."""
import logging

import requests

log = logging.getLogger("askgemini")

WIKI_API = "https://en.wikipedia.org/w/api.php"
# Wikimedia asks API clients to identify themselves with a descriptive User-Agent.
HEADERS = {"User-Agent": "AskGemini/1.1 (Alexa skill; https://github.com/ferrellsl/AskGemini)"}
THUMB_SIZE = 800


def _page_image(params, timeout):
    params = {"action": "query", "format": "json", "formatversion": 2, "redirects": 1,
              "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": THUMB_SIZE, **params}
    r = requests.get(WIKI_API, params=params, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    for page in (r.json().get("query") or {}).get("pages") or []:
        thumb = page.get("thumbnail") or {}
        if thumb.get("source", "").startswith("https://"):
            return {"url": thumb["source"], "title": page.get("title", "")}
    return None


def find_image(subject, timeout=2.5):
    """Main picture of the Wikipedia article on `subject`, or of the best search hit. None if none."""
    try:
        # Exact article title first (redirects followed), then a search when the title has no picture
        # (misspelled, a disambiguation page, or no lead image).
        return (_page_image({"titles": subject}, timeout / 2)
                or _page_image({"generator": "search", "gsrsearch": subject, "gsrlimit": 1}, timeout / 2))
    except Exception as e:
        log.warning("Wikipedia image lookup for %r failed: %s", subject, e)
        return None


# Screen layout (APL). Data comes from the "answerData" datasource (not "payload": a parameter named payload gets the whole datasources object): question, answer, image (URL or ""),
# caption. Sizes adapt to the screen: Echo Show 5 is 960x480, Show 8/10 1280x800, Show 15 1920x1080.
APL_DOCUMENT = {
    "type": "APL",
    "version": "1.6",
    "theme": "dark",
    "mainTemplate": {
        "parameters": ["answerData"],
        "items": [{
            "type": "Container",
            "width": "100vw",
            "height": "100vh",
            "paddingLeft": "4vw",
            "paddingRight": "4vw",
            "paddingTop": "4vh",
            "paddingBottom": "3vh",
            "items": [
                {
                    "type": "Text",
                    "text": "${answerData.question}",
                    "fontSize": "${viewport.width > 1000 ? '26dp' : '20dp'}",
                    "color": "#9AA0A6",
                    "maxLines": 2,
                    "paddingBottom": "2vh",
                },
                {
                    "type": "Container",
                    "direction": "row",
                    "grow": 1,
                    "shrink": 1,
                    "items": [
                        {
                            "type": "Container",
                            "when": "${answerData.image != ''}",
                            "width": "38vw",
                            "height": "100%",
                            "paddingRight": "3vw",
                            "items": [
                                {
                                    "type": "Image",
                                    "source": "${answerData.image}",
                                    "width": "100%",
                                    "grow": 1,
                                    "scale": "best-fit",
                                    "align": "top",
                                },
                                {
                                    "type": "Text",
                                    "text": "${answerData.caption}",
                                    "fontSize": "14dp",
                                    "color": "#80868B",
                                    "maxLines": 1,
                                    "paddingTop": "1vh",
                                },
                            ],
                        },
                        {
                            "type": "ScrollView",
                            "grow": 1,
                            "shrink": 1,
                            "height": "100%",
                            "item": {
                                "type": "Text",
                                "text": "${answerData.answer}",
                                "fontSize": "${viewport.width > 1000 ? '32dp' : '24dp'}",
                                "lineHeight": 1.3,
                                "color": "#FFFFFF",
                            },
                        },
                    ],
                },
                {
                    "type": "Text",
                    "text": "Answer from Google Gemini",
                    "fontSize": "14dp",
                    "color": "#5F6368",
                    "paddingTop": "1vh",
                },
            ],
        }],
    },
}
