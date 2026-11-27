"""AskGemini: an Alexa custom skill that passes spoken questions to Google Gemini.

Runs on 127.0.0.1:5001 behind an HTTPS reverse proxy (see README); Alexa calls https://<your host>/gemini.
Settings come from askgemini.env (loaded by run.ps1).
"""
import html
import logging
import os
import re
import threading
import time
from datetime import datetime

import requests
from flask import Flask
from flask_ask_sdk.skill_adapter import SkillAdapter
from ask_sdk_core.api_client import DefaultApiClient
from ask_sdk_core.dispatch_components import AbstractExceptionHandler, AbstractRequestHandler
from ask_sdk_core.skill_builder import CustomSkillBuilder
from ask_sdk_core.utils import get_slot_value, get_supported_interfaces, is_intent_name, is_request_type
from ask_sdk_model.interfaces.alexa.presentation.apl import RenderDocumentDirective
from ask_sdk_model.services.directive import Header, SendDirectiveRequest, SpeakDirective
from ask_sdk_model.ui import Image as CardImage, StandardCard

from carriers import by_intent
from screen import APL_DOCUMENT, find_image

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("askgemini")

API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest").strip()
USE_SEARCH = os.getenv("GEMINI_SEARCH", "1").strip() == "1"
THINKING_BUDGET = os.getenv("GEMINI_THINKING_BUDGET", "").strip()  # "" = model default, "0" = off
WAIT_SECONDS = float(os.getenv("GEMINI_WAIT", "6.5"))
FILLER = os.getenv("GEMINI_FILLER", "One moment.").strip()
HOME = os.getenv("HOME_LOCATION", "").strip()
SKILL_ID = os.getenv("GEMINI_SKILL_ID", "").strip()
SCREEN_IMAGES = os.getenv("GEMINI_SCREEN_IMAGES", "1").strip() == "1"  # Wikipedia pictures on Echo Show
HISTORY_TURNS = int(os.getenv("GEMINI_HISTORY_TURNS", "6"))
FALLBACK = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-flash-lite-latest").strip()
MODELS = [m for m in (MODEL, FALLBACK) if m]
PRIMARY_TIMEOUT = float(os.getenv("GEMINI_PRIMARY_TIMEOUT", "4.5"))  # seconds before giving up on MODEL
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

CARRIER_FOR_INTENT = by_intent()
# Said inside an open session, "ask google ..." arrives as part of the question.
INVOCATION_PREFIX = re.compile(r"^(alexa,?\s+)?(ask|tell|open)\s+(my\s+)?(google|gemini)\s+(to\s+|about\s+|if\s+)?", re.I)
ANSWER_LATER = re.compile(r"^(what'?s|what is|tell me|give me) (the|that|my) answer\b|^(is it|are you) (ready|done)", re.I)
IMAGE_LINE = re.compile(r"^\s*IMAGE:\s*(.*?)\s*$", re.I | re.M)
IMAGE_INSTRUCTION = (
    " After the answer, add one last line in exactly this form: IMAGE: <title>, where <title> is the "
    "English Wikipedia article title of the main person, place, thing, creature or work the answer is "
    "about, so a picture of it can be shown on screen. Write IMAGE: NONE when a picture would not help, "
    "for example for math, conversions, times, weather, advice or opinions. That line is not read aloud.")

# Answers that took longer than Alexa allows, kept per user until asked for ("what's the answer").
pending = {}
pending_lock = threading.Lock()


def system_prompt(want_image=False) -> str:
    where = f" The user lives in {HOME}; assume that location when a question depends on one." if HOME else ""
    return (
        "You are answering questions spoken to an Amazon Echo smart speaker; your reply is read aloud "
        "by text-to-speech. Reply in plain conversational American English: no markdown, bullet "
        "points, headings, tables, URLs, emoji or citation markers. Keep it short, one to three "
        "sentences, unless the user asks for detail, a list, a story or step-by-step instructions. "
        "Write numbers, units and abbreviations the way they should be spoken. The question came "
        "from speech recognition and may contain misheard words; interpret it sensibly rather than "
        f"literally. Today is {datetime.now():%A, %B %d, %Y}.{where}"
        + (" Your built-in knowledge is out of date. Always use Google Search for anything that can "
           "change over time: news, recent events, whether someone is alive, deaths, who holds an "
           "office, sports results, weather, prices, schedules, releases and store hours. Never say "
           "'as far as I know' about such things; search instead." if USE_SEARCH else "")
        + (IMAGE_INSTRUCTION if want_image else "")
    )


