# AskGemini

An Alexa custom skill that passes your spoken questions to Google Gemini and reads the answer aloud on your Echo.  On Show devices you also get a transcript
and imagery from Wikipedia:

> **"Alexa, ask Google how far away is Jupiter."**
> *"Right now, Jupiter is about 474 million miles away from Earth…"*
> **"Why is it so big?"**
> *"Jupiter got so big because it formed in the colder outer region of the early solar system…"*

Amazon and Google don't make their assistants work together, so this is a small, self-hosted bridge. You run the backend on your own computer, behind your own HTTPS address. The skill stays private to your Amazon account (development mode); nothing is published to the Alexa Skills Store.

## Features

- **Ask in one go**, "Alexa, ask Google *who wrote Moby Dick*", or open a conversation with "Alexa, open Google".
- **Follow-up questions** work while the Echo is still listening, with context ("why is *it* so big?").
- **Current information** through Google Search grounding: weather, news, sports scores, recent events. This needs a paid (Tier 1) Gemini API key; see [Costs](#costs).
- **Fits Alexa's 8-second limit.** A fast primary model with automatic fallback to a second model when the first is busy or slow. "One moment" is spoken while waiting. If an answer still takes too long, say **"what's the answer"** a few seconds later to hear it.
- **"Say that again"** repeats the last answer. Answers are cleaned of markdown, links and citation markers before being spoken.
- **Pictures on Echo Show.** On devices with a screen, the answer appears as text next to a picture of what you asked about (a planet, a person, a dog breed, a painting…), taken from Wikipedia. Speakers without a screen just hear the answer. The answer and picture also appear in the Alexa app's activity history.

You can't use "OK Google" as the wake word: Echo devices only respond to Amazon's own wake words. You start every request with "Alexa, ask Google…" (or whatever invocation name you choose).

## What you need

- A computer that stays on: Windows with Python 3.12+. The code is plain Python, so it also runs on Linux or macOS if you start `skill/app.py` your own way.
- An **HTTPS address with a publicly trusted certificate** (e.g. Let's Encrypt) that reaches that computer. Alexa refuses self-signed certificates. A free DuckDNS name plus [Caddy](https://caddyserver.com/) works well (see below).
- A **Gemini API key** from [Google AI Studio](https://aistudio.google.com/apikey), **upgraded to the paid Tier 1**.

> **The free API tier probably won't give you what you want.** It refuses Google Search, so Gemini can only answer from its training data. It will confidently tell you things that are out of date. Asked which member of a band recently died, the free setup replied that "they're all still living" about a guitarist who had just died; the same question with search gave the right answer. Questions about the weather, news or scores don't work at all. For a single household, Tier 1 costs pennies a month or less (see [Costs](#costs)).
- A free **Amazon developer account** (same login as your Alexa account) at the [Alexa developer console](https://developer.amazon.com/alexa/console/ask).

## Setup

### 1. Backend

```powershell
git clone https://github.com/ferrellsl/AskGemini.git D:\AskGemini
cd D:\AskGemini
.\install.ps1          # elevated PowerShell; or: .\install.ps1 -Python "C:\Program Files\Python312\python.exe"
```

This creates a Python virtual environment, an `askgemini.env` settings file and a scheduled task, **AskGemini**, that runs the backend as SYSTEM at startup on `127.0.0.1:5001`. Edit `askgemini.env`:

- `GEMINI_API_KEY`: your key.
- `HOME_LOCATION`: your town, so "what's the weather tomorrow" knows where you are.
- `GEMINI_SEARCH=0` if your key is on the free tier (see [Costs](#costs)).

Then `Start-ScheduledTask AskGemini`. Output goes to `askgemini.log`.

### 2. HTTPS reverse proxy

Alexa must reach the backend over HTTPS on port 443. With Caddy, add a route to your site in the Caddyfile and forward port 443 on your router to this computer:

```
your-name.duckdns.org {
	handle_path /gemini {
		reverse_proxy localhost:5001
	}
	handle {
		respond 404
	}
}
```

Caddy gets a Let's Encrypt certificate automatically. The backend only listens on 127.0.0.1, so don't open port 5001 itself. Every request is checked for Amazon's signature, so only Alexa can use the endpoint.

### 3. Alexa skill

1. In the [Alexa developer console](https://developer.amazon.com/alexa/console/ask), click **Create Skill**. Name it, for example, "Google", with locale **English (US)**. Choose experience **Other** → model **Custom** → hosting **Provision your own** → **Start from scratch**.
2. Go to **Interaction Model → JSON Editor**, drag in `alexa-skill-model.json`, then **Save** and **Build skill**.
3. Go to **Endpoint → HTTPS**:
   - Default Region: `https://your-name.duckdns.org/gemini`
   - Certificate: *"My development endpoint has a certificate from a trusted certificate authority"*. Then **Save**.
4. Copy the **Skill ID** from the Endpoint page into `GEMINI_SKILL_ID` in `askgemini.env` and restart the task:
   `Stop-ScheduledTask AskGemini; Start-ScheduledTask AskGemini`.
5. For Echo Show screens: go to **Interfaces**, turn on **Alexa Presentation Language**, click **Save**, then **Build skill** again. You can skip this step if you only have speakers without screens.
6. On the **Test** tab, set testing to **Development**. Type "ask google how far away is jupiter" to try it. It now also works on every Echo signed in to your Amazon account.

### Changing the invocation name

The model is generated with "google" as the invocation name. For something else:

```powershell
cd skill
..\venv\Scripts\python.exe make_model.py gemini
```

Then load the new `alexa-skill-model.json` in the JSON Editor and rebuild.

## How it works

Alexa's free-text slot type (`AMAZON.SearchQuery`) needs at least one fixed word in front of the slot in every sample utterance, and that word is left out of what the skill receives. So "why is the sky blue" would arrive as "is the sky blue". To keep questions whole, the model has one intent per common opening word (`what`, `why`, `how`, `tell`, …; listed in `skill/carriers.py`), and the backend puts the word back. A catch-all intent with a custom slot type picks up questions that start any other way.

The backend (`skill/app.py`, Flask + the Alexa Skills Kit SDK for Python) sends the question, the last few question/answer pairs and a short system prompt to the Gemini `generateContent` REST API. The system prompt asks for short, plain spoken answers, gives today's date and your location, and tells Gemini to use search for anything that may have changed. The log shows which model answered and what it searched for.

On devices with a screen, Gemini is also asked to name the Wikipedia article that best illustrates its answer, on a last line that isn't spoken (`skill/screen.py`). The backend looks up that article's main image through the Wikipedia API (no key needed), allowing for redirects and falling back to a search. It then sends an APL screen layout with the answer and the picture, along with a card for the Alexa app. When nothing pictureable fits, such as math or weather questions, the screen shows the text alone. The picture lookup adds about half a second and is skipped if it would push the answer past Alexa's time limit.

## Costs

- **Alexa:** free. Skills in development mode don't need certification.
- **Gemini:** the free API tier covers plain questions, but it refuses Google Search grounding ("quota exceeded"). Without search, Gemini answers from its training data, so it can't answer about recent events, and it may tell you outdated things. Use the free tier only for trying the skill out. With a paid **Tier 1** key, tokens are billed per request. A spoken question and answer is only a few thousand tokens at most, so with the default Lite model a hundred questions a month costs a few cents at most. Google's [pricing page](https://ai.google.dev/gemini-api/docs/pricing) currently lists a monthly allowance of free grounded searches for Gemini 3.x models, far more than one household asks. Check the current numbers, and set a budget alert on the Google Cloud project to be safe.

## Settings (`askgemini.env`)

| Setting | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | | Your Gemini API key |
| `GEMINI_SKILL_ID` | | Your skill's ID; requests from other skills are rejected |
| `HOME_LOCATION` | | Your town, for local questions |
| `GEMINI_MODEL` | `gemini-flash-lite-latest` | Primary model |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.5-flash` | Used when the primary errors, is busy or is slow |
| `GEMINI_PRIMARY_TIMEOUT` | `3.5` | Seconds before giving up on the primary |
| `GEMINI_SEARCH` | `1` | Google Search grounding (needs a paid key) |
| `GEMINI_THINKING_BUDGET` | | `0` turns thinking off where the model allows |
| `GEMINI_WAIT` | `6.5` | Seconds before saying "ask me for the answer in a moment" |
| `GEMINI_FILLER` | `One moment.` | Spoken while waiting (empty for none) |
| `GEMINI_HISTORY_TURNS` | `6` | Exchanges remembered for follow-ups |
| `GEMINI_SCREEN_IMAGES` | `1` | Wikipedia pictures on Echo Show screens (`0` for text only) |

## License

MIT. See [LICENSE](LICENSE). Not affiliated with Amazon or Google; Alexa, Echo, Google and Gemini are trademarks of their owners.
