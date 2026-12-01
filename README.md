# Jarvis
Ai assistant how deal with emotions of the users'

A voice-first desktop assistant for Sri Lankan students: it talks with you in
English, Sinhala and Singlish, notices how you feel, helps you study and work,
and only acts on your PC in ways it can check and you can undo. A self-study
research project built with free tools only.

## The idea in one picture

```mermaid
flowchart LR
    You(["You: voice, keyboard, later gestures"]) --> Hear["Hear and understand: Whisper, language, emotion, topic"]
    Hear --> Manage["Keep the conversation together: character, empathy, threads, memory"]
    Manage --> Brain["Think: free LLMs with fallback"]
    Brain <--> Skills["Skills: Study, Visualise, Data, Research, News, Friend"]
    Skills --> Gate["Act safely: safety gate, your click for risky actions"]
    Brain --> Answer(["Answer: voice, Jarvis window, phone"])
```

Jarvis is **one core plus skills**. The core holds the research:

1. **Emotion-aware replies** in an assistant that actually acts on a
   computer.
2. **Understanding Sinhala and Singlish**, measured, with a consented Sri
   Lankan speech set labelled for emotion, intent and language.
3. **Verified and safe actions:** Jarvis reports what it checked, not what
   it hopes happened, and a misheard word can never confirm a risky action.

The skills are what it helps with day to day, each built on the same safe
tool system.

**Read more:** [how it works](docs/ARCHITECTURE.md) (diagrams, models,
theory) · [roadmap and build order](docs/ROADMAP.md) ·
[implementation plan](docs/IMPLEMENTATION_PLAN.md) (step-by-step build
guide) · [decisions](docs/DECISIONS.md) · [dev log](docs/DEVLOG.md) ·
[languages](docs/LANGUAGES.md) · [measuring speech recognition](eval/README.md)
· [how to ask Jarvis to open a visual lesson or worked problem](docs/HOW_TO_ASK.md)

## Status