def split_image(text):
    """Separates the IMAGE: line from Gemini's answer. Returns (answer, subject or None)."""
    subjects = IMAGE_LINE.findall(text)
    answer = IMAGE_LINE.sub("", text).strip()
    subject = subjects[-1].strip(" .\"'") if subjects else ""
    return answer, (None if not subject or subject.upper() == "NONE" else subject)


def ask_gemini(history, question, want_image=False):
    contents = []
    for turn in history:
        contents.append({"role": "user", "parts": [{"text": turn["q"]}]})
        contents.append({"role": "model", "parts": [{"text": turn["a"]}]})
    contents.append({"role": "user", "parts": [{"text": question}]})
    gen = {"maxOutputTokens": 2048}
    if THINKING_BUDGET:
        gen["thinkingConfig"] = {"thinkingBudget": int(THINKING_BUDGET)}
    body = {"systemInstruction": {"parts": [{"text": system_prompt(want_image)}]}, "contents": contents, "generationConfig": gen}
    if USE_SEARCH:
        body["tools"] = [{"google_search": {}}]
    r = None
    for i, model in enumerate(MODELS):  # slow, busy (503) or out of quota (429): try the next model
        last = i == len(MODELS) - 1
        try:
            r = requests.post(URL.format(model=model), json=body, headers={"x-goog-api-key": API_KEY},
                              timeout=30 if last else PRIMARY_TIMEOUT)
        except requests.Timeout:
            log.warning("Gemini %s timed out", model)
            if last:
                raise
            continue
        if r.status_code not in (429, 500, 503):
            break
        log.warning("Gemini %s HTTP %s: %s", model, r.status_code,
                    (r.json().get("error", {}).get("message", "") if r.text.startswith("{") else r.text)[:200])
    if r.status_code == 429:
        return "Gemini says I've hit my usage limit for now. Try again in a minute."
    if r.status_code in (500, 503):
        return "Gemini is too busy right now. Try again in a minute."
    if r.status_code != 200:
        log.error("Gemini HTTP %s: %s", r.status_code, r.text[:500])
        return "Sorry, Gemini returned an error."
    data = r.json()
    cands = data.get("candidates") or []
    if not cands:
        log.warning("No candidates: %s", str(data)[:500])
        return "Gemini didn't give an answer to that one."
    searches = (cands[0].get("groundingMetadata") or {}).get("webSearchQueries") or []
    log.info("Model %s, searched: %s", model, "; ".join(searches) if searches else "no")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = " ".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    return text or "Gemini didn't give an answer to that one."


def for_speech(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\((?:https?://)?[^)]*\)", r"\1", text)  # markdown links -> their text
    text = re.sub(r"\s*https?://\S+", "", text)
    text = re.sub(r"\s*\[\d+(?:,\s*\d+)*\]", "", text)                  # citation markers [1]
    text = re.sub(r"^\s*[-*•]\s+", "", text, flags=re.M)               # bullets
    text = re.sub(r"^\s*#+\s*", "", text, flags=re.M)                  # headings
    text = text.replace("**", "").replace("__", "").replace("`", "").replace("*", "")
    text = re.sub(r"\s*\n+\s*", " ", text).strip()
    if len(text) > 6000:
        text = text[:6000].rsplit(". ", 1)[0] + "."
    return text


class Job(threading.Thread):
    """Asks Gemini in the background; on screen devices, then looks up a picture."""

    def __init__(self, history, question, want_image=False):
        super().__init__(daemon=True)
        self.history, self.question, self.want_image = history, question, want_image
        self.answer = None          # set as soon as Gemini has answered
        self.image = None           # {"url", "title"} when a picture was found
        self.done = threading.Event()
        self.started = time.monotonic()

    def run(self):
        subject = None
        try:
            self.answer, subject = split_image(ask_gemini(self.history, self.question, self.want_image))
        except requests.Timeout:
            self.answer = "Sorry, Gemini took too long to answer."
        except Exception:
            log.exception("Gemini call failed")
            self.answer = "Sorry, I couldn't reach Gemini."
        log.info("A (%.1fs): %s", time.monotonic() - self.started, self.answer[:300])
        if subject:
            t = time.monotonic()
            self.image = find_image(subject, timeout=2.5)
            log.info("Image for %r (%.1fs): %s", subject, time.monotonic() - t,
                     self.image["url"] if self.image else "none found")
        self.done.set()


def user_id(handler_input):
    return handler_input.request_envelope.context.system.user.user_id


def send_filler(handler_input):
    if not FILLER:
        return
    try:
        req_id = handler_input.request_envelope.request.request_id
        handler_input.service_client_factory.get_directive_service().enqueue(
            SendDirectiveRequest(header=Header(request_id=req_id), directive=SpeakDirective(speech=FILLER)))
    except Exception as e:  # not fatal: the answer still comes
        log.warning("Progressive response failed: %s", e)


def has_screen(handler_input):
    try:
        return get_supported_interfaces(handler_input).alexa_presentation_apl is not None
    except Exception:
        return False


def show(handler_input, answer, question, image):
    """Speaks the answer; puts it (and the picture) on the screen and in the Alexa app."""
    text = for_speech(answer)
    rb = handler_input.response_builder.speak(html.escape(text, quote=False))
    title = question[:1].upper() + question[1:]
    if image:
        rb.set_card(StandardCard(title=title[:100], text=text[:7000],
                                 image=CardImage(small_image_url=image["url"], large_image_url=image["url"])))
    else:
        rb.set_card(StandardCard(title=title[:100], text=text[:7000]))
    if has_screen(handler_input):
        rb.add_directive(RenderDocumentDirective(token="answer", document=APL_DOCUMENT, datasources={
            "answerData": {"question": title, "answer": text,
                        "image": image["url"] if image else "",
                        "caption": f"Image: Wikipedia, {image['title']}" if image else ""}}))
    # Leave the session open without a reprompt: the Echo listens once more for a follow-up,
    # then closes quietly if nothing is said.
    return rb.set_should_end_session(False).response


def reply(handler_input, answer, question, image=None):
    attrs = handler_input.attributes_manager.session_attributes
    history = attrs.get("history", [])
    history.append({"q": question, "a": answer})
    attrs["history"] = history[-HISTORY_TURNS:]
    attrs["last"] = {"q": question, "a": answer, "image": image}
    return show(handler_input, answer, question, image)


def wait_for_image(job):
    """Waits for the picture lookup only as long as Alexa's time limit allows."""
    if job.want_image:
        job.done.wait(timeout=max(0.0, WAIT_SECONDS - (time.monotonic() - job.started)))
    return job.image


def answer_question(handler_input, question):
    uid = user_id(handler_input)
    if ANSWER_LATER.search(question):
        with pending_lock:
            job = pending.get(uid)
        if job:
            job.join(timeout=WAIT_SECONDS)
            if job.answer is None:
                return handler_input.response_builder.speak("Still working on it. Ask me again in a few seconds.") \
                    .ask("Say: what's the answer.").response
            with pending_lock:
                pending.pop(uid, None)
            return reply(handler_input, job.answer, job.question, job.image)

    log.info("Q: %s", question)
    history = handler_input.attributes_manager.session_attributes.get("history", [])
    job = Job(history, question, want_image=SCREEN_IMAGES and has_screen(handler_input))
    job.start()
    job.join(timeout=1.5)
    if job.answer is None:
        send_filler(handler_input)
        job.join(timeout=max(0.0, WAIT_SECONDS - (time.monotonic() - job.started)))
    if job.answer is None:
        with pending_lock:
            pending[uid] = job
        log.info("Answer not ready in time; parked for later")
        return handler_input.response_builder.speak("Gemini is still thinking about that. Say, what's the answer, in a few seconds.") \
            .ask("Say: what's the answer.").response
    return reply(handler_input, job.answer, question, wait_for_image(job))


class LaunchHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_request_type("LaunchRequest")(handler_input)

    def handle(self, handler_input):
        return handler_input.response_builder.speak("Gemini here. What's your question?").ask("What would you like to know?").response


class QuestionHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        if not is_request_type("IntentRequest")(handler_input):
            return False
        name = handler_input.request_envelope.request.intent.name
        return name in CARRIER_FOR_INTENT or name == "AskAnythingIntent"

    def handle(self, handler_input):
        name = handler_input.request_envelope.request.intent.name
        rest = (get_slot_value(handler_input, "phrase" if name == "AskAnythingIntent" else "query") or "").strip()
        question = rest if name == "AskAnythingIntent" else f"{CARRIER_FOR_INTENT[name]} {rest}".strip()
        question = INVOCATION_PREFIX.sub("", question).strip() or question
        if not rest:
            return handler_input.response_builder.speak("Sorry, I didn't catch the question. What would you like to know?") \
                .ask("What would you like to know?").response
        return answer_question(handler_input, question)


class RepeatHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.RepeatIntent")(handler_input)

    def handle(self, handler_input):
        last = handler_input.attributes_manager.session_attributes.get("last")
        if not last:
            return handler_input.response_builder.speak("There's nothing to repeat yet. What's your question?").ask("What's your question?").response
        return show(handler_input, last["a"], last["q"], last.get("image"))


class HelpHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.HelpIntent")(handler_input)

    def handle(self, handler_input):
        return handler_input.response_builder.speak(
            "Ask me anything, and I'll pass it to Google Gemini. For example: how far away is Jupiter. "
            "You can ask follow-up questions while I'm listening. Say stop when you're done.").ask("What's your question?").response


class StopHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return (is_intent_name("AMAZON.StopIntent")(handler_input) or is_intent_name("AMAZON.CancelIntent")(handler_input)
                or is_intent_name("AMAZON.NoIntent")(handler_input) or is_intent_name("AMAZON.NavigateHomeIntent")(handler_input))

    def handle(self, handler_input):
        return handler_input.response_builder.speak("Okay.").set_should_end_session(True).response


class FallbackHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.FallbackIntent")(handler_input)

    def handle(self, handler_input):
        return handler_input.response_builder.speak("Sorry, I didn't get that. Try starting with what, who, how, or tell me.") \
            .ask("What's your question?").response


class SessionEndedHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_request_type("SessionEndedRequest")(handler_input)

    def handle(self, handler_input):
        return handler_input.response_builder.response


class ErrorHandler(AbstractExceptionHandler):
    def can_handle(self, handler_input, exception):
        return True

    def handle(self, handler_input, exception):
        log.exception("Skill error: %s", exception)
        return handler_input.response_builder.speak("Sorry, something went wrong.").response


sb = CustomSkillBuilder(api_client=DefaultApiClient())
if SKILL_ID:
    sb.skill_id = SKILL_ID
for h in (LaunchHandler(), QuestionHandler(), RepeatHandler(), HelpHandler(), StopHandler(),
          FallbackHandler(), SessionEndedHandler()):
    sb.add_request_handler(h)
sb.add_exception_handler(ErrorHandler())

app = Flask(__name__)
SkillAdapter(skill=sb.create(), skill_id=SKILL_ID or "unset", app=app).register(app=app, route="/")

if __name__ == "__main__":
    if not API_KEY:
        log.warning("GEMINI_API_KEY is empty; fill it in askgemini.env and restart")
    log.info("AskGemini starting: model %s, search %s, skill id %s", MODEL, USE_SEARCH, SKILL_ID or "(not set)")
    app.run(host="127.0.0.1", port=5001, threaded=True)