**Built and running on the laptop:** spoken conversation with push-to-talk in
English, Sinhala and Tamil; the character and empathy modes; the greeting;
YouTube and Bing by voice in any wording; palm to pause; PC tools behind a
safety gate; news, weather, research and checked maths; the app window with
maps, the board and visual lessons; moving to a new PC. **The ML parts (Adhi's):** the
intent model (level 1 trained, level 2 next), the empathy learner and the
emotion model (frames built and tested; the learner, labels and classifier
are his: [empathy](docs/TRAINING_EMPATHY.md), [emotion](docs/TRAINING_EMOTION.md)).
Measurements: [docs/RESULTS.md](docs/RESULTS.md).

## What works now

- **Talk to it**: hold Right Ctrl, speak, let go. Whisper transcribes, a free
  LLM answers, and Jarvis speaks the reply sentence by sentence while the rest
  is still being written.
- **Its own voice and character**: a British Kokoro voice (Lewis) with a light
  studio effects chain, and a written personality in `config/persona.toml`:
  calm, precise, a step ahead, honest, addressing you as "sir" now and then.
  No cloned voices; Jarvis says it's an AI if you ask.
- **Greets like a person**: a time-of-day greeting the first time each day,
  "Welcome back" after a break, just "Yes, sir?" within the same session.
- **Empathy modes**: logical, balanced or supportive. Say "be more direct" or
  "be gentler", or type `/empathy supportive`. Jarvis counts your feedback
  ("thanks", "too long", interrupting him) per mode, for the empathy learner
  (`/empathy stats`).
- **How you sound** (off until enabled): a speech emotion model beside
  Whisper; a hedged hint to the LLM only when it's sure; `/mood <label>` to
  correct it (features only, never audio).
- **Natural timing**: a short "mm, one moment" only when a reply is slow.
- **Trusted Study skill**: a packaged, declarative `SKILL.md` adds reviewed
  tutoring guidance on maths and teaching turns. A skill can only remove
  tools from the normal offer; every remaining action still uses the same
  registry, safety gate and confirmation rules.
- **Three languages**: English, Sinhala, Tamil. "Switch to Tamil",
  "සිංහලෙන් කතා කරන්න", or `/lang si`. Each language has its own speech
  model and voice.
- **Interrupt it**: press push-to-talk while it's speaking (barge-in),
  `Ctrl+Alt+M` to mute replies, `Ctrl+Alt+K` to stop everything.
- **Free LLMs with fallback**: Groq (OpenAI's open gpt-oss-120b and gpt-oss-20b,
  about 0.2 s to the first word), Gemini, OpenRouter's free router, local Ollama.
- **Measured from day one**: every stage is timed in `logs/`; scripts to
  record test sentences and score Whisper models (WER/CER).
- **Acts on the PC, safely**: "open Notepad", "turn the volume down", "take a
  screenshot", "set a timer for 25 minutes", "write a note: exam on Friday",
  "undo that". Every action goes through a safety gate (only listed tools,
  checked arguments, only Jarvis's folder); deleting asks you to click, and
  only moves files to Jarvis's recycle folder. Logged in `logs/actions-*.jsonl`.
- **YouTube and Bing in any words**: "pull up YouTube", "lofi sindu tikak
  danna", "play the anime one".
- **Bounded public web reading (optional)**: with a `TAVILY_API_KEY`, a Bing
  search also gives Jarvis up to five validated results. Choose one by number
  and Jarvis summarizes the selected source through a no-tools, untrusted-data
  pass. With no key, the existing Bing-only behavior is unchanged; keyless
  provider access must be enabled explicitly in settings.
- **The news, with its own take**: "what's the latest news in Sri Lanka?",
  "any space news today?", "show me the news map". The latest headlines
  (GDELT worldwide, Ada Derana, EconomyNext, Daily News, BBC), briefed with
  sources, then a labelled "My take", balanced on politics; a world map of
  the stories by theme. A country's news comes from its own feeds, or Jarvis
  says plainly that none came back.
- **Weather**: "will it rain in Kaduwela this week?", "weather in Chennai
  and Mumbai", "any cyclones near Sri Lanka?", "show me the weather map".
  Open-Meteo forecasts for any place (now, the next 24 hours, up to 16 days),
  compared with the usual rain for those dates over the last 10 years; GDACS
  storm and flood alerts; Sri Lanka's monsoon season as background; then
  Jarvis's labelled view. Ask for the daily rainfall map for 16 Sri Lankan
  towns, alerts and rain radar. **The layered weather map**, including Sri Lanka
  by default ("show me the world's weather",
  "weather map of India", "show the wind"): temperature, clouds, rain, wind
  (moving streaks), humidity and pressure over the whole world, every
  country's numbers at its capital, the next 48 hours with a play button,
  NASA's satellite clouds and storm alerts (`docs/WEATHER_MAP.md`).
- **Research and study**: Wikipedia and research papers with real references
  ("find papers on Sinhala speech recognition"); maths worked out and checked
  by SymPy, hints first ("help me integrate x squared sin x"). **The board**:
  while Jarvis explains, the working shows in his window: formulas (KaTeX),
  each SymPy-checked result, and graphs of y = f(x) ("explain the Gaussian
  distribution on the board").
- **Visual lessons**: after explaining, Jarvis offers "Want me to show it?";
  say yes (or "show me", "visualise it") and he teaches it step by step while
  his window shows each step: tested simulations (entropy in a gas, waves,
  a pendulum, projectiles, circuits, Fourier series, fields, orbits, lenses),
  3D graphs, diagrams and Wikipedia pictures, picked for what each step
  needs. "next", "again", "pause", "continue", or the buttons.
- **MATLAB**: "solve y'' + 0.5y' + 4y = 0 in MATLAB and plot it". Jarvis
  writes the code and puts it on the board; you click Run; MATLAB runs it
  without a window and its output and figures show on the board, and Jarvis
  explains them. It finds MATLAB (R2019a or newer) on C: or D:, else GNU
  Octave (free, from octave.org); `[matlab] engine = "octave"` uses Octave even
  when MATLAB is there, and `[matlab] path` names the program if it's somewhere
  else (config/settings.local.toml). Code that reaches the system, files or the internet is refused
  before you're asked.
- **Memory across sessions**: Jarvis and Friday keep dated conversations locally,
  retrieve relevant earlier work and preferences, and can find October records
  when the transcript was saved. Say "what did we discuss in October?" or use
  `/memory October 2026`; `/forget` clears the searchable archive. This provides
  context for reasoning. A separate small neural preference model trains locally
  after completed exchanges and shares its guidance across answering models;
  `/learning` shows its progress. The answering LLM's weights remain unchanged
  ([memory and learning guide](docs/MEMORY.md)).
- **A stand-in when the internet is weak** (research, Adhi's): Jarvis keeps
  the timeless answers the language models gave (text only, on the laptop)
  and, when no model can be reached or none has started after 6 seconds,
  answers from them and says so. Version 1 finds the same question asked
  before. Version 2's student-training pipeline is scaffolded; `train_student()`
  still needs implementation. A trained student is adopted only if it beats
  version 1 on conversations it never saw ([the guide](docs/TRAINING_STANDIN.md); `/standin`).
- **Maps you can talk to**: "show Sri Lanka and zoom in", "zoom out",
  "leave the map": the news or weather map in his window moves when asked.
- **Jarvis as an app**: the desktop icon opens Jarvis in a window of his own
  (no tabs or address bar; the console stays minimized): the orb listening,
  thinking and speaking (gold for Jarvis, teal for Friday), captions, the
  conversation, actions, timers, the latest news, the news and weather maps
  inside the window, and a box to type to him. Clicking the icon again brings
  the window back; closing it stops Jarvis.
- **Moves with you to a new PC**: `uv run jarvis --carry-out` packs his
  memory, your notes and your trained model into one file; setup on the new
  PC offers to bring it in, and Jarvis greets you on the new computer.
- **Take it apart with your hand**: "show me a car taken apart" (a sports
  car, supercar, electric, hybrid or 4x4, a tuk-tuk, a motorcycle, scooter,
  bicycle or an engine; "a Prius" or "a Lamborghini" bring up the type
  they're built like) and his window shows it in 3D; open your hand to
  take it apart, a fist to put it back, point and pinch at a part and Jarvis
  explains it; two hands zoom, a peace sign shows the next model
  ([how](docs/EXPLORE.md)).
- **Double clap** (`[clap] enabled = true` or `/clap on`): clap twice and
  Jarvis says "Yes, sir?" and listens until you pause, without the key.
  Ignored while he speaks; it never confirms or cancels anything.
  `scripts/clap_test.py` tunes it to your claps.
- **Palm to pause**: hold your right palm up to stop Jarvis talking or pause
  its video (`/camera on`).

## Coming next

The intent model's level 2, the empathy learner and the emotion model
(Adhi's ML parts); "Hey Jarvis" and double-clap to wake it; calling Jarvis
from your phone; plots and data analysis; more hand gestures. All free,
private by default, and planned in the [roadmap](docs/ROADMAP.md).

## Setup on Windows

1. **Get the code** into a folder outside OneDrive, on any drive, e.g.
   `D:\Projects\Jarvis`:
   ```powershell
   D:
   cd \Projects
   git clone https://github.com/Adirc7/Jarvis
   ```
   On a drive other than C:, setup offers to keep the big downloads (package
   cache, Python, Whisper and Ollama models) on that drive too, in
   `D:\Projects\.cache`. Jarvis needs roughly 6 GB, plus 2.5 GB with Ollama.
   No Git? Install it with `winget install Git.Git`, or use Code → Download
   ZIP on GitHub (right-click the ZIP → Properties → Unblock, then extract).
2. **Double-click `Setup Jarvis.cmd`** in the Jarvis folder. It:
   - installs uv, which fetches Python 3.12 and every package (the CUDA
     libraries too if it finds an NVIDIA GPU), plus the Visual C++ runtime if
     it's missing;
   - downloads the voices and the hand-tracking model;
   - opens `.env` in Notepad for your free LLM keys: Gemini
     (https://aistudio.google.com/apikey) and Groq (https://console.groq.com/keys);
   - asks about your push-to-talk key (some new laptops have a Copilot key
     where Right Ctrl used to be; then you press the key you want instead);
   - runs the unit tests, creates the shortcuts, and offers a hardware check
     (mic, speakers, camera, GPU, voices).

   The first run downloads a few GB. If a step fails, fix what it says and run
   it again; finished steps are skipped. Options: `"Setup Jarvis.cmd" -NoTamil`
   skips the Tamil voice (about 1 GB of torch), `-NoGpu` skips CUDA.
3. **Double-click Jarvis** on the desktop (or `Start Jarvis.cmd`). His window
   opens; hold the push-to-talk key, speak, let go, or type in the window.
   "Jarvis (console)" in the Start menu shows the console too; "Jarvis (text
   chat)" is the typing-only version.

Optional, for answers without internet: install Ollama from
https://ollama.com and run setup again; it offers to download `qwen3:4b`.

**Update:** `scripts\update.cmd` (or `git pull`, then `Setup Jarvis.cmd` again).

**Moving to a new PC:**
1. On the old PC: `uv run jarvis --carry-out`. It puts one file on the
   Desktop, `Jarvis-carry-<PC>-<date>.zip`: his memory (your name, the facts
   you asked him to keep, the recent conversation, the PCs he has run on),
   your notes, your own training sentences and the intent model, and your
   push-to-talk key. Not your API keys (add `--with-keys` for those; then keep
   the file private and delete it once it's moved), not your voice
   recordings, not the other PC's microphone and speaker choices.
2. On the new PC: clone Jarvis and put the file on its Desktop or in
   Downloads, then double-click `Setup Jarvis.cmd`. It installs what that
   PC's hardware needs (CUDA only with an NVIDIA card) and offers to bring the
   file in (or run `uv run jarvis --carry-in <file>` yourself). Nothing is
   overwritten quietly: what was there is kept as `*.before-carry`, and the
   memory of both is merged.
3. Start Jarvis: he notices the new computer and says so.

**Settings for this computer** (push-to-talk key, audio devices, Whisper
model) go in `config/settings.local.toml`: same format as
`config/settings.toml`, only the lines you change. It isn't committed, so
updates never overwrite it. Change the push-to-talk key any time with
`uv run python scripts/choose_key.py`.

<details>
<summary>Manual setup (what the script does)</summary>

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv sync --all-extras
uv run python scripts/download_models.py
copy .env.example .env
notepad .env
```
</details>

## Run

```powershell
uv run jarvis --voice                           # talk to Jarvis (hold the push-to-talk key)
uv run jarvis                                   # text chat
uv run jarvis --window                          # bring up the window of the Jarvis already running
uv run jarvis --voice --no-env --no-open-window --no-ollama --no-hotkey  # isolated local voice check
uv run jarvis --carry-out                       # pack him up for a new PC (see Setup)
uv run python scripts/smoke_test.py --show      # check mic, camera, GPU, models, voices
uv run python scripts/voice_preview.py --play   # hear the candidate voices
uv run pytest                                   # unit tests (no hardware needed)
uv run python -m jarvis.telemetry                # latency summary of the newest session
```

Measuring speech recognition (see `eval/README.md`):

```powershell
uv run python scripts/record_eval_set.py eval/sentences_en.txt --lang en
uv run python scripts/eval_stt.py --lang en --model small --model large-v3-turbo
```

Use **Windows Terminal** for Sinhala and Tamil text; the old console can't draw
these scripts properly.

## Settings worth knowing

Put your own values for `settings.toml` in `config/settings.local.toml` (see
Setup); edit the other files directly.

| File | Setting | What it does |
|---|---|---|
| `config/settings.toml` | `[hotkeys] push_to_talk` | key to hold while speaking (`ctrl_r`, `f9`, ...); `scripts/choose_key.py` sets it |
| | `[stt] model` | Whisper model: `small`, `large-v3-turbo`, ... |
| | `[tts] speed` | `0.9` = slower, calmer voice |
| | `[voice_style]` | the effects chain; `enabled = false` for the raw voice |
| `config/languages.toml` | `tts_voice` | which voice each language uses |
| | `[greeting] same_session_minutes` | talk again within this time and Jarvis carries on without greeting (15) |
| `config/persona.toml` | `address` | how Jarvis addresses you now and then: `"sir"`, your name, or `""` |
| | `user_name` | your name, if you want Jarvis to use it (empty = no name) |
| | `[personality]`, `[speaking_style]` | Jarvis's character; edit freely |
| | `[empathy] default` | starting empathy mode |

## Project layout

```
Setup Jarvis.cmd   one-click setup (runs scripts/setup_windows.ps1)
Start Jarvis.cmd   starts voice mode (runs scripts/run_jarvis.cmd)
config/            settings.toml, languages.toml, persona.toml
                   (+ settings.local.toml: this computer only, not committed)
src/jarvis/
  app.py           request pipeline, voice loop, hotkeys
  persona.py       character sheet -> instructions for the LLM
  greeting.py      greetings that follow sessions, not restarts
  bus.py           event bus (threads -> asyncio queues)
  state.py         shared state + cancel tokens
  language.py      language switching rules
  telemetry.py     JSONL logging, p50/p95 summaries
  agent/llm.py     free providers with fallback
  voice/           capture (push-to-talk), stt (Whisper), tts (Kokoro/Piper/MMS),
                   effects, player, sink (streams replies to speech), text_split
  evaluation/      WER/CER scoring
  perception/ tools/ proactive/ memory/   later phases
scripts/           setup_windows, run_jarvis, choose_key, smoke_test, download_models,
                   voice_preview, record_eval_set, eval_stt
assets/            shortcut icon
eval/              test sentences (recordings stay local)
docs/              ARCHITECTURE.md, ROADMAP.md, IMPLEMENTATION_PLAN.md,
                   DECISIONS.md, LANGUAGES.md, DEVLOG.md
state/, logs/      kept on this computer only (not committed)
```

## Privacy

Audio is only kept while the push-to-talk key is held, and only in memory;
nothing is saved unless you run the evaluation recorder. Free hosted LLM tiers
may use prompts to improve their products, so don't send passwords or private
files through them. Ollama keeps everything on your laptop.

## Licences

Jarvis's own code has no licence chosen yet. Some libraries it uses are
GPL-3.0 (piper-tts, pedalboard), which matters only if you distribute Jarvis
under a different licence. Model licences: Kokoro Apache-2.0, the Sinhala
Piper voice MIT, MMS-TTS CC-BY-NC 4.0 (non-commercial).
