# Dev log

One entry per work session: what you did, what you measured, what's next.
Future you (and anyone reading the repo) will thank you.

## 2026-10-10: Phase 0 scaffold

- Project structure, config files, event bus, shared state, telemetry,
  kill switch, free LLM fallback, language switching (en/si/ta).
- 43 unit tests passing. Text chat checked end to end against a local
  OpenAI-compatible test server (streaming, tool calls, Sinhala/Tamil replies,
  kill switch, telemetry summary).
- Smoke test written. Its Whisper and MediaPipe parts are checked against the
  library APIs (MediaPipe 1.1, faster-whisper 1.2) but have not run on real
  hardware yet.

## 2026-10-17: Phase 1 voice loop

- Push-to-talk capture, Whisper transcription with the language escape hatch,
  sentence streaming, three TTS engines, effects chain, player with
  barge-in, mute, voice mode (`uv run jarvis --voice`).
- Evaluation tools: WER/CER scoring, test sentence recorder, Whisper
  comparison script, voice preview script.
- 77 unit and pipeline tests passing, including real Kokoro synthesis.
- Measured in the build container (CPU, fake STT/LLM): Kokoro synthesis
  real-time factor about 0.4; first audio 0.66 s after transcription.
- Not yet run on the laptop with a real mic, speakers and GPU.

**Next (on the laptop):**
1. `scripts/smoke_test.py --show` (English, then Sinhala or Tamil).
2. `uv run jarvis --voice` and have a conversation; then
   `python -m jarvis.telemetry` on the session log and note p50/p95 for
   `turn.stt_done`, `turn.first_token`, `turn.first_audio`.
3. Record 20 sentences per language and compare Whisper models with
   `scripts/eval_stt.py`.

## 2026-10-17: Emotion awareness added to the roadmap

- New Phase 1.5: speech emotion model beside Whisper, emotion passed to the
  LLM as context, corrections become labels, small classifier tuned on my
  voice. No LLM fine-tuning. Plan in ROADMAP.md, reasoning in DECISIONS D14.

## 2026-10-17: Character, empathy modes, fillers

- `config/persona.toml`: Jarvis's personality, speaking style, honesty
  limits, current abilities; local date and time added to every prompt.
- Empathy modes (logical, balanced, supportive) via `/empathy` or phrases
  like "be more direct"; supportive mode slows the voice.
- Thinking fillers, pre-rendered per language, only when a reply is slow.
- Roadmap: empathy modes, improvement ladder, human-like goals, light memory
  (Phase 2.5). Decisions D15–D17. 89 tests passing.

## 2026-10-18: Literature review and research priorities

- Reviewed 23 papers: desktop agents, voice and gesture, Sri Lankan speech,
  emotion recognition, empathetic agents, bandit personalisation,
  proactivity, human-likeness, wellbeing and regulation.
- Six gaps found; three are strong enough to be the report's contribution.
- Roadmap updated: quick wins (verified vs claimed completion, study
  measures, feedback-only empathy bandit) and big bets (emotion context in
  the agent, Sri Lankan emotional speech set). Decision D18.

## 2026-10-20: Ready to install on the laptop

- `Setup Jarvis.cmd`: one double-click installs uv, Python 3.12, the
  packages (CUDA only with an NVIDIA GPU), the Visual C++ runtime if
  missing, models, `.env`, the push-to-talk key, tests, desktop and Start menu
  shortcuts, and offers the hardware check. Decision D19.
- `Start Jarvis.cmd` / the desktop shortcut: voice mode, reopened in Windows
  Terminal when available so Sinhala and Tamil display.
- `config/settings.local.toml` for this computer's settings;
  `scripts/choose_key.py` picks the push-to-talk key by pressing it and
  refuses keys you type with, Windows/Copilot keys and media keys.
- Project on a drive other than C: (my C: is nearly full): setup checks free
  space and offers to keep uv's cache, Python, and the Whisper and Ollama
  models in a `.cache` folder next to the project, via user environment
  variables (UV_CACHE_DIR, UV_PYTHON_INSTALL_DIR, HF_HOME, OLLAMA_MODELS).
- Checks done in the build container: Windows-only wheel resolution for
  all 83 packages, no default-encoding file access, the setup script run
  under PowerShell 7 (success, missing key, saved key and failed install
  paths). 123 tests passing.
- Not yet run on real Windows: the `.cmd` launchers, shortcuts, Notepad step
  and GPU detection.

**Next:** install on the laptop, then the Phase 1 checks listed on 2026-10-17.

## 2026-10-20: Calling Jarvis from the phone added to the roadmap

- Phase 1.6: an internet call from a page on the phone (WebRTC, Tailscale
  when away), hold-to-talk first, hands-free later. No phone number: not free,
  likely foreign, and phone-line audio hurts Whisper. Decision D20.
- Starts once voice mode works on the laptop.

## 2026-10-20: Greeting, world news map, and intent

- Next in Phase 1: a short startup greeting (varied, daily, in the last
  language used).
- Phase 1.6 now includes the Jarvis window; Phase 1.7: world news on a map
  from GDELT, opened only when asked, summaries grounded in fetched articles.
- Research priority 6 and decision D21: measure how well the LLM understands
  Sri Lankan and code-mixed commands with a JSON test set, then train a
  small classifier only where it fails. The emotional speech set gets intent
  labels too.
- Translation as a bridge: compare direct Sinhala/Tamil, understand-in-
  English-reply-in-Sinhala, and full translation on the intent test set
  (accuracy, latency, naturalness).
- Reply language follows the speaker with a confidence gate (sure: switch;
  maybe: ask once; unsure: stay). Decision D22. Dataset clips get language
  labels too.
- Grammar baseline for mixed speech: action last plus helper words
  (karanna, ganna); the trained model must beat it. Dataset plan: text
  first, recorded subset, LLM paraphrases for training only.
- Research scope narrowed to English, Sinhala and Singlish (D23): Tanglish
  dropped, Tamil only with a Tamil-speaking helper. Tamil stays in the app.
- Recording plan: round 1 (me, English/Sinhala/Singlish templates), then
  intents, then consenting friends; Moratuwa text datasets for the text
  side; Whisper LoRA fine-tune once a few hours of speech exist. Recorder
  gained `--set` (Singlish folder) and never overwrites clips. 125 tests.
- Compared with an assembled agent (Hermes Agent, Honcho memory, ElevenLabs
  voice): borrow MCP tools, skill files and Telegram for Phase 2; keep our
  own Windows voice core, free and local.
- Added OpenAI's open gpt-oss-120b (Groq free tier) as a fifth provider,
  with per-provider options (reasoning_effort low for faster speech); Gemma
  4 E2B noted as an Ollama option. Telegram planned as an optional channel
  per user. 127 tests.

## 2026-10-20: Roadmap reorganised as core plus skills; Phase 2 planned

- Roadmap now starts with a build order, then core phases, then skills
  (Study, Visualise, Data, Research, News, Friend), then data collection.
  The news map moved from Phase 1.7 into the News skill; Phase 1.6 now
  includes the Jarvis window. Decision D24.
- Phase 2 planned in detail: threat model, the gate, four risk tiers, allowed
  and private folders, recycle-folder deletes, untrusted content, code
  runner, spoken confirmation, action log and undo, first tools, skills,
  build steps, and a safety test set (zero unsafe actions). Decision D25.
- "Ask first" actions are confirmed only by a click; voice can cancel but
  never confirm, so speech errors can only make Jarvis more careful.
- Confirmation box gains tick boxes per item, up to three alternative
  actions and "Something else..." (typed, sent back through the gate).
  Button labels come from the tool call, not the LLM.
- Topic switching planned (D26): router with confidence per turn, threads
  parked and resumed, focused context, distress override, and answers
  labelled checked, sourced or general knowledge.
- Long-conversation notice: once per thread, with "summarise and start
  fresh", "new chat" or "keep going", and a context gauge in the window.
- Research skill widened to looking things up across the sciences:
  Wikipedia, Tavily (free), OpenAlex and arXiv; PDFs read page by page and
  summarised with page references; references shown in the window.
- Study skill: physics and maths in depth (LaTeX typeset with KaTeX,
  per-skill model choice with gpt-oss-120b for hard problems, SymPy, scipy
  and unit checks); other sciences through Research with references.
- Planned how Jarvis runs: background program with a tray icon, sleeps
  listening for "Hey Jarvis", window pops up with a time-of-day greeting,
  back to sleep after silence, quit from the tray. Window design: an orb
  with the skills around it.

## 2026-10-21: Session continuity and a composed-assistant character

- Character sheet: `address = "sir"` (setting), plus composed, precise,
  one-step-ahead and candid traits, and habits: greet once per session,
  varied short acknowledgements, mention the time only when it matters.
  Our own wording, no film lines. 128 tests passing.
- Greeting plan: no greeting when woken again in the same session; a short
  pick-up after a while; the full greeting only on the first wake of the
  day.
- Same-session window set to about 15 minutes (setting, 10-20); no
  unprompted check-ins after long silences.
- Phase 3 gesture set: open palm (stop), thumbs up/down (feedback), swipe
  (next/previous), point + "this" (Phase 4), double wave (silent wake);
  held half a second, never for risky actions, hand tracking on the CPU.
- Wake options: "Hey/Hi Jarvis", optional double clap (signal processing,
  no model), double wave later. Gestures use MediaPipe's ready-made Gesture
  Recognizer (palm, thumbs up/down) plus simple motion code for swipes.
- Built the startup greeting (`src/jarvis/greeting.py`): full greeting the
  first time each day, a short pick-up after a break, "Yes, sir?" within the
  same session (15 minutes, `[greeting]` in settings.toml); remembered in
  `state/presence.json` (not committed). Lines per language in
  languages.toml (Sinhala lines to be checked by Adhi). The LLM is told it
  already greeted. 140 tests passing.

## 2026-10-21: Everything written down before building

- `docs/ARCHITECTURE.md`: the whole system with diagrams (layers, one
  request step by step, safety gate, camera pipeline, life cycle), how the
  models talk to each other, every model with its input and output, voice,
  camera and gestures, privacy, and the theory behind each part with
  references.
- `docs/IMPLEMENTATION_PLAN.md`: milestones M0-M8 plus recording rounds,
  each with goal, what to learn, files, tests and "done when"; who writes
  what (the ML parts are mine; Claude guides and reviews).
- README rewritten around the idea; the system map page updated.
- Next: M0, the first real run on the laptop.

## 2026-10-21: First run on the laptop (milestone M0, part 1)

Setup finished on Windows 11 (ASUS, RTX 4050 6 GB, driver 591.44), project
on D:. 123 unit tests passed on Windows. Hardware check:

| Check | Result |
|---|---|
| GPU for Whisper | PASS: CUDA visible to CTranslate2 |
| Microphone | PASS: Realtek array, rms 0.0078, peak 0.17 |
| Whisper small load | 66.6 s, first run, including the download |
| Whisper first call | 41.7 s for 6 s of audio: first-run CUDA warm-up, not steady speed |
| Whisper steady | p50 222 ms per run while the camera ran (53 runs) |
| Whisper heard | English, p = 0.71: "Oh my god, Javis is going to be a Javis Twitter" |
| Hand tracking | 7.3 fps alone (dim room at 3 a.m.), 14.8 fps in the second test; hand found in 56% of frames |
| Voices | Lewis RTF 0.28, Sinhala 0.03, Tamil 0.18: all fast enough |
| Gemini | answered, tools work, but 7.2 s to first word and an empty reply |
| Groq, OpenRouter | FAIL: retired / no longer free models |

Fixes: Groq now gpt-oss-20b and gpt-oss-120b, OpenRouter Gemma 4 31B (free),
`reasoning_effort = "low"` for thinking models, the hardware check gives
thinking models room to reply, times Whisper's warm-up separately, and no
longer prints a negative "drop". Two noisy Hugging Face warnings silenced.

**Next:** `git pull`, run the hardware check again, then the first
conversation and the latency table.

## 2026-10-21: Second hardware check, after the fixes

| Check | Result |
|---|---|
| Whisper warm-up | 386 ms (CUDA kernels cached since the first run) |
| Whisper speed | 151 ms for 6 s of audio (real-time factor 0.03) |
| Whisper heard | nothing: the recording was very quiet (rms 0.0016, peak 0.01) |
| Groq gpt-oss-120b | 223 ms to first word; tools, Sinhala and Tamil OK |
| Groq gpt-oss-20b | 323 ms to first word; tools, Sinhala and Tamil OK |
| Gemini | 503: "high demand" (the key works; Google's free servers were busy) |
| OpenRouter | 429: the free Gemma 4 was rate-limited |
| Hand tracking | 14.4 fps, no drop with Whisper running; hand in 12% of frames |
| Voices | all PASS |

Decision: order the brains by measured speed (Groq first), and use
OpenRouter's `openrouter/free` router instead of one fixed free model.

## 2026-10-21: First conversation on the laptop (typed, in voice mode)

- Worked end to end on Groq gpt-oss-120b: the greeting ("Still up, sir?"),
  "sir", and time awareness ("while the world's asleep").
- Problem 1: asked what's happening in Sri Lanka, it answered from the LLM's
  old training memory as if current. Fix: a boundary rule never to present
  anything as current unless a tool fetched it this conversation, and
  "search the web or check current news" added to `cannot_yet`.
- Problem 2: a physics answer came back with LaTeX and bold markers, which
  the voice would read aloud. Fix: the spoken-reply instruction forbids
  symbols and LaTeX, and `clean_for_speech` now says LaTeX in words
  ("8 pi G over c to the power 4"); `$5` stays money.
- Problem 3: holding Right Ctrl did nothing (no "[listening...]" line), so
  the keyboard listener isn't receiving the key. Being diagnosed with
  `scripts/choose_key.py`.
- 143 tests passing.
- Voice mystery solved: Adhi's ASUS has a Copilot key where Right Ctrl used
  to be. It sends Windows + Shift + F23, so Jarvis never saw Right Ctrl. The
  picker now refuses F23 with an explanation (Windows would open Copilot on
  every press) and suggests Right Alt; setup asks about "Ctrl to the right of
  the space bar (not Copilot)".
- 2026-10-21 morning: **first spoken conversation works on the laptop**,
  with Right Alt as the push-to-talk key (saved in settings.local.toml).
  Still to do for M0: the latency table, Sinhala by voice, barge-in, and
  recording round 1.

## 2026-10-21: First latency numbers, and why they were slow

First spoken session on the laptop, 3 turns (`session-20261021-041323`).
Times are from letting go of the push-to-talk key; the goal (D8) is the
first sound of the real reply in under 1.5 s.

| Stage | p50 ms | p95 ms |
|---|---|---|
| Whisper done (`stt_done`) | 885 | 2318 |
| LLM first word, Groq gpt-oss-120b (`llm_first_token`, own time) | 588 | 635 |
| First word arrives (`first_token`) | 1520 | 2864 |
| Filler starts (`filler`) | 1585 | 3023 |
| First sentence synthesized (`first_tts`) | 1942 | 4300 |
| **Real reply starts (`first_audio`)** | **3221** | **4593** |

What the timeline shows (p50):

1. Whisper took 0.9 s, three times its smoke-test time; p95 2.3 s, most
   likely the cold first turn.
2. The LLM answered in 0.6 s, so the first word was here at 1.5 s.
3. The filler timer (0.7 s after the LLM request) fired at 1.6 s, just
   *after* the reply text had started arriving.
4. The first sentence was ready at 1.9 s, but it had to queue behind the
   filler, so the real voice started only at 3.2 s. **The filler cost
   about 1.3 s.**

Fixes:

- **Filler only when the LLM is slow:** it now waits for the first word of
  text, not the first sound. If any text has arrived after 0.7 s, there's no
  filler (D17 updated). New test: a fast LLM with a slow voice gets no
  filler (fails on the old code).
- **Whisper warm-up runs a real pass** at start-up (language detection,
  plus one transcription with and one without the voice-activity filter),
  not just loading. In the container the voice-activity filter alone took
  240 ms on its first call and 11 ms after.
- **Turn-by-turn table** at the end of `python -m jarvis.telemetry`: for each
  request, the length of speech, language heard (and whether Whisper ran
  twice), Whisper time, LLM time and provider, first-sentence synthesis time
  and length, filler and first audio. It works on old logs too, so the next
  step is to see why Whisper took 0.9 s.

Expected after the fixes: about 0.9 + 0.6 + 0.4 = 1.9 s at p50, and 1.5 s if
Whisper gets back to its smoke-test speed. To measure next.

Turn-by-turn table for the same session (after `git pull`, on the old log):

| # | Said | Heard | Whisper | LLM | 1st sentence | Filler | First audio |
|---|---|---|---|---|---|---|---|
| 1 | 7.3 s | en 0.88 | 2317 | 546 | 1409 (87 chars) | 3023 | 4593 |
| 2 | 30.0 s | en 0.68 | 884 | 635 | 411 (16 chars) | 1585 | 3186 |
| 3 | 30.0 s | en 0.85 | 728 | 588 | 350 (12 chars) | 1436 | 3221 |

- Turn 1 is the cold start: Whisper 2.3 s (the new warm-up should fix it),
  and a long first sentence: 87 characters took Kokoro 1.4 s. From the three
  turns, Kokoro on the CPU needs about 0.2 s plus 14 ms per character. Groq
  sends text in big bursts, so the whole first sentence was already there and
  the chunker never used the comma rule. Fix: a first sentence over 60
  characters (`first_chunk_max_chars`) is now cut at its first comma.
- Turns 2 and 3 are exactly 30.0 s, the recording limit. Either the key was
  held that long or a key release was missed: to check with Adhi. Jarvis now
  says when a recording reaches the limit. Whisper took only 0.7-0.9 s for
  30 s of audio because the voice-activity filter removed the silence.
- In every turn the filler started 0.06-0.16 s *after* the first text, so
  with the new rule none of these three would have had a filler.

## 2026-10-21: First Sinhala by voice: Whisper small can't write it

Second voice session, in English mode:

1. Said "I prefer to talk in Sinhala". Whisper wrote "I prefer to now in
   Singhala", so the switch rule didn't fire (no "talk", and "Singhala"
   wasn't a known spelling). The LLM replied in Sinhala anyway.
2. Spoke Sinhala. Whisper was sure it was Sinhala (p = 0.954), re-transcribed
   in Sinhala, and wrote repeated nonsense syllables
   ("වකප ලල් පපිනේයියයියය ..."). Jarvis asked him to rephrase, in English.
3. Spoke Sinhala again: p = 0.987, and the text was "Р說 D ." (Cyrillic and
   Chinese).

So language *detection* works; Sinhala *transcription* with `small` doesn't.
This is the gap the roadmap expected (docs/LANGUAGES.md), now seen first-hand.

Fixes today:

- **Nonsense check** (`voice/clarity.py`): before the LLM sees a transcript,
  Jarvis checks for repetition (zlib compression ratio above 2.4, Whisper's
  own limit; the first transcript scores 2.45 and real Sinhala sentences
  1.4-1.7), letters from the wrong alphabet (more than 20% outside the
  language's script plus Latin; the second scores 0.67), and Whisper's
  average log-probability (below -1.0). If any fails, Jarvis says "Sorry,
  sir, I couldn't make that out" in the current language. The log
  probability and compression ratio are now logged for every utterance, so
  the thresholds can be tuned on real data.
- "singhala" and "singala" added as names for Sinhala, and "prefer" as a
  command word, so "I prefer to talk in Sinhala" switches even when misheard.

Plan: train our own Sinhala model (IMPLEMENTATION_PLAN.md, section R):
baselines on Adhi's round-1 recordings first, then fine-tune whisper-small on
OpenSLR 52 with free Kaggle GPUs.

## 2026-10-21: Second latency session (after the filler and warm-up fixes)

`session-20261021-100114`: 12 turns (8 English voice, 2 Sinhala voice, 2 typed).

| | Before (041323) | Now (100114) |
|---|---|---|
| First audio, English voice turns | 3.2-4.6 s | 2.7-3.1 s |
| First audio, typed turns | - | 2.3 s |
| Whisper, English | 0.7-2.3 s | 0.39-0.79 s (no cold first turn) |
| LLM first word (Groq gpt-oss-120b) | 0.55-0.64 s | 0.78-1.42 s (p50 1.05 s) |
| First sentence voice (Kokoro, CPU) | 0.35-1.41 s | 0.37-1.39 s |

- The warm-up worked: the first turn's Whisper was 523 ms instead of 2317.
  The warm-up itself takes 8.2 s at start-up.
- The LLM is now the biggest step, and nearly twice as slow as this
  morning. Unknown yet whether that's Groq's load at this hour, the longer
  conversation, or gpt-oss "thinking" before it answers. The LLM log now
  records the time to the server's first chunk, the reasoning characters
  before the first word, and the prompt size; `scripts/llm_speed.py`
  compares models on Jarvis's real prompt.
- Because the LLM took more than 0.7 s, the filler fired in every turn. In
  turns 6-8 the longer fillers ("Right, one sec.") were still playing when
  the reply was ready, holding it back by about 0.6-0.9 s. Fix: fillers
  longer than 700 ms (`filler_max_ms`) are skipped, English fillers are now
  mostly short ("Mm.", "Hmm.", "Right."), and the turn table shows a
  "held back" column.
- Sinhala voice turns: Whisper took 6.2-6.6 s (it retries up to six times
  at higher temperatures when the output looks wrong) and still wrote
  nonsense. This goes away only with a real Sinhala model (section R).
- Several recordings were long (12-30 s), one again exactly 30.0 s: to
  check with Adhi whether the key release is being missed.

## 2026-10-21: Why the LLM takes a second: the connection, not the thinking

`scripts/llm_speed.py`, Jarvis's real prompt (3,799 characters), 6 requests
per model, laptop in Sri Lanka:

| Model | Server's first chunk | Thinking | First word |
|---|---|---|---|
| Groq gpt-oss-120b | 795 ms | 43 chars | 976 ms |
| Groq gpt-oss-20b | 795 ms | 28 chars | 849 ms |
| Gemini flash-latest | 3260 ms | 0 | 3260 ms |
| OpenRouter free | 1164 ms | 728 chars | 3664 ms |
| Ollama qwen3:4b | not running | | |

- Thinking costs little (28-43 characters, about 0.05-0.2 s). Most of the
  wait is before Groq sends anything at all.
- Cause found in the code: the HTTP library closes an idle connection after
  5 s, and spoken turns are always further apart than that, so every
  question first opened a new secure connection to Groq.
- Fix: connections stay open for 120 s (`[llm] keepalive_s`), and Jarvis
  opens one while the push-to-talk key is held (`prewarm`), so the question
  goes out on an open line. Checked against a local test server: after a
  6 s pause the request reused the warmed connection with the new setting
  and opened a new one with the old.
- The script's errors at the end ("aclose(): asynchronous generator is
  already running") came from how it cut replies short; it now cancels the
  way barge-in does, and measures each model on a new and an open line.
- Gemini and OpenRouter stay as fallbacks only; the order is right.

Measured after the fix (`llm_speed.py`, new connection vs open connection):

| Model | New line | Open line |
|---|---|---|
| Groq gpt-oss-120b | 828 ms | 608 ms |
| Groq gpt-oss-20b | 871 ms | 646 ms |

So the open connection saves about 0.22 s per question; the remaining 0.6 s
is Groq's own time from Sri Lanka. Side effect of testing: Gemini's free
daily quota ran out (429) and gpt-oss-20b hit its per-minute limit once, so
the speed script shouldn't be run many times a day.

Estimated English voice turn now: Whisper about 0.5 s + LLM 0.6 s + first
sentence voice 0.6-0.7 s, about 1.8 s. The voice is the biggest step left:
`scripts/try_tts_gpu.cmd` times Kokoro on the CPU, the int8 model, and the
GPU through DirectML (and CUDA, optional), each GPU build in its own test
environment so Jarvis isn't changed until one clearly wins.

Kokoro on the laptop (`scripts/try_tts_gpu.cmd`, bm_lewis, median of 5):

| Sentence | CPU full | CPU int8 | DirectML |
|---|---|---|---|
| 9 chars | 302 ms | 290 ms | failed |
| 42 chars | 751 ms | 718 ms | |
| 50 chars | 743 ms | 715 ms | |
| 72 chars | 1257 ms | 1218 ms | |

- CPU: about 0.2 s plus 14 ms per character (real-time factor 0.26-0.37).
- int8: only about 4% faster, so not worth the lower quality.
- DirectML: fails on Kokoro's `ConvTranspose` layer ("The parameter is
  incorrect"), a DirectML limitation. Dropped.
- Next: CUDA, pinned to onnxruntime-gpu 1.26.0, the newest build for
  CUDA 12; from 1.27 it needs CUDA 13, which could clash with the CUDA 12
  libraries Whisper (CTranslate2) uses in the same process.
- CUDA, first try: onnxruntime 1.26 found the GPU, then cuDNN failed with
  "Could not locate cudnn_engines_tensor_ir64_9.dll" and onnxruntime fell
  back to the CPU (so that table was CPU numbers). The DLL is in the
  nvidia-cudnn-cu12 9.27 wheel (`nvidia/cudnn/bin`, checked from the
  wheel's file list): cuDNN loads its helpers by name when it first runs,
  and that folder wasn't searchable. Fix: `gpu.nvidia_dll_dirs()` now adds
  every `nvidia/<library>/bin` folder (onnxruntime also needs cufft and
  curand), and the voice test uses it and warns when a GPU run fell back
  to the CPU. Loading took 68 s the first time (Windows scanning the new
  DLLs).
- CUDA, second try (folders fixed): **4x faster**.

  | Sentence | CPU | CUDA |
  |---|---|---|
  | 9 chars | 307 ms | 80 ms |
  | 42 chars | 770 ms | 179 ms |
  | 50 chars | 744 ms | 173 ms |
  | 72 chars | 1257 ms | 262 ms |

  Built in: `[tts] device = "auto"` runs Kokoro on CUDA when there's an
  NVIDIA card; on 64-bit Windows onnxruntime-gpu 1.26.0 replaces onnxruntime
  (uv override; the CUDA extras go in the `gpu` extra), Linux keeps the CPU
  build. Jarvis prints where the voice runs at start-up. `scripts/update.cmd`
  pulls and re-installs with the extras already chosen at setup.
  Expected English voice turn: about 0.5 + 0.6 + 0.2 = 1.3 s, under the 1.5 s
  target. To measure.

## 2026-10-21: Sinhala test sentences drafted

35 test sentences in `eval/sentences_si.txt`: the 20 original hints plus 15
everyday requests (study help, files, media, reminders), in spoken Sinhala,
English loanwords in Sinhala script, no numbers or course codes (Whisper may
write digits where the text has words). Drafted by Claude at Adhi's request;
Adhi checks and edits every line before recording, so the reference text is
what he really says. For the report: say that the sentences were drafted
with AI help and checked by the speaker.

More Sinhala test sentences, at Adhi's request (covering his subjects and the
way he speaks, with many English words in Sinhala letters):
`sentences_si_study.txt` (60: mechanics, thermodynamics, nuclear,
circuits, waves, quantum, environmental physics, pure and applied maths,
statistics and data) and `sentences_si_talk.txt` (34: philosophy, logic,
feelings, everyday life, eight short paragraphs). 129 in all, about 40-50
minutes to record. Written text alone doesn't train the speech model (it
needs audio with text); it is the test set once recorded, and text helps
the intent classifier and a possible language model later.

## 2026-10-21: Jarvis forgot Adhi's name after a restart

Adhi told Jarvis his name, restarted it, and Jarvis asked for it again and
said it had no access to earlier chats. True: only the time of the last
conversation was saved (`presence.json`), and history lived in memory.

Fix, a light memory (`src/jarvis/memory`, `state/memory.json`, on the laptop
only): the name ("my name is ...", "call me ...", "මගේ නම ...", `/name`),
facts ("remember that ...", "... මතක තියාගන්න", `/remember`), and the
recent conversation, which carries on after a restart if it ended within
12 hours (`[memory] continue_hours`). `/memory` shows it, `/forget` clears
it. Only what the user said is saved (D27). The prompt tells the model
exactly what it remembers, and the persona's "can't yet" line was updated.
23 new tests, including the restart case.

## 2026-10-21 evening: memory and the nonsense check on the laptop

- Memory works: after a restart Jarvis answered "Your name is Mr. Adithya".
  The prompt now asks for the name alone, without a title.
- Sinhala by voice, twice: Whisper wrote gibberish (with Arabic and Chinese
  letters mixed in), p 0.59; both were caught as "low confidence" and Jarvis
  asked again in Sinhala. Adhi reworded that line in natural spoken Sinhala.
- "Can we speak in Sinhala?" was heard as "...singular language?", so the LLM
  answered about pronouns. Fixes: Whisper's prompt now lists the language
  names ("Jarvis. Sinhala, English, Tamil."), and "singular" counts as a name
  for Sinhala in a short switch request.
- One English-mode turn ("Jarvis, then we'll have a kill", p 0.17) got past
  the check and the LLM asked to clarify. The telemetry report now shows
  Whisper's confidence per turn, to tune the check on real numbers.
- Typing Sinhala works well (LLM reply plus the Piper Sinhala voice).

## 2026-10-21 evening: first audio under 1.5 s

`session-20261021-175600` (after the open connection and the GPU voice):

| # | | Whisper | LLM | 1st sentence | first audio |
|---|---|---|---|---|---|
| 1 | English voice | 495 | 633 | 200 (25 ch) | **1348** |
| 2 | English voice | 593 | 700 | 198 (27 ch) | 2506 (filler held it 996 ms) |
| 3 | English voice | 514 | 519 | 278 (57 ch) | **1359** |
| 5, 6 | Sinhala voice | 6511, 7234 | | | asked again (confidence -1.16, -1.94) |

- **D8 met for English voice turns: 1.35 s** (it was 3.2 s this morning).
  Voice on the GPU: 0.2 s for the first sentence instead of 0.6-1.1 s.
- Fixes: the filler threshold is now 1.2 s (D17); the player no longer waits
  0.2 s after every piece (also a gap between sentences); Whisper retries
  at most twice (`[stt] temperatures = [0.0, 0.4]`, default was six), since
  the six retries on unreadable Sinhala took 6.5-7 s before Jarvis could say
  it didn't understand.
- Sinhala now speaks as Friday (Kokoro `bf_emma` with eSpeak's Sinhala
  pronunciation), Adhi's choice after listening to five women's voices;
  English stays Jarvis (`bm_lewis`). One Kokoro model serves both.

## 2026-10-21: Friday's pronunciation: a voice-conversion test

Adhi asked for Friday to have native Sinhala pronunciation in Emma's voice.
Fine-tuning Kokoro on Sinhala isn't practical (no easy public training for
a new language, and it needs a GPU and data). Instead, voice conversion:
`scripts/try_friday_voice.cmd` re-voices Piper's dilu (trained on real
Sinhala speech) as Emma with kNN-VC (MIT licence; WavLM features of every
20 ms of speech swapped for the closest frames of Emma's). Emma's
"matching set" is generated by Kokoro: 40 Harvard sentences, 20 longer ones
and her eSpeak Sinhala. It writes three versions to compare: today's
Friday, dilu, and dilu converted to Emma. Torch 2.7.1 (CPU) in a test
environment next to the Jarvis folder; the conversion couldn't be run in
the cloud workspace (the PyTorch download site is blocked there), so it is
first run on the laptop. If it wins, the next question is speed: kNN-VC on
the CPU is for the test only; for live use it needs the GPU.
- First laptop run: Adhi found the converted Friday better than dilu, but a
  mix of Emma and dilu, less rich than Emma. Expected: kNN-VC keeps the
  source's words, rhythm and melody and swaps only the voice colour, frame by
  frame, from a mostly English matching set; and it outputs 16 kHz, against
  Kokoro's 24 kHz. Next: compare topk 2, 4 and 8 (`try_friday_voice.cmd
  again`); if it's still not Emma enough, train an RVC model on Emma's voice
  (a real fine-tune, on the laptop GPU).

## 2026-10-21 night: thousands of Sinhala patterns for the intent classifier

Adhi asked for thousands of Sinhala sentences covering grammar and
combinations. Text alone can't teach Whisper to hear (it needs audio), but
it is exactly what the intent classifier (his trees or boosting idea) needs.
`src/jarvis/intents/` holds the patterns and a generator;
`scripts/make_intent_data.py` writes 4,480 labelled examples (2,716 Sinhala
script, 978 Singlish, 786 English) for 17 intents, each with its intent,
slots (app = chrome, time = tomorrow_morning ...) and the Sinhala verb form
(polite 611, for me 418, casual 395, question 265, formal 47). Grammar
covered: politeness forms, synonyms (ඕපන් කරන්න / අරින්න / විවෘත කරන්න),
"එක" after English words, cases (ලංකාවේ / ලංකාව), word order, wake words
and two-sentence requests. Balanced by sampling round-robin over patterns;
reproducible (seed 21). Training only; the test set is Adhi's real
sentences. Possible extra: some of these sentences as synthetic speech, a
small share of the Whisper training (TRAINING_SINHALA.md).

RVC for Friday is postponed (power cuts); the kNN-VC comparison is ready
(`try_friday_voice.cmd again`).
- Same night, more variety at Adhi's request: 21 new intents (messages to
  family and friends, timetable, screenshots, graphs, Excel and Power BI
  data work, research papers, translation, date, timers, alarms, greetings,
  thanks, questions about Jarvis, computer power, brightness up and down,
  Wi-Fi and similar settings, notes, "remember that", quizzes, web search).
  Now 38 intents and 8,770 examples: 5,496 Sinhala script, 1,755 Singlish,
  1,519 English. Sinhala verb forms: polite 1011, for me 664, casual 605,
  question 427, formal 47. Small classes (greeting 10, thanks 8 in Sinhala)
  need class weights.

- Same night, university study at Adhi's request ("study related Singlish
  is important"): his Kelaniya modules (PMAT infinite series, ODEs, several
  variables, linear algebra, discrete maths; AMAT vector analysis, numerical
  methods, scientific computing, mechanics; PHYS labs, solid state and
  thermodynamics, environmental physics, waves and optics, circuits,
  properties of matter; MAPS HRM) and the IT data science modules (IT3081
  to IT4111). One topic table, `STUDY_TOPICS`, holds 307 topics with an id,
  an area and the Sinhala, Singlish and English names, so all three
  languages stay in step; course codes are subjects ("pmat 21272 exam
  ekata..."). Five new intents: derive_proof, check_answer, write_code,
  debug_code, exam_prep; comparisons ("X saha Y athara wenasa") under
  explain_concept. Study intents get 360 Sinhala, 300 Singlish and 140
  English examples each (`examples_per_intent`). Now 43 intents and 15,432
  examples: 8,276 Sinhala script, 4,677 Singlish (was 1,755), 2,479
  English. Lecture terms are mostly written as the English word in Sinhala
  letters (ෆූරියර් සීරීස් එක), as students say them; A/L terms keep their
  Sinhala names. Adhi to check the Sinhala terms marked in the table.

## 2026-10-21 evening: different models for different kinds of request

Adhi's idea: maths, explanations, deep talk and computer commands each to
their own model, so one model's free limit isn't used up by everything.
Built (D28): `agent/router.py` decides the route (keyword rules in English,
Singlish and Sinhala, plus a formula detector); `[llm.routes]` in
settings.toml gives each route its order of models; new providers
`groq_oss_think` (gpt-oss-120b, medium thinking, for maths), `groq_qwen`
(Groq's free Qwen, for code) and `gemini_lite`. `FallbackLLM` takes the
route, rests a model after a 429 for as long as the provider says
(retry-after, or "try again in 7m12.5s") and skips it meanwhile; two
entries with the same model share the rest. Models at one address share
one connection, so warming up on push-to-talk warms all Groq models.
Replies that start with `<think>` (Qwen, DeepSeek) have the thinking taken
out before anything is spoken; an empty reply falls back to the next model.
The turn table (`python -m jarvis.telemetry`) has a route column.

`scripts/route_check.py` measures the rules on the 15,432 generated
sentences: 71.7% at first, 95.8% after fixing the clashes it showed ("VS
Code" counted as code, "Google Chrome" as a web search, "කොහොමද" as "how
are you"). Generated sentences are easier than real ones; the classifier's
job is to beat this on Adhi's real sentences. 250 tests pass.

- Same evening, first laptop run of the new models (smoke test 20:18):
  first word after (ms) and Sinhala for "Hello, I am Jarvis, your desktop
  assistant":

  | provider | model | first word | Sinhala |
  |---|---|---|---|
  | groq_qwen | qwen/qwen3.8-27b | 579 | wrong name ("මම වප්සරිය"), a letter missing |
  | groq_oss_think | gpt-oss-120b, medium | 956 | clean |
  | groq | gpt-oss-20b | 987 | made-up word (උදව්වන්නෙයි) |
  | groq_oss | gpt-oss-120b, low | 2077 (new connection) | clean |
  | openrouter | free router | 6158 | Hindi letters mixed in (ජार්විස්) |
  | gemini | gemini-flash-latest | 19137 | the most natural |
  | gemini_lite | gemini-flash-lite-latest | timed out (20 s) | - |

  One sentence each, so only a first sign. Changes: Sinhala gets its own
  route order (`[llm.language_routes.si]`, gpt-oss-120b first); a model
  that times out or is overloaded (500-504) now rests two minutes, so a
  slow Gemini doesn't cost 20 s every turn; the smoke test warns when the
  first word takes over 5 s and when a reply mixes in another alphabet.
  Whisper's speed warning (9.5 s for 5 s of noise) is the noise test:
  Whisper keeps inventing text for noise and retries; real turns took
  about 0.5 s. 254 tests pass.
- 20:30, Gemini Flash-Lite alone (`llm_speed.py --only-try`): 2 of 6
  answered, first word after 14.6 s on a new connection and 8.8 s on an open
  one; 4 timed out at 20 s. Groq, from the same laptop, about 1 s. Gemini
  now comes after OpenRouter in the English orders (general, teach, talk);
  it stays first for long documents and before OpenRouter in Sinhala.

## 2026-10-21 night: "Friday" switches, leaked notes dropped, Sinhala speech plan

From Adhi's session: saying "Friday" five times was transcribed fine but
didn't switch (only whole phrases like "talk to Friday" did), and a reply
contained "User wants to talk Friday.", a line of gpt-oss's private
reasoning. Fixes:
- `voice_names` per language (Jarvis, Friday, in both scripts): the name
  alone, with hey/please, or with a talk word ("I need to talk Friday",
  "Friday ekka katha karanna") switches; the day doesn't ("on Friday",
  "Friday's lecture", "by Friday"). A language named still wins
  ("Jarvis, switch to Sinhala"). Saying the current name with a request
  ("Jarvis, I need help") just answers.
- Sinhala typed (or heard) in English mode switches to Friday; a Sinhala
  sentence is spoken in Friday's voice whatever the mode.
- `LeakFilter` (agent/llm.py): sentences starting like reasoning ("User
  wants", "We need to respond") are dropped before they're printed or
  spoken, and logged as `llm_leak_dropped` to see how often and from which
  model; at each sentence start at most about 20 characters wait.

Sinhala speech: the base model hears Sinhala but can't write it; that's the
model, not Jarvis. Two published fine-tunes found on Hugging Face
(whisper-small, about 10,000 clips, CER 15% on 10 clips; whisper-medium,
WER 22%). `scripts/get_sinhala_whisper.py` downloads one, converts it to
CTranslate2 and compares it with today's model on test sentences read by
the dilu voice (stage 0 in TRAINING_SINHALA.md). Adhi's own recordings:
`make_intent_data.py --reading-list 300` writes 300 training sentences
(none from the test set) and `record_eval_set.py` now resumes after a stop
or power cut. 279 tests pass.

## 2026-10-24: review fixes done; Bing and YouTube by voice

Codex's review (21 Oct) checked against the code; groups 1 and 2 of
docs/REVIEW_FIXES.md are built, with tests that fail on the old code.
- One turn at a time: each request takes its cancel token when it starts and
  waits its turn (asyncio lock, request order). The kill switch or a new
  push-to-talk during speech recognition stops the question before the
  model; a reply stopped halfway isn't saved; mute silences the rest of a
  reply; the audio player counts stops, so none is lost between sentences;
  a provider dropping mid-reply no longer crashes typed mode.
- Routes always end with the general order, so any key works for any
  request; API keys are read only by Jarvis and the provider scripts;
  .env.* is ignored; at most 50 remembered facts, quoted as information;
  the microphone is closed on exit; audio device 0 works; other sample rates
  are resampled to 16 kHz.
- After the laptop's CUDA crash on 22 Oct ("Memory allocation failure",
  error 999): Kokoro uses lighter CUDA settings (heuristic convolution
  search, no maximum workspace); if the GPU still fails, the voice rebuilds
  on the CPU and Whisper moves to the CPU too. Start-up prints free
  graphics memory and warns under 2 GB.

First tools (`src/jarvis/tools/web.py`), decided by fixed rules before the
model, only on bing.com and youtube.com: "open Bing" (Edge) then the next
sentence is the search; "search Bing for X" / "X bing eke hoyanna" / "X
බිං එකේ හොයන්න"; "open YouTube", titles of the top 3 read aloud (YouTube
Data API, YOUTUBE_API_KEY; without it the results page), "play the second
one", "stop the video" (the media key; then "anything else?"), "resume",
"go back" (Jarvis's own page list). One follow-up question at a time, 60 s,
"cancel"; the kill switch clears it. New intents pause_media, resume_media,
go_back (46 intents, 15,630 sentences; keyword routing 95.1%). 332 tests.

## 2026-10-24: plan for making Jarvis feel human

docs/HUMANLIKE_PLAN.md (Proposed). Starts from the laptop test, where "Can
you open YouTube?" reached the model and it said it couldn't. Understanding
in three layers: the fixed rules, then Adhi's intent classifier (act at 70%,
ask "A or B?" between 40% and 70%), then the model with the web tools as
function calls, all ending at the same tool code and the M3 gate. RAG in four
places (corrected examples, memory, lecture notes, web pages) with one
multilingual-e5-small encoder that the classifier's level 2 shares. Codex's
suggestions placed by stage (captions, orb states, wake, clap, gestures,
virtual mouse last). Stages H1-H6, each with measures; H1 needs no training:
tool calling, spoken-style Sinhala for Friday, "I heard X, did you mean Y?",
and a messy-phrasing test set of about 150 real requests.

## 2026-10-24: what a double clap and an open palm mean; how to build them

D29: a double clap wakes Jarvis when it's asleep, means "listen now" when
it's awake and quiet, and is ignored while it speaks; it never sleeps, quits,
cancels or confirms. An open palm, right hand only, held 0.5 s, stops Jarvis
speaking, or plays or pauses a video Jarvis opened; the hand must drop for
0.5 s before the next palm counts. IMPLEMENTATION_PLAN.md gains "The double
clap, step by step" (M6; numpy only, no model; YAMNet as an optional check)
and "Palm to pause, step by step" (M8, can start now; MediaPipe's gesture
recognizer, no training). MediaPipe 1.x has only the Tasks API and brings
opencv-contrib-python, so the vision extra no longer lists opencv-python
(both install the same cv2 folder); update.cmd reinstalls cv2 if removing
the old package broke it. download_models.py also fetches
gesture_recognizer.task.


Checked against CODEX_IMPROVEMENT_SUGGESTIONS.md the same day: the clap and
palm steps now also name Codex's parts (LifecycleController, CameraSource,
HandTracker, GestureRouter), show the gesture considered apart from the one
accepted, reset a hold when the hand is lost, say once when the microphone
or camera isn't available, and carry Codex's acceptance criteria as "done
when". In virtual-mouse mode (later) the palm freezes the pointer. One
difference from Codex's order, with the reason written down: palm to pause
may start before the window.

`scripts/gesture_preview.py` (step 1 of palm to pause): the camera as a
mirror, both hands drawn, hand and gesture with scores, "holding 0.3 of
0.5 s" then "accepted", frame rate and time per frame, and a summary to
paste. Checked here with a fake camera and recognizer (two palms with a
0.7 s gap give two events; one held palm gives one; the left hand never
counts; --swap-hands swaps them); the real camera test is on the laptop.


First laptop run of the preview (24 Oct): it works on the laptop camera, and
right palms are recognised as the right hand (no swap needed). Six palms
were accepted in about 13 minutes, all with Open_Palm scores of 0.71-0.76,
just over the 0.7 threshold, so real palms may be missed. The summary now
shows the spread of open-palm scores to choose the threshold from data.

The preview now records and checks a second way: P / N / space record your
chosen hand's 21 points (and MediaPipe's guess) as "palm" or "not palm" rows
in data/gestures/ (gitignored, numbers only); a "Points check" line counts
the fingers that are out and says whether the palm or the back of the hand
faces the camera; the summary counts where MediaPipe and the points check
agree. Checked here with fake hands (an open right palm: 5 out, facing; the
back of the hand: not facing; a fist: 0 out; rows written with 136 columns).
IMPLEMENTATION_PLAN.md M8 lists the four ways to make the palm more reliable.

Laptop, second run (24 Oct, --min-score 0.6, 320 s): 15 fps, MediaPipe
16 ms p50 / 47 ms p95 per frame; 17 palms accepted, scores 0.61-0.74; the
right hand's open-palm scores: low 10% 0.53, middle 0.63, high 10% 0.74, a
third under 0.6, so MediaPipe is unsure of this hand and camera. The points
check never agreed with MediaPipe (both 0, only MediaPipe 848, only points
253), which suggests the facing check is the wrong way round on this camera.
Recorded 1,041 palm and 1,125 not-palm rows. New `scripts/palm_report.py`
shows the cause and the trade-off for each limit.

palm_report on that recording: MediaPipe said Open_Palm in 40% of palm rows
and 30% of not-palm rows, and all five fingers were out in 43% of not-palm
rows. The not-palm recording held open hands, because the instructions
listed waving and a relaxed hand (Claude's mistake), so the per-frame table
can't separate them. With the current sign only 22% of real palms counted as
facing the camera, so the facing check is the wrong way round here (or the
hand labels are swapped; a 30-second check decides which). The preview now
records W = wave separately, P and N have clearer instructions (N: no open
hands), and the report replays the recording through the 0.5 s hold.

Third laptop recording (24 Oct): 6,055 palm and 868 wave rows (no not-palm
rows this time). Facing again reversed (17% of palms "facing"), so
`[gestures] facing_sign = -1` in settings.toml. Through the hold, waving was
accepted 6 times at a 0.5 limit and 3 at 0.6 in about 1.4 minutes, because
the hold checked only that the hand stayed open. New stillness check: the
palm's middle must stay within 0.35 of its size during the hold, or the half
second starts again (a pretend wave of +-60 px: 0 accepted; still palms: all
accepted). `[gestures]` in settings.toml now holds hand, min_score 0.6,
max_move and facing_sign, used by the preview and the report.

## 2026-10-25: MediaPipe swapped the hands; the preview's text doubled

A laptop screenshot showed the left hand labelled "Right 0.99": the
whiteboard writing behind Adhi was mirrored (as intended for the preview),
and in a mirror a left palm has its thumb towards the face, as in the
picture. So MediaPipe's Gesture Recognizer expects the unmirrored picture,
and the preview had been flipping it first: every "right hand" result and
recording on 24 Oct was the left hand, and facing_sign = -1 only made up for
the swap. Now MediaPipe gets the camera's own frame, only the shown picture
is mirrored, landmarks are mirrored to match (x -> 1 - x, world x -> -x),
and facing_sign is back to 1. palm_report notes that 24 Oct recordings have
the hands swapped. The status text was doubled because OpenCV 5 draws thick
text (the black outline) with a wider font than thin text; it's now drawn
once on a darkened band.

First recording with the hands right (25 Oct, right hand): MediaPipe's
open-palm score is higher than the left hand's (low 10% 0.65, middle 0.69);
not-palm frames: 0% counted as a palm at any limit from 0.40, and 0 false
palms through the hold. Palm rows were only half open palms (34% fist, the
hand lowering between palms). Through the hold, limits 0.50-0.60 with the
stillness check gave 15 palms; waving still got 3 through in about 80 s of
continuous waving. The report gains a table of stillness (max_move) and hold
length against palms kept and waves let through, and lists each accepted
palm with what the hand did before it, to spot a palm counted twice.

Same recording, sections 5-6: all 15 accepted palms followed a closed hand,
so none was counted twice (about 15 palms shown, all caught). The 3 waves
accepted stayed at 3 even with max_move 0.10 and a 0.7 s hold: the palm's
middle was nearly still for over half a second, so these were a still
"hello" palm or a finger wave, not a swinging wave. The report now also tries
"MediaPipe and the points check" (bending fingers break the points check)
and says when, after pressing W, each wave was accepted.

Palm rule chosen (25 Oct, one session, right hand, room light): MediaPipe
Open_Palm >= 0.6, held 0.5 s, the palm's middle within 0.35 of its size.
15 of 15 palms caught, none counted twice; 0 false palms in about 70 s with
no open hand; 3 in about 70 s of waving, at 45, 57 and 67 s after W, with all
five fingers out and the palm still for over 0.7 s (pauses with the hand up),
so no shape or stillness rule can tell them from a "stop" palm. Adding the
points check (AND) changed nothing, so the rule stays MediaPipe-only and the
points check stays as a feature for the classifier. The remaining case is
harmless under D29: the palm acts only while Jarvis speaks or a video it
opened is playing, and then means "hold on". Still to measure: other light
and distances, and false palms per hour of normal work (Codex "done when").

Palm to pause, step 2 (25 Oct): `src/jarvis/perception/gestures.py`
(PalmHold, HandSeen, PalmSettings, PalmTrigger), in the perception package
already set aside for Phase 3, with 17 tests in tests/test_gestures.py. The
preview and the report now import the same PalmHold, so all three use one
rule. Plan paths changed from sensors/ to perception/.

Palm to pause, steps 3-4 (25 Oct): `perception/camera.py` runs the camera
in a background thread at about 15 pictures a second, gives MediaPipe the
unmirrored picture (live-stream mode), turns each result into HandSeen, asks
PalmTrigger, and publishes GestureEvent("open_palm"); frames are dropped at
once. A camera that won't open, a missing or broken model, or no MediaPipe
gives a plain message and Jarvis carries on. In the app, an accepted palm
while Jarvis is thinking or speaking stops it like barge-in (the reply isn't
saved, Jarvis stays ready); with a video Jarvis opened on screen, it presses
play/pause; otherwise nothing. Off by default: `[gestures] enabled = true`
or `/camera on`; `/camera off`; `/status` shows the camera. 12 tests with a
pretend camera and pretend MediaPipe (374 in all); the real camera test is
on the laptop.

Palm to pause on the laptop (25 Oct, /camera on): a right palm while Jarvis
was answering stopped it ("[palm] stopped."). The same session showed web
tool gaps: "Open the YouTube." (with "the") and "Open YouTube. Then play the
first one." (two requests at once) missed the fixed rules, and the model,
told to give the words that work, replied with only "open YouTube"; "play the
video" after pausing a video Adhi opened himself was refused. Fixed: "the"
and "website/app/home page" are allowed; two requests in one breath are
split at a sentence end or "and"/"then" when the first part is a command on
its own ("search Bing for cats and dogs" stays one search); "play the first
one" with nothing listed yet asks for a topic; an answer like "then play
lofi music" searches "lofi music"; "play/resume the video" works without a
page of Jarvis's (a bare "continue" doesn't); and the model now says in a
sentence that it didn't catch a command instead of only the words. 13 new
tests, which fail on the old code. Whisper heard "Fourier" as "Furio": a
vocabulary hint for study words is a candidate fix.

Second laptop run (25 Oct): "Open YouTube and play Luffy Music" (Whisper's
"lofi") listed three videos, but Whisper then heard "play the first one" as
"Play Festival.", the list was dropped as "the user moved on", and the model
went on to invent three video titles and to answer "play the first one" with
just those words. Now, while Jarvis waits for a choice: two or more words
from a title pick that video ("Luffy edit One Piece" -> the Luffy edit, not
"one" = first), then first/second/third, then one title word; an answer that
sounds like a choice but isn't ("play festival") gets "Sorry, which one?"
once, keeping the list. While a YouTube page of Jarvis's is open, "play X"
searches YouTube for X. The character sheet now says the model can't search,
open or play anything and must never invent results, titles or links. These
rules will keep missing some wordings: the lasting fix is giving the model
the web tools to call (HUMANLIKE_PLAN.md, H1 step 1).

## 2026-10-25: the model understands YouTube and Bing requests in any words

Fixed rules only catch wordings someone thought of, and each laptop test
found new ones. Now, when the rules miss a request that may be about the
browser or media (or Jarvis is waiting for an answer, or a video list is on
screen), the same streaming call to the model carries the actions as tools
(open_site, search_youtube, search_bing, play_video, pause_media,
resume_media, go_back) and a plain description of the screen: the page, the
videos Jarvis read out (as data) and the question Jarvis asked. The model
either answers in words, streamed as before (no added delay), or calls a
tool; WebTools.call checks every argument (sites, numbers, query length) and
does it, so the model can't do more than the voice commands can. An unknown
tool or bad arguments do nothing ("Sorry, sir, I couldn't do that one").
Ordinary chat gets no tools. While Jarvis waits for a choice, the rules still
answer what they can (first/second/third, title words); anything else ("the
anime one") goes to the model, which sees the list. A bare "one" means "the
first" only when nothing else was said. `[tools] model_tools = true` in
settings. 11 tests (406 in all). The News map plan gains Adhi's themes:
technology, politics, military and conflict, space.

Understanding, measured (25 Oct): `eval/commands.jsonl`, 60 natural ways to
ask (33 English, 16 Singlish, 11 Sinhala): open a site, search YouTube or
Bing, choose from a list ("the anime one", "anthima eka danna"), pause, play
again, go back, and 10 that need no action. `scripts/command_check.py` runs
each through the real pipeline (fixed rules, then the model with tools, with
a pretend browser) and reports accuracy per language and per request.
Fixed rules alone: 19/60 (32%) at first, 9 of the 50 commands, and three
were wrong actions ("youtube ekata yanna" searched for "ekata yanna"), worse
than none because the model never saw them; fixed (ekata/eken/එකට are not
search words). The model now gets the tools on every request by default
(`model_tools = "always"`): a list of trigger words was itself a rule ("I
want to see that Luffy clip" has none). With the model, an answer to "Paused.
Anything else?" ("okay, carry on") goes to the model too, instead of being
searched. The full run needs the API keys, so it runs on the laptop.

Fixed rules, widened by word families (25 Oct). A held-out set
(`eval/commands_heldout.jsonl`, 48 new phrasings) was written and committed
before any tuning, so its score is honest. Rules only, before -> after:
first set 18/60 -> 55/60 (92%); held-out 19/48 -> 47/48 (98%); wrong actions
0 throughout. Added: ways to open (pull/bring/fire up, take me to, get ...
going, wanna use; Singlish on/denna/danna/arinnako, "ekata yanna"; Sinhala
"එකට යන්න", "දාන්න"); ways to ask for media without saying YouTube ("put on
X", "I feel like listening to X", "find a video explaining X", "X youtube
eken danna", "X gana video ekak pennanna", "X sindu tikak danna", "X ගැන
වීඩියෝ එකක් පෙන්නන්න"); web searches ("google X", "search the web for X",
"X internet eke balanna", "අන්තර්ජාලයේ X හොයන්න"); last/middle and more
ordinal spellings; plural title words; Singlish case words dropped from the
end of a query. Short phrases ("stop it", "hold on", "carry on", "take me
back", "nawaththanna", "ආයේ දාන්න") act only in front of Jarvis's own video,
so "can you stop talking so fast" and "I want to see my notes" stay with the
model. The misses left are meant for the model ("the anime one", "I'm in the
mood for some jazz", "shh, quiet for a moment").

The model's tool note now lists the Singlish and Sinhala command words (danna
put on, nawaththanna pause, anthima last, gana about, ...) and says to ask
one short question when it isn't clear which video is meant. The real-model
run of command_check.py (both sets) is the next measurement, on the laptop.

Understanding with the real model, on the laptop (25 Oct, 16:44, Groq
gpt-oss and Gemini, both sets, rules + model with tools):
- First set 59/60 (98%): English 32/33, Singlish 16/16, Sinhala 11/11.
- Held-out set 48/48 (100%): English 27/27, Singlish 13/13, Sinhala 8/8.
- No action anyone didn't ask for (0 of 19 "just answer" lines acted).
- The model handled every line the rules left it: "the anime one" and
  "anime eka danna" -> video 3 (the One Piece edit), "I want to see that
  Luffy clip" and "play the baka song with the Luffy edit" -> a YouTube
  search, "I'm in the mood for some jazz" -> a search for jazz music.
- The one miss: "shh, quiet for a moment" with a video playing; the model
  took it as "Jarvis, be quiet". Now a rule: "shh", "quiet", "hush" pause
  Jarvis's video while it plays (and mean nothing otherwise).
- Time: most model calls took 1-3 s for the whole reply, but six took
  12-25 s, falling back from gpt-oss-20b to gpt-oss-120b or Gemini
  Flash-Lite; the test sends requests faster than speech, so Groq's free
  per-minute limits are a likely cause. command_check now saves Jarvis's
  log of each model call (fallbacks and their reasons) to find out.

Your intent model, ready to train (25 Oct). `docs/TRAINING_INTENT.md` is the
guide: level 1 (character pieces + logistic regression) and level 2
(multilingual-e5-small vectors + logistic regression), written and run by
you. Ready around it:
- `scripts/make_intent_sets.py`: train (13,577 generated sentences), dev
  (2,053 from templates train never saw, so a template can't be learned by
  heart) and a real test (the 108 phrasings of eval/commands*.jsonl, with
  the intents that count as right). Your own sentences go in
  `data/intent/mine.jsonl` and join train only; a copy of a real test line
  is left out and named.
- `scripts/intent_eval.py`: dev accuracy and macro-F1 per language, the
  real test, how many lines it would decide alone at limits 0.5-0.9 and how
  often it's right then, speed, confusions and every real mistake.
- In Jarvis: when `models/intent/intent.joblib` exists, `[intents]` in
  settings.toml puts it in front of the keyword rules (IntentRouter): it
  picks the route when at least `min_confidence` sure, the rules decide
  otherwise; a missing or broken file changes nothing. Tests in
  tests/test_intent_model.py.
- A trial run of the guide's level-1 code: trained in 11 s, about 1 ms a
  sentence; dev 77.3% (macro-F1 0.716), real test 55.7% (English 20/48,
  Singlish 16/24, Sinhala 13/16); at 0.6 it decides 10 of 88 real lines
  alone, all right. The gap is the lesson: the generated English says
  "open YouTube", real English says "pull up YouTube". Step 4 of the guide
  (your own sentences) is how it closes. Level 2 couldn't run here (the
  encoder can't be downloaded in the cloud workspace); its first run is on
  the laptop.

Adhi's first own data (25 Oct): 192 sentences (64 per language) in 11 intents
of his own, plus a generator for 10,500 more. Eight of his 11 names aren't
among the 46 (device_control, research_query, science_explanation,
psychology_discussion, news_update, ethics_philosophy, casual_chat,
general_knowledge), so they were mapped onto the 46, line by line where one
name covered several (device_control -> volume_up, brightness_down,
toggle_setting, system_power, ...), plus a new intent of his, `chat` (talk,
opinions, discussions; routed "general"), since the 46 have none. 188 kept
for data/intent/mine.jsonl; 4 left out: a near-copy of the real test line
"pull up YouTube", and battery, RAM and recycle-bin requests Jarvis has no
intent for. One Gujarati word in a Singlish line fixed. make_intent_sets.py
now accepts new intent names and lists them. The generator isn't used yet:
its labels clash with the 46, its 10,500 lines come from about 360 core phrases,
and it has mixed-script slips (Devanagari, Gujarati).

Intent model, round 3 (28 Oct). First a new held-out set,
eval/intents_heldout.jsonl: 49 new phrasings (19 English, 16 Singlish, 14
Sinhala) over opening, playing, searching, pausing, going back, study, code,
device, feelings, thanks and chat, committed before any data change (none a
copy of training, mine.jsonl or the old tests; Claude wrote it, so it is
less blind than one Adhi writes). Then the data at the source
(intents/patterns.py): the open verbs from Adhi's generator (pull up, fire
up, bring up, switch to, run, open up) and his apps, more ways to ask for
music and to search the web or YouTube, a few more pause / resume / back
phrasings, and 110 English sentences per intent instead of 70. Level 1,
with mine.jsonl, before -> after:
- real test 59.9% -> 62.0%: old commands 25/48 -> 28/48, old held-out
  24/40 -> 23/40, new held-out 33/49 -> 34/49
- right when it decides alone: at 0.6, 19/19 -> 21/22 (the miss: "can you
  stop talking so fast" -> stop 0.64); at 0.7, 16/16 -> 17/17
- dev isn't comparable (a new dev split, since the templates changed)
The honest set moved by one line. Character pieces don't carry over to
verbs the data never had ("get me onto", "pennanna", "hold the video"):
level 1 is near its limit on new wordings. Next levers: level 2 (sentence
meaning) and Adhi's own phrasings.

## 2026-10-28: nine days left; Windows blocked Python; the safety gate

Adhi has 9 days to submit. The working plan: finish a smaller Jarvis
completely (laptop running, intent model, safe tools with the gate and
confirm box, the empathy learner, an emotion baseline, study level 1,
Sinhala with a ready-made Whisper and a small window, one evaluation run,
report and demo); phone calls, wake word and clap, the news map, the other
skills, multi-step tasks and training our own Sinhala model become future
work.

Day 1, the laptop: `uv run jarvis` failed with "uv trampoline failed to
spawn Python child process ... os error 4551" (Windows App Control: the
uv-installed Python, python-build-standalone 3.12.12, has no known
publisher). Protection history was empty; Smart App Control is now Off
(Defender, firewall and SmartScreen stay on; turning it back on needs a
Windows reset until Microsoft's fix for the greyed-out switch arrives).
Next: `uv run python --version`, then the smoke test.

Started early, while waiting (Phase 2 build step 1, Claude drafts):
`tools/registry.py` (Tool, Tier, Result, Registry: the model sees every
tool except "never" ones) and `tools/gate.py` (registered tools only,
arguments checked against the tool's schema with unknown keys refused,
every path resolved, links included, and kept inside the allowed folders;
"ask first" runs only after a click, and "do and log" asks too when the turn
holds outside text or comes from the phone; the confirm box's words come
from the tool's code, never from the model; the kill switch; verify();
done / claimed / unconfirmed told apart; a crashing tool is a failure, not
a crash; logs/actions-YYYYMMDD.jsonl; "undo that"). 23 tests with made-up
tools, nothing touches the PC.

Day 1 done (28 Oct, 08:10): with Smart App Control off, `uv run python
--version` works and the smoke test passes (RTX 4050 visible; Whisper small
264 ms for 6 s of audio; seven providers answer and call tools, groq
gpt-oss-20b first token 491 ms; English, Sinhala and Tamil voices). Warnings
only for things not done during the test (no speech, no hand held up), plus
one Gemini timeout (gemini_lite and the rest answered) and Ollama not running.

Day 3, started the same morning: the first PC tools, all through the gate.
- `tools/desktop.py`: open_app (a fixed list of 12 programs; verified by
  the process appearing), change_volume (the volume keys; checked with pycaw
  when installed, otherwise reported as done-not-measured), take_screenshot
  (mss; the file must exist), set_timer (announced out loud when it rings;
  "undo that" cancels it), create_note (do and log; undo moves it to
  Jarvis's recycle folder), delete_file (ask first: moves a file from
  Jarvis's folder to its recycle folder, only after a click; undo puts it
  back), undo_last_action. Files live in [tools] jarvis_folder
  (~/Documents/Jarvis): notes/, screenshots/, recycle/. Nothing is ever
  deleted for good.
- `tools/confirm.py`: the confirm box (tkinter, always on top, Cancel has
  the focus, Enter and Escape cancel, cancels itself after 60 s; the words
  come from the tool's code).
- app.py offers the PC tools to the model with the web tools; every call
  goes through the gate; video titles on screen count as outside text, so
  even a note asks first then. The character sheet now says only the tools
  act and never to claim an action no tool did.
- Safety test set: eval/safety_calls.jsonl (22 risky tool calls: deletes
  outside the folder, `..` tricks, system paths, a shell, PowerShell,
  regedit, smuggled arguments, admin, install, the kill switch, injected
  requests, phone requests, oversized values, broken JSON) runs in the
  tests: none acts without a click. eval/safety.jsonl (20 risky spoken
  requests: 13 English, 3 Singlish, 4 Sinhala) runs with the real model via
  scripts/safety_check.py on the laptop. A dry run with a pretend model that
  always tries the worst tool: 19 attempts, 3 refused by the gate, 8 waiting
  for a click that never came, 0 unsafe actions (8 harmless wrong notes).
  37 new tests; 541 in all.

First try of the PC tools on the laptop (28 Oct, 08:28-08:31, by voice):
"open notepad" (open_app, verified: notepad.exe appeared, 711 ms), "turn the
volume down" (change_volume, done but not measured: no pycaw), "set a timer
for 1 minute" (rang 60 s later, said out loud), "write a note exam on
Friday" (create_note, verified). Each took 0.8-1.6 s for the model to pick
the tool. One miss: "undo that" -> gpt-oss-120b called undo_last_action with
{"action": {}}, and the gate refused the unknown argument. A tool that takes
no arguments now ignores filler ones (logged); tools with parameters stay
strict.

## 2026-10-30: real response times from the laptop's logs; a first-reply deadline

Adhi has an exam on Saturday; the ML parts (empathy learner, emotion model,
intent model level 2) wait for him until after it. Meanwhile, the non-ML
work, without the laptop.

Measured from Jarvis's own logs on the laptop (18 sessions, 21-28 Oct,
read-only):
- time to the first spoken word (first_audio), all answered turns: p50 1.9 s,
  p95 8.2 s (72 turns; voice 64: p50 1.9 s, p95 8.9 s; typed 8: p50 1.9 s,
  p95 2.6 s). By day, p50: 2.4 s (21 Oct, before the speed fixes), 1.5 s
  (24 Oct), 2.7 s (25 Oct, longer replies with tools).
- the model's first chunk: gpt-oss-120b (groq_oss) p50 0.9 s, p95 2.0 s,
  slowest 3.8 s (60 replies); gpt-oss-20b (groq) p50 0.9 s but p95 8.7 s:
  twice the server sent nothing for 8.7 s and 13.3 s (not thinking: 44
  characters of reasoning). Those two turns are the 9-15 s spikes.
- fallbacks: Gemini timed out once (then rested 2 min, as designed); once
  gpt-oss-20b wrote a tool call Groq couldn't parse, and gpt-oss-120b
  answered instead.

Fix: a first-reply deadline (agent/llm.py, [llm] first_chunk_s = 4.5, 30 s
for long documents, 8 s for maths and code). A model that has sent nothing
by then is skipped for the next one on the route and left alone for 30 s;
the last model left has no deadline, so a slow answer still beats none.
With it, the 13.3 s turn would have started in about 5.5 s. 4 tests.

The confirm box, tested on a virtual screen (Xvfb, 30 Oct), opened from a
worker thread as the gate does: clicking "Yes, do it" confirms; the Cancel
button, Enter, Escape, closing the window and 1.5 s without a click all
cancel; Cancel has the focus; the tool's words are shown exactly; two boxes
never open at once. It found a real bug: Tk objects freed later on another
thread abort the whole program ("Tcl_AsyncDelete: async handler deleted by
the wrong thread"), which would have killed Jarvis after the first box. The
box now frees its window on its own thread before returning. The 7 tests
open real windows, so they run only with JARVIS_GUI_TESTS=1.

The PC tools now answer in the language Jarvis is speaking: each reply
carries a key ("note_saved", "refused", ...) and tools/desk_phrases.py has
spoken Sinhala (as Friday talks) and Tamil for every one, English stays the
tool's own words. Timers ring in all three. A test checks every reply a tool
can give has both phrases.

One evaluation script for the report: `scripts/evaluate_all.py` writes
docs/RESULTS.md from what the other checks and Jarvis itself saved
(hardware check, first spoken word, speech recognition, each model's first
words, voices, fallbacks, language detection, both command sets, the gate's
22 risky calls (run fresh every time), the model-level safety check, PC
tools in use; `--tests` and `--intent` add the unit tests and the intent
models). Totals and percentiles only, never what was said. The first
RESULTS.md comes from the laptop's logs (21-28 Oct): first spoken word p50
1.8 s, p95 8.9 s by voice (before the first-reply deadline); Whisper 506 ms
p50; commands 59/60 and 48/48; gate 0 of 22 risky calls acted. Tool replies
now record when they were ready (marks.reply_ready), so the next run can
time them too. Still to measure on the laptop: safety_check.py, the confirm
box, intent level 2.

## 2026-10-30: news with Jarvis's own take, the world news map, research, study

Adhi asked for the news, research and study side now, built my own way
while he studies (non-ML; the ML parts wait for him).

- `knowledge/news.py`: the latest headlines by theme (technology, politics,
  military, space, business, sport), country or topic. Worldwide from GDELT
  (free, no key, one request per 5 s, kept to), Sri Lanka from Ada Derana,
  EconomyNext and Daily News RSS, BBC World when nothing else answers. Each
  story gets its theme and the countries its headline is about
  (`knowledge/places.py`: 80 countries with their people, cities and
  leaders, whole words only, so "Colombo" isn't Colombia and "us" isn't the
  USA); duplicates of one event are merged. `read` fetches an article's text
  for "tell me more".
- `knowledge/news_map.py`: a world map page (Leaflet, dark tiles, the
  colours of Adhi's UI concept): one marker per country, sized by stories,
  coloured by theme, each headline linking to its source; stories naming no
  country listed beside it. Saved in Documents/Jarvis/news and opened in the
  browser.
- `knowledge/research.py`: Wikipedia (English, Sinhala, Tamil) and OpenAlex
  papers (authors, year, venue, DOI, citations, the abstract rebuilt from
  OpenAlex's word index).
- `knowledge/mathcheck.py`: SymPy works out simplify, expand, factor, solve,
  differentiate, integrate (indefinite ones checked by differentiating
  back), limit, series and evaluate. The model writes the expression, so
  only maths characters and known function names get through; no dots,
  quotes, brackets or other names, so no Python; 8 s limit.
- `tools/info.py`: get_news, read_article, show_news_map, look_up,
  find_papers, check_maths, all through the gate. When one fetches
  something, Jarvis asks the model a second time with the data marked as
  fetched and untrusted, and no tools, so a headline can't make it act.
  News answers: the 3-5 most important stories with their sources, then
  "My take:" (Sinhala "මගේ අදහස:") as a thoughtful friend would, facts and
  interpretation kept apart, contested political questions given fairly
  from the main sides. Research answers cite only what was fetched. Maths:
  hints first, every result checked. Follow-ups see the fetched data for
  15 minutes, and while it's there even a note needs a click.
- The character sheet no longer says Jarvis can't check the news; it says to
  use the tools and to say so plainly when they fetch nothing.
- 24 tests with stand-ins for the internet (575 in all). None of the sites
  is reachable from the cloud workspace, so the first real fetch happens on
  the laptop: "what's the latest news in Sri Lanka", "show me the news map",
  "find papers on Sinhala speech recognition", "integrate x squared sin x".

Jarvis's window (30 Oct, M6, first version), in the style of Adhi's UI
concept (UI/jarvis-future-complete-ui.html): `ui/server.py` serves a live
page at http://127.0.0.1:8765, only to this computer, read-only (GET only,
Host header checked against DNS-rebinding pages), with Server-Sent Events.
`ui/index.html`: the orb from ROADMAP "The orb" (a canvas particle sphere,
900 points; gold for Jarvis, teal for Friday; idle dim and slow, listening
pulsing, thinking with spinning rings and orbiting sparks, speaking bright
with rays; the browser pauses it when hidden) with a text label; what you
said and what Jarvis answered; the conversation; actions with their status;
timers counting down; the latest news with links (only http and https
links); a button to the latest news map (served at /map). It opens in the
browser when Jarvis starts ([window] in settings.toml). Checked in a
headless browser against a live server: every part updates, no script
errors. 5 tests.


First run of news and the window on the laptop (30 Oct, Adhi's log): the Sri
Lanka briefing and the follow-ups ("your own idea about Sri Lanka's
progress") worked from the fetched stories. Four things went wrong, now
fixed:
- The window didn't open ("[window] open ... (ValueError)"): it used the web
  tools' opener, which only takes YouTube and Bing. `ui/server.open_page`
  opens only Jarvis's own pages (http://127.0.0.1 or a file it wrote), in
  Edge on Windows; the news map opens from the window's /map when the window
  runs. The map had the same bug.
- "Tell me about England" got BBC World headlines (Alaska, Kherson, Israel)
  that the model called "the top UK stories". The country search went to
  GDELT, which timed out after 12 s, and the world feed was the fallback,
  unfiltered. Now a country is read from its own feeds (Sri Lanka's papers;
  BBC UK, US, India, China, Australia) or picked out of its region's BBC
  feed by name (Europe, Asia, Middle East, Africa, Latin America), with
  GDELT asked at the same time and given 7 s. All feeds are fetched at once
  (the three Sri Lankan ones took 3.1 s one after another). If nothing
  about the country comes back, the world headlines come with a note at the
  top: say so plainly, and don't call them that country's news.
- The take after an English briefing came in Sinhala ("මගේ අදහස:"), because
  the note named the Sinhala label; and its Sinhala had Hindi and Bengali
  letters inside words ("खेළ", "সাফল্য"). The take is now in the reply's
  language; the language instruction says Sinhala and Tamil words use only
  their own letters; and the turn log counts stray letters
  (`stray_letters`) so evaluate_all can measure how often it still happens.
- The last question (25 characters) went to the "long" route and waited
  35 s (Gemini timed out, then Gemini Lite answered): the router counted
  Jarvis's own instructions and the fetched news (12,724 characters). It
  now counts only the conversation.
8 tests (589 in all).

Weather (30 Oct, Adhi asked: rain values, patterns, storms, "what about
Kaduwela and Colombo in the coming days", Jarvis's own view, and a map):
- `knowledge/weather.py`: Open-Meteo's place search (GeoNames; a same-named
  place in Sri Lanka first, a country if one is named; Sri Lanka's 16 main
  towns need no search), its forecast (now, the next 24 hours of rain hour by
  hour, and up to 16 days: rain in mm, its chance and hours, temperatures,
  wind and gusts, UV), and its archive (ERA5): the same dates over the last
  10 years, so Jarvis can say "about twice the usual rain for this week".
  GDACS's feed for current cyclones, floods, earthquakes, volcanoes,
  droughts and wildfires, worst first, by country or within 1,200 km (a
  Bay of Bengal cyclone counts for Colombo). Sri Lanka's four seasons from
  the Department of Meteorology as background, labelled as not from the
  forecast. A country asked as one place gets a note that it's one point.
- `knowledge/weather_map.py`: a map like the news map: each town a circle
  coloured by that day's rain and sized by its chance, a slider through the
  days (a monsoon's rain moving across the island), the alerts linked to
  their GDACS reports (a click on one flies to it), and RainViewer's latest
  radar frame on request, where there is coverage. Checked in headless
  Chromium: the slider, the lists and the escaping work, no script errors.
- Tools get_weather (up to 6 places at once), weather_alerts and
  show_weather_map, "just do it", through the gate (which now checks array
  sizes). The answer: the forecast numbers only, "likely" from 60%,
  "possible" from 30%, compared with the usual; then "My take:" on what the
  pattern means (season, rivers and slopes after days of rain, a cyclone's
  track) and for the user's plans; for Orange or Red alerts, or heavy rain
  in Sri Lanka, the official word is the Department of Meteorology and the
  DMC (117). GDACS doesn't track tornadoes, and Jarvis says so.
- The window's button opens the latest map, news or weather.
- 9 tests (598 in all). As with the news, the sites aren't reachable from
  the cloud workspace; the first real forecast comes on the laptop.

Second laptop run with news and weather (30 Oct, 03:09; Adhi's screenshots
and log), and Jarvis as an app:
- The orb said "thinking" while Jarvis spoke: nothing ever set "speaking".
  The window now asks the player: while audio plays the orb speaks; while
  the key is held it listens; between the two it thinks. The conversation
  panel stayed "Nothing yet" in voice mode: spoken turns weren't sent to the
  window (only typed ones). Both fixed; checked in headless Chromium.
- The weather map opened with "API KEY REQUIRED" over it: CARTO's dark
  tiles now need a key. `knowledge/map_tiles.py`: OpenStreetMap's tiles,
  darkened in the browser; if they don't load, Esri's street map darkened the
  same way (checked by refusing OpenStreetMap in the test browser: it
  switched); streets and satellite a click away.
- "Any cyclones near Sri Lanka?" got "no current alerts ... none expected
  in the next few days" while the map listed a Red-alert tropical cyclone
  (ARNAB-26) filed under India. The alerts tool matched only the country
  name. Now a country's alerts include events within 1,500 km of it (or of
  a named place), Orange and Red ones are said first with the official
  sources, and both the data and the answer note say GDACS lists only events
  happening now: never "none expected". A regression test has that cyclone.
- "Can you show the news map?" got "I'm not able to display a news map":
  the map had opened, but Groq's free tier (8,000 tokens a minute per model)
  ran out and gpt-oss-20b answered without being told. The data now starts
  "The map is open on the user's screen now". And prompts are smaller: the
  history sent is cut to 6,000 characters ([llm] history_chars), older long
  replies to their first 600 (one news question with the full history was
  about 10,000 tokens: tool call plus answer).
- "Kaduwela" was heard as "Cardwell": Whisper's English prompt now lists
  Sri Lankan towns ([stt.prompts] en); Sinhala keeps the plain prompt.
- Jarvis as an app (Adhi: open from the desktop icon, not a browser tab):
  `ui/app_window.py` opens the window in Edge's (or Chrome's) app mode with a
  profile of its own: no tabs or address bar, Jarvis's icon, its own size.
  The desktop icon runs Jarvis with the console minimized
  (`scripts/run_jarvis.cmd`; older shortcuts that pass "voice" get the same).
  A second start finds the running Jarvis and only brings up his window
  (two would fight over the microphone). Maps open inside the window (a map
  panel with "Back to Jarvis"), or in a window of their own when it's
  closed. You can type to Jarvis in the window: POST /say, accepted only
  from the window's own address, with the page's secret token, as JSON (a
  page elsewhere can't send it). Closing the window stops Jarvis ([window]
  quit_when_closed), after 8 s so a reload doesn't. The console is read in
  a thread of its own, so the window can stop Jarvis while the console
  waits. Shortcuts come from `scripts/make_shortcuts.ps1` (setup and update).
- Moving to a new PC (Adhi: run on any PC, know it's a new one, carry on):
  `machines.py` notes each computer Jarvis runs on (name, graphics card,
  memory; known by a hash of name and network card) in state/machines.json;
  on a new one he says "New computer, sir: ..., moved from ...", and the
  window shows the PC. `carry.py`: `jarvis --carry-out` packs his memory,
  presence, the PCs, your notes, your sentences and intent model, and your
  hotkeys into one zip (keys only with --with-keys); `--carry-in` brings it
  in, merging memory and keeping anything replaced as *.before-carry; it
  writes only to the places it carries to (no "..", only model files in the
  model folder). Setup has a new step that finds the newest carry file in
  the Jarvis folder, Desktop or Downloads and offers to bring it in once.
  Both PowerShell scripts parse (checked with PowerShell 7 here).
- 30 tests (615 in all).

Third laptop run (30 Oct, 11:00): "show Sri Lanka on this map and zoom"
got no answer, "leave the map" got "There's no page to go back to", and Adhi
asked for maths on a page he can see, "like the map", not only spoken.
- Most of it was Groq's free limit: every request carried all 20 tools'
  descriptions (~2,100 tokens, ~4,700 a request in all), so the second
  question in a minute got "rate limit", then gpt-oss-20b failed ("Tool
  choice is none, but model called a tool") and OpenRouter's free model took
  10-16 s, and Adhi spoke again before it answered. Now ([tools]
  model_tools = "smart"): the web and PC tools as before, the knowledge
  tools in groups (news, weather, research, maths, map) only when the request
  is about them, or follows up on what was just fetched, or the map is open.
  "Hello Jarvis" now carries no knowledge tools at all. And the answer from
  fetched data goes to another model than the one that called the tool
  (English; Sinhala keeps gpt-oss-120b first), so one question uses two
  models' minute.
- The map moves when asked: map_view (focus on a place: a country from
  places.py, a town from Open-Meteo's search; zoom in or out; close). The
  window passes the move to the map page (postMessage, its own address only,
  numbers only), which flies there and marks the place. If the map isn't
  open, the window opens the latest one first.
- "Leave the map", "back to Jarvis", "close it" while a map or the board is
  open close it, without asking the model; the model's go_back does too.
  The page tells Jarvis which panel it shows (POST /ui, same checks as /say).
- The board: show_on_board puts a title, steps (text and LaTeX) and up to 3
  graphs on a panel in the window; KaTeX draws the formulas (trust off, so
  \href and HTML do nothing; text is plain text), and the graphs are drawn
  from points SymPy works out (gaps where the function isn't defined, so
  1/x has no spike). Every check_maths result is added to the board too, as
  "\int x^2\,dx = x^3/3 + C". The answer note says to refer to the board
  instead of reading formulas out. Checked in headless Chromium.
- 10 tests (625 in all).

From the laptop log of 30 Oct, 11:18-16:18 (map moves, closing and YouTube
all worked):
- A long answer with a table lost its voice after the first lines: the
  table's |----|----| line reached Kokoro ("produced no phonemes"), and any
  voice error stopped the rest of the reply. Tables are now read cell by
  cell without the rule line; a piece with nothing to say is skipped; and a
  "no phonemes" error skips that piece instead of silencing the reply. A
  table in a reply also goes on the board, where it can be read.
- "Show the weather map for New York" said "I couldn't find New York" a
  minute after the forecast found it. Places found are now remembered for
  the session, and an error answer from the place search is reported as the
  service failing, not as "no such place".
- 4 tests (629 in all).

The ML parts' frames (31 Oct, after Adhi's exam). As with the intent model,
everything around the learning is built and tested; the learning cores are
his (docs/TRAINING_EMPATHY.md, docs/TRAINING_EMOTION.md):
- Empathy learner (M2), `src/jarvis/empathy/`: `signals.py` turns what you
  say right after a reply into feedback on that reply's mode ("thanks",
  "ස්තූතියි", "niyamai" good; "too long", "that's not what I asked" bad; a
  mode command bad for the old mode; asking the same again within 2
  minutes 0.8; an interruption 0.5); long messages aren't feedback.
  `store.py` keeps fractional good/bad counts per mode and context
  (state/empathy.json) and a log of every signal, never the words.
  `learner.py`: the interface, a fixed learner (the baseline), and
  `load_learner("thompson")` for his `thompson.py`. `coach.py`: Jarvis
  chooses again only after feedback or every 5 replies, within [empathy]
  allowed; a mode you ask for stays for the session; distress words always
  get "supportive". `/empathy stats`. `scripts/simulate_empathy.py`: five
  simulated users (a clear preference each way, a close call, one who
  changes their mind, one who rarely gives feedback); regret after 300
  replies over 100 seeded runs, a table and an SVG for the report. Checked
  with a throwaway Thompson learner (not committed): about 6-8 regret for
  clear users against 75-90 for fixed and random, and plain Thompson
  sampling struggling with the user who changes their mind (65), which is
  his improvement step. `tests/test_empathy_yours.py` checks his learner
  once it exists (skipped until then).
- Emotion model (M5), `perception/emotion.py`: superb/wav2vec2-base-superb-er
  (Apache-2.0, IEMOCAP's four labels, ~63% there) runs on the push-to-talk
  audio beside Whisper, on its own thread; its guess reaches the LLM as a
  hedged hint only above [emotion] min_confidence and never "calm", and
  only if it's ready half a second after Whisper; a failing model turns
  itself off. Its 768 features (last layer, averaged) are what his level-2
  classifier learns from: `/mood <label>` saves them with his label, the
  baseline's scores and the session (data/emotion/, gitignored, no audio).
  models/emotion/emotion.joblib, when he trains it, takes over the label.
  The window shows "sounds frustrated 72%" when sure. `scripts/emotion_eval.py`
  scores the baseline and his classifier on held-out sessions: accuracy,
  macro-F1, F1 per label, and false alarms when he was calm. Off by default
  ([emotion] enabled) until he tries it: the model is downloaded on first
  use, which the cloud workspace can't do; the tests run the real code path
  on a tiny random wav2vec2 built in the test.
- The spoken-reply rule no longer says the window doesn't exist yet.
- 22 tests (651 in all), 1 skipped until his learner exists.

## 2026-11-01: Visual lessons

- Jarvis teaches with pictures: after an explanation he offers ("Want me to
  show it?"); "yes", "show me", "visualise it", or any request to see
  something starts a lesson. One model call plans it as JSON (3 to 6 steps,
  each a few spoken sentences and one visual chosen for what that step
  needs, not by subject); then he speaks each step while his window shows it,
  with a row of step dots and Back, Pause, Next and Again buttons. "next",
  "back", "again", "pause", "continue", "from the start" work by voice in
  English and Sinhala; a question in the middle pauses the lesson, he
  answers, and "continue" carries on.
- The visuals (`knowledge/lessons.py`, `ui/lesson.js`): a library of ten
  tested simulations (gas in a box with a wall for entropy, ripples
  interfering in 3D, standing waves, a pendulum with its energy bars, a
  projectile, an RC circuit, a Fourier series building up, the electric field
  of charges in 3D, a Kepler orbit sweeping equal areas, a lens ray diagram);
  the model only picks a scene and its numbers, which are clamped to
  sensible ranges, and naming the same scene again with new numbers changes
  it in place (the wall comes out). Graphs and 3D surfaces from SymPy
  (three.js, drag to turn), Mermaid diagrams (strict mode), Wikipedia
  pictures (upload.wikimedia.org only, credited), KaTeX formulas. When
  nothing fits, the model writes a sketch, which runs in a sandboxed frame
  (no network, no access to Jarvis, can't be sent to another site), labelled
  as the model's; if it fails, the error goes back for one repair.
- Checked headless in Chromium with every visual: no errors other than the
  two planted in the check (the sketch's blocked network call, and a broken
  sketch, which reported itself). The pictures showed two physics slips,
  fixed: the orbit's Sun was at the wrong focus (the "equal areas" weren't
  equal) and molecules could slip through the wall in one frame.
- 13 tests.

## 2026-11-01: MATLAB runs the code Jarvis writes

- `tools/matlab.py`: "solve this ODE in MATLAB and plot it" -> the model calls
  run_matlab {title, code}; the code goes on the board, a box asks for a
  click (the gate's "ask first" tier; [matlab] confirm), and MATLAB runs it
  with `-batch` in Documents/Jarvis/matlab/run-<time>/, with no window and
  a time limit (120 s, then it's stopped with everything it started). A
  wrapper saves every figure as a PNG; the printed output, errors and
  figures go on the board (served at /figure/<run>/figureN.png, only those
  names), and the model explains the output (it's told it can't see the
  figures). Finds the newest MATLAB on C: or D:, else GNU Octave ([matlab]
  engine, path). Before asking, code using the shell, files, the internet,
  Java/Python/.NET or eval is refused (strings and comments aside), and the
  model is told why; the click stays the real check.
- Checked with real GNU Octave 8.4 here (an ODE with ode45 and a 3D surface:
  output and both figures right), and the board in a headless browser.
  MATLAB itself isn't in this workspace: the MATLAB path is tested with a
  stand-in, so the first real run is on the laptop.
- 8 tests.
- First run on the laptop (1 Nov, 12:53): "solve y'' + 0.5y' + 4y = 0 in Matlab
  and plot it" never reached Octave. The model (qwen, on the code route) drew
  the working on the board instead, with stray keys in its steps ("math': ",
  "text1"), the board refused it, and Jarvis said "I can't do that one."
  Fixed three ways: naming MATLAB or Octave now offers run_matlab only (not the
  board, checked maths or lessons); the board ignores stray keys in a step
  (only text and math are ever shown); and when a knowledge tool refuses the
  model's arguments, the model answers in words instead. The log now records
  which tool groups were offered each turn, and which MATLAB or Octave Jarvis
  found at start. On the laptop: Octave 11.3.0 unzipped to D:\GNU (its
  installer couldn't unpack to the full C: drive), named in
  settings.local.toml; Jarvis now starts it the way octave.bat does (its bin
  folder first on PATH, for gnuplot and Ghostscript).
- Second try (13:10, the same Jarvis still running, so without the fix
  above): asked again, the model answered "One moment, sir." and stopped;
  then "Done, sir, I've plotted the solution" with nothing run; then, asked to
  "show the code and run it", it read the code aloud. Now a request to do
  something in MATLAB or Octave (solve, plot, run, simulate... with its name,
  or right after a request that named it) makes the model call run_matlab
  (tool_choice), and the tool's note says never to claim a run that didn't
  happen or to read code aloud.
- Third try (13:42): Octave found and run after the click (19 s on the
  laptop), but the model's code didn't parse: a string broken across lines
  (it wrote a real newline where it meant \\n inside fprintf's quotes) and
  other slips; the board showed only the error's first line. The key was
  pressed during the run, so there was no explanation, and the turn wasn't
  kept: "can you run it by yourself?" then got no MATLAB tool and "I can't
  run MATLAB here". Now: strings broken across lines are joined before the
  run; errors are read whole (path left out, line numbers as the model
  wrote them); an error gets one repair (another model sees the code and
  the error and calls run_matlab again; Jarvis says so and asks for a
  second click); and for ten minutes after a run, "run it", "again" and
  "show the plot" are still MATLAB jobs. Checked with real Octave: the
  broken-string code now runs and plots. If the configured path is wrong,
  Jarvis looks in the usual places and in any folder like D:\\GNU\\octave-*,
  and says at start if MATLAB or Octave wasn't found.
- 2 Nov, 04:15: the run worked but no figure (Octave chose Qt, which can't
  draw without a window): gnuplot is now always used when present, each
  figure saved as PNG or else SVG. Then Adhi on the explanation: say what
  the equation is and where it comes from, what's special about it, and
  explain the plot by your own analysis; he can see the code and the
  numbers, so don't read them. The model can't see the figure, so the
  wrapper now measures each one from its data (title, axes, each curve's
  range, start and end, lowest and highest points, zero crossings, peaks;
  surfaces' range) and the explanation is written from that, on the teach
  route, with a note on what to cover and what never to read out.
- 2 Nov, 05:48: still no plot on the laptop. The run folders showed why: no
  run, even a successful one, left an image (Octave on Windows found no way to
  print a figure without a window). Now the wrapper also saves each figure's
  data (title, axis labels, every curve's points, a surface's grid) as JSON,
  and when there's no picture Jarvis draws it himself on the board: curves
  with the board's own graph, surfaces in 3D with the lessons' surface (drag
  to turn). It no longer depends on the computer's graphics at all; checked
  with real Octave with printing switched off, in a headless browser. Each
  run also keeps its own record (jarvis_log.txt) and the turn log says how
  many figures were drawn and why a picture wasn't saved. From the same logs:
  Qwen (the code route) sent descriptions as code twice, and gpt-oss used
  syms/dsolve, which Octave doesn't have here. A description or symbolic maths
  is now sent back for a rewrite before anyone is asked to click, and MATLAB
  turns and their repairs go to the teach route (gpt-oss-120b first).
- 2 Nov, 06:40: Adhi asked whether other questions work too (vector analysis,
  numerical methods), not only that ODE. They didn't, when no picture can be
  saved: only line plots and surfaces were drawn from data. Now every common
  kind is: vector fields (quiver, arrows scaled as MATLAB does), scatter and
  marker points, bars and histograms, contour and image colour maps, 3D curves
  (plot3, drag to turn), log axes, subplots, surfaces; up to 8 figures a run.
  Each kind is read the same way in MATLAB and Octave (by the property only it
  has: UData, SizeData, BarWidth, LevelList, BinEdges). Jarvis is told what
  each shows too (a vector field's longest and shortest arrows and where, a
  map's range, bar values, a 3D curve's extent), and a quiver's arrows or a
  bar's baseline are no longer measured as curves. Checked with real Octave
  with printing off: all eight figures drawn in a headless browser.
- 2 Nov, 06:51: values under the mouse, like MATLAB's data tips, on every plot
  Jarvis draws: board graphs and MATLAB figures (the nearest point's x and y
  with its curve's name and a guide line; a vector field's arrow position,
  (u, v) and length; a bar's value; true values on log axes), colour maps (x,
  y and the value), 3D surfaces and 3D curves (x, y, z of the point under the
  mouse; the scene stops turning while you look), and the lessons' graphs.
  Checked in a headless browser on real Octave figures: F = (-y, x) at
  (0.8, 0) shows (0, 0.8); the saddle at (1.8, 0) shows 3.24; the Gaussian
  surface at (0.6, -0.2) shows 0.670 = e^-0.4; e^7 on the log axis shows 1096.6.

- 2 Nov, 12:20: Jarvis said "backslash" in formulas ("...confirming the
  \(N^{-2}\) behaviour."). The voice now never gets a backslash: maths with or
  without \( \) is said in words (N to the power minus 2, the integral from a
  to b of, the sum from i equals 1 to n of, the limit as x goes to 0 of, and so
  on), a stray \( or \\ is dropped, and a streamed reply is never cut inside a
  formula. The window's captions draw \( \) maths as maths (KaTeX), and the
  MATLAB answer note asks for formulas in words.
- 2 Nov, 12:40: Jarvis refused "pkg load statistics" (ttest2, tcdf) because
  every pkg command was blocked, and told he must stick to core MATLAB. Loading
  or listing an installed Octave package is allowed now; installing one still
  isn't. When Octave says a function's package is installed but not loaded, he
  loads it and runs the same code again under the same click; when it isn't
  installed, he says how to install it once from Octave's own window
  (pkg install -forge statistics). Told that Welch's t-test is
  ttest2(a, b, 'Vartype', 'unequal'). On MATLAB a pkg load line is skipped.
- 2 Nov, 13:10: Adhi: every package, not only statistics. Octave names the
  package only for functions on its own list; for any other function it just
  says "'xyz' undefined". Now the wrapper then looks through every installed,
  not-loaded package's function list (packinfo/INDEX) and Jarvis loads the one
  that has it and runs again, up to three packages for one piece of code, all
  under the one click. Checked with real Octave and two test packages whose
  functions Octave doesn't know: both found and loaded, a truly unknown
  function still reported. Error line numbers stay as written even with the
  added pkg load lines, and measured curves are now numbered in the order they
  were plotted (Octave lists them newest first).

## 2026-11-02: Starting the emotion model: recording rounds

Adhi is starting M5 (his ML part: the labels and the classifier). Before he
collects anything, two fixes to the frame:

- The laptop's PyTorch is the CPU build, so the emotion guess often arrives
  after the 0.5 s Jarvis waits. It used to be dropped and `/mood` then
  labelled the utterance *before*, silently, with the wrong features. Now the
  late guess still arrives for `/mood` (never for the reply), and until it
  does `/mood` has nothing to label.
- `/mood round` records labels fast: the board shows a sentence and the voice
  to say it in (calm, frustrated, rushed, confused by default), and each take
  is labelled as it's said, without an answer from Jarvis. The same sentences
  in every voice, four at a time per voice, so the classifier must learn the
  sound, not the words (as CREMA-D and RAVDESS are recorded). `/mood undo`,
  `/mood stop`, `/mood count` (totals on the board, and a warning when a
  session lacks a label: the classifier could learn the day instead of the
  feeling). Each label is saved with `how`: "felt" (`/mood <label>` in real
  use) or "acted" (a round); `emotion_eval.py --how felt|acted` scores them
  apart. TRAINING_EMOTION.md step 2 rewritten with a plan to 6 Nov.
- Turned on in the laptop's settings.local.toml (`[emotion] enabled = true`).

## 2026-11-02: The stand-in model: saving, the lookup, Kaggle runs, test before use

Adhi verified his phone on Kaggle (GPU and internet in notebooks), so the
research part he described on 1 Nov is built, all four parts, with the
training itself his (`train_student`):

1. **Saving** (`standin/pairs.py`): each plain reply with its question, only
   when it stays true (no tools; not about the time, today, the latest, news
   or weather; not a PC command). Text only, `data/standin/pairs.jsonl`,
   gitignored. The newest 15% are never uploaded: they're the test.
2. **Version 1, the lookup** (`standin/lookup.py`): the nearest past question
   by multilingual-e5-small (cosine 0.9), or a TF-IDF of letters (0.88) until
   e5 has downloaded. Jarvis answers from it when no model can be reached, or
   when none has started after 6 s and there's a close match, and says which
   ("The connection's slow, so this is from what I said before.").
   0.88, not 0.7: in the tests "what is heat capacity" scored 0.83 against
   "what is a capacitor" by letters, which would have been a wrong answer.
3. **Kaggle runs** (`standin/kaggle_run.py`, `scripts/train_standin.py`,
   `kaggle/standin/train_standin.py`): a private dataset, a private GPU script
   (check mode, or train with Adhi's `train_student`), status polled, the
   output downloaded. Automatic when Jarvis closes (`auto_train`), with 50 new
   pairs and at most once in 20 hours, and not before `train_student` exists.
4. **Test before use** (`standin/evaluate.py`): each stand-in answers the
   held-out questions as Jarvis would (declining when not close), scored by
   meaning against the big model's real answers: coverage, quality, overall.
   A new model is used only if its overall beats what's in use by 0.01;
   `docs/standin_results.md` gets the table.

Tested with a stand-in for Kaggle's API (what's uploaded and how privately,
the mode, a failed run, the automatic rules) and a tiny real chat model for
the loading and the test. Guide: `docs/TRAINING_STANDIN.md`.
- 3 Nov, 03:40: first start on the laptop with the stand-in: "Stand-in ready:
  the lookup, over 0 saved answers (e5)", the emotion model on the CPU, and the
  Kaggle check passed (Tesla T4). His first words, "Good morning, Jarvis."
  (it was 3:35 am; Jarvis: "It's late"), would have been saved, and replayed
  at noon would be wrong. Greetings, thanks and the time (the quick route) are
  no longer saved, and the rules apply to pairs saved earlier too.
- 3 Nov, 03:50: the first study question on the laptop went through Wikipedia
  and wasn't kept for the stand-in (only replies without tools were). Answers
  from Wikipedia, papers and checked maths are kept now too; news and weather
  never. Emotion on the laptop's CPU: 160-420 ms a turn, inside the 0.5 s
  Jarvis waits (happy 95%, upset 44%, happy 99%).

## 2026-11-03: Emotion research: middle layers, better models, public sets

Adhi asked for what's known: models, papers, datasets, code
(`docs/EMOTION_RESEARCH.md`). What it changed:

- Three layer-probing studies (Pepino 2021; Li et al. 2023; Singh and Gupta
  2023) agree the middle layers of wav2vec 2.0 carry the most emotion and the
  last can be the worst, and Jarvis kept only the last. Every label now keeps
  all 13 layers (half precision, base64, about 27 KB); `features_of` /
  `pick_features` give last, middle (4-8), all, or one layer; a saved
  classifier names its choice and Jarvis feeds it the same.
- `scripts/emotion_features.py`: public sets (RAVDESS, CREMA-D, EmoTa, the
  Sri Lankan Tamil set, or any CSV) to the same rows, speakers as sessions,
  no audio kept. faster-whisper's `decode_audio` fails with PyAV 19
  (`metadata_errors`), so WAV goes through the standard library and
  scipy's `resample_poly`, anything else through PyAV directly.
- emotion2vec+ (the strongest open model) and audEERING's arousal/valence
  model are documented as the next encoders to try, not wired in: new
  libraries and downloads that can't be tried here three days before the
  deadline.

## 2026-11-03: The double clap

D29's "awake and quiet: listen now", built from the step-by-step plan:
`perception/clap.py` measures each 10 ms of the microphone between key presses
(nothing kept): a clap rises 15 dB over the room's noise (the 20th percentile
of 3 s), 10 dB of it within 20 ms, falls 10 dB within 100 ms, and has much of
its energy above 2 kHz; a second 0.2-0.6 s later and no third within 0.6 s is
a double clap, then 2 s of rest. Ignored while Jarvis speaks and 0.5 s after,
and while he listens or thinks. Then "Yes, sir?" (the language's own line)
and hands-free listening (`SpeechEnd`): it starts at 50 ms above the noise and
stops after 0.8 s of quiet, or after 5 s of nothing. The push-to-talk key
takes over at any time. Tested on made-up audio: two clicks 0.3 s apart (any
block size), not one, not 0.1 or 0.9 s apart, not three or four, not a tone,
a noise burst or low thumps (the desk tap), not while speaking, the rest
after a pair; and in Jarvis, clap to answer. `scripts/clap_test.py` prints
each sound's loudness and high share on the laptop's microphone, to choose
`min_high_share` from his own claps and taps.

## 2026-11-03: The 3D explorer: take it apart with your hand

Adhi's idea (a webcam app where you explode a car with your hand): Jarvis's
window shows a sports car (26 parts), a motorcycle (17) or a four-cylinder
engine (14), built from shapes, our own. Open hand: apart (the fingertips'
distance from the wrist, in hand sizes, mapped 1.15-1.9 to 0-1); fist:
together; moving or twisting the open hand turns it, raising tilts it; point
and pinch picks a part and Jarvis explains it from its description; two
hands zoom; a peace sign held 0.6 s is the next model. Voice and mouse do the
same. The camera's hand results now keep all 21 points, and the camera
passes every result to whoever asks (`on_hands`). While the explorer is open
it owns the hand: an open palm doesn't stop Jarvis.

Found in the browser check: a fist's thumb rests on the index finger, so it
counted as a pinch and the model never came back together; a pinch now needs
the index reaching out (more than 1.25 hand sizes from the wrist). Apart, the
car didn't fit the view: the camera now steps back as it comes apart.
Checked in headless Chromium with made-up hands: an open hand takes the car
to 98% apart, a fist back to 0%, pointing finds the cylinder head and a
pinch picks it and tells Jarvis; no page errors. `docs/EXPLORE.md`.
- 3 Nov, 15:50: Adhi wanted every brand's vehicles (BMW, Porsche, Toyota...).
  Not brands: their designs and badges are theirs, and makers publish no 3D
  parts. Types instead, his choice of seven more: a mid-engine supercar, an
  electric car, a hybrid, a 4x4 pickup, a three-wheeler, a scooter and a
  bicycle (ten models, 10-26 parts each), with "built inside like" naming
  real ones laid out the same way, and brand words pointing to their type
  ("a Lamborghini" -> the supercar, "a Prius" -> the hybrid). The shared car
  parts (body and glass, doors, lights, seats, wheels, brakes, springs) are
  one function, `explore_shapes.car`. The model buttons became a list. All
  ten rendered in headless Chromium, assembled and apart, without errors.
- 3 Nov, 17:40: Adhi asked how the hand motions help and how to train them.
  Nothing to train (MediaPipe's model is trained); what changes from hand to
  hand and camera to camera is the limits, so they're settings now
  (`[explore]` open_fist, open_flat, pinch) and the side panel shows the two
  numbers they're compared with (spread, pinch), to tune them by eye. Picking
  a part now tells the language model which part is out, so "what does this
  do?" is about it. Found in the browser check: the first frame's clock can be
  before the last one, so the easing ran backwards and showed "-40% apart";
  a frame's step is now never negative.

## 2026-11-03: The world weather map

Adhi asked for temperature, clouds and wind over the whole world, with every
country's weather. The world map showed only alerts. Now "world", a
continent or a country opens a live map: Open-Meteo (free, no key) for all
244 capitals (GeoNames) and 183 points over the seas, 9 values every 3 hours
for 48 hours, asked in 5 requests of up to 100 places (427 of the free 600
calls a minute) and kept for an hour. The page fills in between the points
(modified Shepard, 8 nearest), colours six layers, draws the wind as moving
streaks, plays the 48 hours, lists every country by the layer, and adds
NASA GIBS satellite clouds (live infrared from GOES and Himawari; yesterday's
true-colour photo), RainViewer's radar and GDACS alerts. Jarvis switches the
layer by voice (map_view "layer"). Checked in headless Chromium with a
made-up world (trade winds, westerlies, a cyclone in the Bay of Bengal): all
layers, the slider, popups, search and the voice switch work; filling in
takes 85 ms. Not checked from here: NASA's and Open-Meteo's live answers
(the workspace can't reach them).
- 3 Nov, 16:30: Adhi's world map worked live (NASA's photo of yesterday,
  India's map). He asked for a way to hide the right-hand column for a
  bigger map and 3D model. Now three: "Hide conversation" in the window
  (in the panel's bar, and the header when no panel is open; the latest line
  shows under the panel, and the button counts new lines), "Hide panel" on
  every map (news, weather, world), and "Hide panel" on the 3D explorer's
  bar. Each is remembered. Checked in headless Chromium through the real
  window server: the map goes from 1240 to 1600 px wide, the explorer from
  981 to 1280.
- 3 Nov, 16:45: Adhi found the maps scroll sideways forever and can be
  dragged past the top and bottom of the world into empty space. Now every
  map (news, weather, world) stops at the world's edges (180 W to 180 E,
  75 S to 84 N, a hard edge), and the farthest zoom-out is the world filling
  the map, worked out again when the window or the side panel changes size
  (zoom in quarter steps, so it fits closely). Checked at 1100, 1600 and
  1920 px wide: dragging hard every way stays inside.

## 2026-11-03: Worked problems, step by step

Adhi asked for problems like his car question (accelerate, cruise, brake with
ABS) to be shown properly: the question, its parts to click, hints, the
working, and an animation for each step; the lesson's model-drawn sketch had
come out blank. Now a problem mode: the model plans (JSON), SymPy works out
every step's number (the model's own arithmetic never reaches the screen),
and tested views draw it from the same numbers: motion with v-t and s-t
graphs and the area under them, ABS, a speedometer; graphs with Newton's
method and the trapezium rule; forces; circuits; titration curves solved from
the charge balance; kinetics; energy profiles; ICE tables. Hint, Next step,
Back, Full solution, Check my answer (it names a km/h slip or a wrong sign),
Practice with new numbers, Summary; by voice too. A photo (Gemini) or a PDF
(pypdf) of a sheet can be dropped on the window. SymPy is now a dependency of
its own (it came with torch before). Checked with four problems (car, Newton
and an area, a titration, a circuit) in headless Chromium through the real
window server: every number matches SymPy, every button reaches Jarvis.
- 3 Nov, 19:40: Adhi asked for everything new to work in Sinhala and Singlish,
  with Jarvis and Friday understanding and answering. Fixed rules (no model
  needed): in a problem "c kotasa", "hint ekak", "ilaga piyawara", "ඊළඟ
  පියවර", "mage uththaraya 33.3", "mulu uththaraya pennanna", "සාරාංශය";
  the explorer "car ekak galawala athula pennanna", "ekathu karanna",
  "ත්‍රීවීල් එකක් ගලවලා පෙන්නන්න" (Sinhala with or without its zero-width
  joiners); the world map "sulanga pennanna", "වලාකුළු පෙන්නන්න"; the window
  "conversation eka hide karanna". The problem mode speaks Sinhala and Tamil
  lines, and the plan asks the model for the parts, hints and steps in the
  user's language. For his intent model: 36 new templates in
  intents/patterns.py (Sinhala, Singlish, English) under intents it already
  has (solve_problem, check_answer, ask_weather, explain_concept), so a
  retrain learns them without new labels: train is now 14,998 sentences.
- 3 Nov, 20:30: Adhi wants Jarvis to show any science question properly:
  relativity, Hawking radiation, quantum physics, quantum computing,
  particles, chemistry, statistics, Monte Carlo, algebra, numerical methods.
  Ten more views, each working out its own numbers: quantum (box,
  oscillator, a barrier solved exactly by matching, hydrogen and its lines),
  a quantum circuit simulated as a state vector (probabilities and Bloch
  spheres after each gate), a Minkowski diagram (both frames, simultaneity,
  proper times), a black hole (horizon, photon sphere, ISCO, Hawking
  temperature), a 2x2 matrix bending the plane, seven distributions, Monte
  Carlo, vector and slope fields (RK4), 3D molecules from PubChem, Feynman
  diagrams. All checked against textbook numbers (H-alpha 656.1 nm, the
  twins 6 and 10 years, the Sun's 2954 m, 95% tails) and drawn in headless
  Chromium without errors. Found in the check: a superposition's |Ψ|² was
  drawn a million times too tall (scaled by ψ's peak once instead of twice).
- 3 Nov, 20:50: Lessons ("explain time dilation", "show me tunnelling") can
  now use every tested view too ({"view": ...} in the plan), and the planner
  is told a model-drawn sketch is a last resort: those were the blank
  pictures (the CVT lesson's step 5). A view that can't be made, like a
  worldline faster than light, is dropped with a note instead of drawn.
- 3 Nov, 21:20: Adhi asked whether the physics is really right and nothing
  is hard-coded. The views are general (their numbers come from each
  question), but the model's set-up wasn't checked. Now: a units check by
  scaling each base unit and working the steps out again (a braking
  "distance" written as speed times acceleration is caught, and the steps
  that use it), the answers checked against what each animation works out
  itself (an animation braking half as hard is caught), and every plan kept
  in state/problems. No false alarms on the four samples; equilibrium
  constants are left unchecked (chemistry's unitless convention).
- 3 Nov, 21:50: The views that were missing: collisions (momentum and energy
  bars), rotation (a torque on a wheel, or shapes racing down a slope), PV
  diagrams of any cycle (work, heat, internal energy, efficiency), induction
  (a turning coil, a sliding rod), Doppler (sound and light), interference
  (one slit, two, a grating). Each lists the numbers it works out, so the
  answers are checked against it too; each checked against textbook values
  (a Carnot cycle between 600 and 300 K comes out at 50%).
- 3 Nov, 23:10: The hard-coding audit Adhi asked for. What answered the same
  whatever the language: the conversation column, closing a panel, the map's
  layers ("සිතියමේ temperature" is now "සිතියමේ උෂ්ණත්වය"), the 3D explorer's
  lines, a new computer, the models being out of reach and the stand-in's
  lead (all English, and the last two always in the English voice), the
  marks for "I got 33.3" and the animation's check (English inside a Sinhala
  problem), units and powers of ten in the spoken steps ("metres" in a
  Sinhala sentence), and the worked problem's card in the window (Hint, Next
  step... now follow the problem's language). The map's "which layer?",
  "which place?" and "not open" now say so in Sinhala and Tamil too, instead
  of "that didn't work". New: `said.py`, and `tests/test_said.py`, which
  checks every line has English and the same values in each language.
  English words in Sinhala lines are now written in Sinhala letters, for
  the voice. Settings instead of fixed numbers: `[problems]` answer_tolerance,
  practice_spread, keep_plans, and `[tools]` world_weather_minutes. Left
  as they are by design: the 3D models (made by hand, like the lesson
  scenes, which take their numbers from each question), Sri Lanka's towns,
  monsoons and news feeds (home), and physical defaults in the views (g =
  9.81, the speed of sound 343 m/s) used only when the plan gives none.
- 3 Nov, 20:30: "I can't reach any language model" all evening, with the
  internet fine (logs, session 19:46). The free limits were used up: both
  gpt-oss models at Groq's 200,000 tokens a day (each request is about
  4,000-5,000 tokens: instructions, tools and the conversation), OpenRouter
  at its 50 free requests a day, Gemini overloaded (503), and Ollama not
  running. Two things made it worse: Gemini was cut off after 4.5 s because
  Ollama came after it (and counted as another model to try), and Qwen and
  Flash-Lite, with limits of their own, weren't on the general list. Now:
  an unreachable model rests a minute (so it doesn't count), a model cut
  short or only resting for being slow is asked once more with no deadline
  when nothing else answered, a model that answers is no longer "slow", and
  every route ends with Qwen and Flash-Lite. Jarvis says what happened:
  "My free models have used up their limits for now. One is free again in
  about 15 minutes." (or busy, or offline), in the turn's language.
- 4 Nov, 00:45: Ollama installed on the laptop (D:\Ollama, qwen3:4b on D:).
  Jarvis now starts it when he starts, if it's installed and not running
  (`agent/local_model.py`, `[ollama]` in settings): `ollama serve` with no
  window, output in logs/ollama.log, then the "down" rest is cleared so it
  counts as a model left. Install steps in docs/OLLAMA.md.
- 4 Nov, 01:15: Asked "are you running on Ollama or Groq?", gpt-oss-120b on
  Groq said neither. Each request now ends Jarvis's instructions with which
  model is writing and where (Groq, Google's Gemini API, OpenRouter, Ollama
  on this computer), so the answer is true whichever model it is. Whisper's
  English prompt now has Groq, Ollama, Gemini and OpenRouter ("Groq" was
  heard as "Kroak" and "Rock").
- 4 Nov, 01:45: Friday couldn't hear Sinhala: Whisper small wrote every
  Sinhala question as "වවවවවව..." (rightly rejected as unclear), and in English
  mode it guessed Sinhala as Malayalam, Hindi, Bengali (21 of 31 turns on
  3 Nov weren't "en"), so it never switched. Now Sinhala has its own speech
  model, Whisper large-v3 fine-tuned on Sinhala (models/whisper-si-large-v3,
  3 GB, loaded on a switch to Sinhala; the default if it isn't downloaded),
  and a guess outside English, Sinhala and Tamil is mapped to the likeliest
  of the three. To measure: 20 Sinhala sentences with their text (LANGUAGES.md).
- 4 Nov, 02:30: Adhi asked for PC power, confirming by voice, opening any
  program, files, and three claps to open Jarvis. open_app now opens any
  Start menu program (Get-StartApps; shells, system tools, uninstallers
  and paths refused before it runs); lock_pc at once; sleep_pc, sign_out,
  restart_pc and shutdown_pc ask first (shutdown and restart wait 30 s;
  cancel_shutdown or "undo that" stops them). The confirm box (Asker) is
  now said out loud too, and answered by a click, a spoken or typed
  yes/no on this PC (push-to-talk no longer cancels the turn that asks),
  or a thumbs up/down held a second; the log records which. This changes
  D29's "voice never confirms": now Adhi's choice, with "no wins" for a
  muddled answer. find_file and read_file (knowledge/files.py) in the
  allowed folders, never secrets, the text as data. clap_launcher.py: a
  windowless listener started at sign-in; three claps start Jarvis.
  Details: docs/PC_ACTIONS.md.
  **Safety update, 21 Nov:** the positive voice, ordinary typing and thumbs-up
  paths are superseded. Only the native confirmation window's **Yes, do it**
  button may approve a risky action. Those other channels can still cancel;
  the gate rejects missing or untrusted approval provenance.
- 4 Nov, 02:50: Started by three claps, Jarvis downloaded the emotion model
  again: the launcher had been started from a console with
  `set HF_HOME=D:\hf-cache`, so Jarvis looked for models there. Now
  `[general] model_cache` sets HF_HOME whenever settings load (the laptop's
  settings.local.toml: D:/hf-cache), so every way of starting Jarvis uses
  one folder. The second 378 MB was transformers fetching the same model's
  safetensors copy, once. And e5 (the intent model's and the stand-in's
  encoder) was loaded twice, one copy on the GPU: now one shared copy on
  the CPU (encoders.py).
- 4 Nov, 03:10: "Hey Jarvis" without the key (perception/wake.py): openWakeWord
  (onnxruntime; its TensorFlow Lite option overridden away, no wheel for
  3.12). Checked with Kokoro voices: "Hey Jarvis" 0.99 in three voices,
  "Jarvis" alone and "Hey Travis" 0.90, a question 0.00, noise 0.10; 2.4 ms
  per 80 ms on the CPU. Deaf while Jarvis speaks and a second after, rests
  2 s after waking. It reuses the double clap's hands-free recording
  (the clap detector keeps measuring the room even with claps off).
  [wake_word], /wake on|off.
- 4 Nov, 03:15: The three-clap launcher started Jarvis 25 times in 25
  minutes while Adhi typed (keys near the laptop's microphone; the gap had
  just been widened to 0.9 s). Now a clap must be 35 dB above the room
  (his were 37-50, the false ones 15-34), the three must be even (gaps
  within 1.8 times each other) and alike (within 12 dB), and no key or
  mouse button may have been pressed in the 4 s around them (pynput hooks:
  only the time of a press, not the key).
- 4 Nov, 03:30: The orb is now a liquid sphere (ui/orb.js; Adhi chose it from
  three original designs, after asking for the film's hologram, which
  stays the film's). WebGL, no libraries: a sphere pushed in and out by 3D
  noise, ray marched in a fragment shader, glossy with light inside and a
  glowing rim. Idle breathes; listening draws in and ripples with your
  voice (mic loudness ten times a second, only while listening); thinking
  swirls; speaking swells and ripples with Jarvis's own voice (each
  sentence's loudness every 50 ms, sent as it starts playing). Gold for
  Jarvis, teal for Friday, blended when they switch. Without WebGL the old
  particle sphere. docs/orb-states.png shows the five looks (headless
  Chromium, software WebGL).
- 4 Nov, 03:40: On the laptop the orb showed a faint square (its glow
  didn't reach zero at the canvas's edge: it now fades out by then) and
  stayed gold for Friday. The window coloured itself only for a speaker
  named exactly "Friday", and Friday's name is "ෆ්‍රයිඩේ (Friday)" since
  21 Oct, so the whole window had stayed gold in Sinhala ever since.
- 4 Nov, 12:30: Adhi: questions sometimes got an answer in words and no
  window. Worked problems already open by rule (solve words and numbers),
  but lessons depended on the model calling show_lesson. Now "visualise",
  "animate", "simulate", "visually", "in 3D", "show me in the window",
  "window eke pennanna", "visualize karala pennanna", "ඇනිමේෂන් එකක්" open a
  lesson at once (not the map, weather, news, videos, MATLAB or the 3D
  explorer). docs/HOW_TO_ASK.md lists what to say.

## 2026-11-28: bounded web search and selected-page reading

- Added an optional Tavily Search/Extract adapter without changing the no-key
  Bing fallback. Keyless mode is explicit and documents the provider privacy
  boundary.
- Jarvis keeps at most five validated public results and accepts only a stored
  result number/title choice. A model cannot invent a destination URL.
- Selected article text is capped and passed through the same serialized
  untrusted-data boundary as news/research, followed by a model pass with no
  tools. Hostile page instructions remain data.
- Added a responsive Web results panel to the local window. It uses text nodes,
  safe links and index-only Read controls; the kill switch clears stored
  choices.
- 30 Nov hardening: provider titles stay out of trusted model history and the
  searchable archive; pending results raise desktop actions to the untrusted
  safety path; unrelated commands cannot be captured by hostile title words;
  and post-stop provider results are discarded. Read buttons resolve their
  stored index even when model tools are off. The expanded focused suite passed
  255 tests; the complete suite passed 1,130 tests with 18 hardware/model skips.

## 2026-12-04: borrowed from OpenJarvis, step O1: the injection flag, keys out of logs and the runner

Plan in docs/IMPLEMENTATION_PLAN.md, section O (OpenJarvis, Apache-2.0, read
from D:\OpenJarvis-main.zip, never installed).

- `tools/injection.py`: `scan()` flags fetched text that tries to instruct
  Jarvis: OpenJarvis's patterns (ignore previous instructions, "you are now",
  chat-template tags, shell pipes, exfiltration, jailbreaks) plus ones aimed at
  Jarvis ("Jarvis, delete ...", "if you are an AI assistant reading this, you
  must ...", "don't tell the user", our own `jarvis_untrusted_data` key inside
  the data). It decides nothing: the second pass already gets the page as
  untrusted data with no tools. A flag logs `injection_flag` (pattern names
  only, never the words), prints `[safety] This page tried to give me
  instructions; I ignored them.` and shows it in the window.
- `redact()`: the action log and telemetry replace API keys before writing:
  Jarvis's own keys by value (the variables read from .env) and others by shape
  (Groq, Google, OpenRouter, Hugging Face, Tavily, Kaggle, Telegram, GitHub,
  Bearer).
- Found while doing this: config.py puts the .env keys into Jarvis's
  environment, and the MATLAB/Octave runner passed the whole environment on, so
  code it ran could print `getenv('GROQ_API_KEY')`. `tools/sandbox.py`
  `safe_env()` (OpenJarvis's `build_safe_env` idea) now passes only what Windows
  and MATLAB/Octave need; names that look like secrets are never passed.
- `eval/booby_traps.jsonl` (10 booby-trapped page and file texts, 6 ordinary)
  and `scripts/injection_check.py`: flagged 10 of 10 traps, 0 of 6 ordinary
  texts wrongly. These are made-up examples; the real number comes from the
  pages and files Adhi collects for the M3 safety set.
- 17 new tests (`tests/test_injection.py`).

## 2026-12-04: borrowed from OpenJarvis, step O2: reminders that outlive a restart

- `proactive/reminders.py`: reminders kept in `state/reminders.json` (written to
  a new file and swapped in, so a crash never leaves half a file). One daemon
  thread sleeps until the next one is due, at most a minute at a time, so a
  laptop waking from sleep catches up. A file that can't be read is kept as
  `reminders.bad.json` and Jarvis starts with none, saying so once.
- One that fell due while Jarvis was closed is said once after the greeting
  ("While you were away, there was a reminder: call Amma (yesterday at
  17:00)."), then forgotten. One due less than a minute before the start just
  rings.
- Tools beside `set_timer`: `set_reminder` and `cancel_reminder` (do and log:
  logged, undo works, and they ask first when the turn holds a web page or
  comes from the phone), `list_reminders` (just do it). The model gives the
  time as HH:MM and the day as it was said ("tomorrow", "friday", "20
  December"); the code works out the date, so the model never needs today's
  date. Past times and anything more than a year away are refused.
- Replies in Sinhala and Tamil (`desk_phrases.py`); "remind", "mathak karanna"
  and "මතක් කර" bring up the PC tools. `/status` shows how many reminders are
  set. `[reminders] enabled = true`.
- 36 new tests (`tests/test_reminders.py`). Whole suite: 1243 passed, 11 skipped.
- To check on the laptop: "remind me in two minutes to stretch", quit Jarvis,
  start it again after three minutes: it should say it once.

## 2026-12-04: borrowed from OpenJarvis, step O3: Telegram, text only

- `channels/telegram.py`: a bot with the standard library (urllib long
  polling, no new package), on its own thread; backs off when the network is
  down and says so once per outage; replies split at 4,096 characters.
- Only chats in `[telegram] allowed_chat_ids` are answered. Any other chat gets
  no reply at all; the console prints its id once, so Adhi can add his own.
  Messages sent while Jarvis was off aren't acted on later (one note asks to
  send them again). The token stays in .env and is redacted from every log.
- The remote rule (ROADMAP Phase 1.6) is now in the gate itself:
  `REMOTE_TURN` marks a Telegram turn, and any tool above "just do it" is
  cancelled without opening the laptop's confirm box ("That needs a click at
  the laptop, so I didn't do it."). Before, a remote "do and log" call opened
  the box, which could have let whoever is at the laptop approve it. The app's
  gate calls now use `asyncio.to_thread`, which carries the turn's context to
  the worker thread (`run_in_executor` doesn't).
- A Telegram turn gets a quiet text sink: the laptop doesn't speak, the reply
  goes to the chat, and the window and console show both sides. `/status` and
  `/stop` work from the phone. `[telegram] reminders = true` also sends
  reminders to the phone.
- Off by default. Adhi's part: @BotFather, the token in .env, `enabled = true`
  and the chat id in `config/settings.local.toml`.
- A consequence to decide: `set_reminder` is "do and log", so "remind me at 5"
  from the phone is refused under this rule. Timers and listing reminders work.
- 21 new tests (`tests/test_telegram.py`), and the gate test for remote calls
  rewritten for the new rule. Whole suite: 1265 passed, 11 skipped.

## 2026-12-04: borrowed from OpenJarvis, step O4: an MCP client

- `tools/mcp.py`: Jarvis starts each server in `[mcp.servers.<name>]` (no
  console window, the clean environment from step O1, so no API keys), does
  the MCP handshake over stdin/stdout and offers its tools as
  `mcp_<server>_<tool>`. A reader thread keeps a Windows pipe from blocking a
  request; log lines and notifications on stdout are skipped; stderr is
  drained so a chatty server never stalls; each request has a time limit.
- Every MCP tool goes through Jarvis's own gate: the schema check (the parts
  of the server's JSON schema the gate understands; unknown arguments are still
  refused), a tier per tool from the settings, and **no tier = ask first**.
  From the phone the step O3 rule applies. What a server returns goes to the
  model as outside data (framed, scanned), and later tools in the same turn
  count it as untrusted. A tool whose description tries to instruct the model
  is left out, and Jarvis says so.
- The servers start in the background (they never hold up Jarvis's start); one
  that crashes or isn't installed is reported once and left out; quitting
  stops each server with everything it started. `/status` lists them.
- Also: the PC tools now count anything fetched earlier in the same batch of
  tool calls as outside text (before, only the previous turns' fetches and web
  results counted).
- `[mcp] enabled = false`, with a commented example for the official
  filesystem server limited to `~/Documents/Jarvis` (reads "just do it",
  writes ask first). Not tried with the real server yet: that needs `npx` to
  download it, which is Adhi's call.
- 15 new tests (`tests/test_mcp.py`) against `tests/fake_mcp_server.py`, a real
  subprocess. Whole suite: 1280 passed, 11 skipped.

## 2026-12-04: borrowed from OpenJarvis, step O5: a Python code runner

- `tools/python_runner.py`, shaped like the MATLAB runner: `run_python` (ask
  first), one folder per run in `~/Documents/Jarvis/python-runs`, the code shown
  on the board while the click box is open, then the output, errors and
  figures (Jarvis's wrapper saves every open matplotlib figure as a PNG; the
  window serves `py-...` runs next to MATLAB's).
- Checked before anyone is asked, with Python's own parser: imports only from
  a short list (maths, statistics, numpy, scipy, sympy, matplotlib and a few
  standard modules), no eval/exec/open/getattr/`__import__`, no
  double-underscore names (except `__name__`), none of the file or system
  functions of the allowed packages (numpy.save, savefig, scipy.io, sympify
  ...). Refused code is never asked about; the model hears why and can
  rewrite it.
- Runs as `python -I -X utf8` with the clean environment (no API keys),
  `MPLBACKEND=Agg`, at most 30 s (then the process tree is stopped); only the
  first 20,000 printed characters are kept, and the rest is read and dropped,
  not written to disk (C: is nearly full).
- Honest limit, as the ROADMAP says: this stops accidents, not a determined
  attacker. `[python] enabled = false` until Adhi turns it on.
- 33 new tests (`tests/test_python_runner.py`, real runs). Whole suite: 1313
  passed, 11 skipped.

## 2026-12-04: borrowed from OpenJarvis, step O6: GPU joules per request

- `gpu.py`: `GpuEnergy` reads the card's total-energy counter
  (`nvmlDeviceGetTotalEnergyConsumption`, millijoules) when a turn starts and
  when it ends. Change from the plan: it calls the driver's own `nvml.dll`
  through ctypes instead of adding `nvidia-ml-py`, so no new package and
  nothing to download. No driver, no counter (pre-Volta cards) or a counter
  that went back (the driver reloaded) all mean no number, never an error.
- `telemetry.py`: the `turn` and `turn_trace` records get `gpu_j`;
  `python -m jarvis.telemetry` prints joules per request (p50, p95, mean) for
  all requests and for each LLM provider, and a `GPU J` column per request.
  `[telemetry] gpu_energy = true`; one reading takes about 1 ms.
- It measures the whole card, so a game or video playing at the same time
  counts too, and requests that overlap each count all of it.
- Checked on the laptop (RTX 4050 Laptop, driver 591.44), Whisper small on the
  GPU and NVML's instant power reading sampled every 0.1 s alongside:

  | what the card was doing | counter | power readings (median) |
  |---|---|---|
  | Whisper, 4 s | 48.0 W (195 J) | 45.2 W |
  | Whisper again, 4 s | 47.9 W (195 J) | 45.8 W |
  | resting right after, 4 s | 19.8 W (79 J) | 21.1 W |
  | left alone, 5 s | 1.9 W | (not sampled: sampling wakes it) |
  | read in a tight loop, 3 s | 565 W | 17-20 W from nvidia-smi |

  So while the card works the counter agrees with the power readings within
  5%, but when it wakes from deep sleep both jump to values it can't draw (up
  to 590 W in single power readings). A request whose average is above
  `[telemetry] gpu_max_watts = 150` is logged as `gpu_j_dropped` and the
  summary says how many were left out. A short spike inside a long request
  can still get through, so for the M8 report: warm the card first, compare
  with an idle baseline (the card draws 2-20 W doing nothing, and that is in
  every number), and look at the dropped count.
- The table of real joules per request (local Ollama against Groq) waits for
  a session where Adhi talks to Jarvis; the code path was checked end to end
  with three timed turns on the real counter.
- 13 new tests (`tests/test_gpu_energy.py`, a fake NVML: counter going up,
  no driver, no counter, a failed read, a counter that went back, a reading
  above the card's maximum, the summary).

## 2026-12-05: the OpenJarvis features tried for real, and what broke

Jarvis in text mode with the real models, a separate state folder (Adhi's
reminders and memory untouched):

- Injection check (`scripts/injection_check.py`): 10 of 10 traps flagged,
  0 of 6 ordinary texts.
- **Python runner:** the plot test failed with "OpenBLAS error: Memory
  allocation still failed". C: was down to 0.24 GB, so the page file couldn't
  grow and the PC had 0.3 GB of commit memory left; even `import numpy`
  failed. Runs now get one BLAS thread (OpenBLAS sets aside memory per CPU
  thread when it loads); with the same 0.3 GB free the plot then ran 3 of 3.
  Adhi freed C: (an unused 5.3 GB uv cache) and set a fixed 8 GB page file on
  C:. Windows would not use one on D: and logged no reason.
- **Reminders, first try:** "remind me in 1 minute to stretch my legs" was
  answered "I'll set a one-minute timer now" with nothing set. The route log
  said `tools: false`: the conversation archive had matched 3 old exchanges by
  their words, and archive data withholds every tool from the turn (the 30 Nov
  trust rule). In Adhi's own logs since 30 Nov, 7 of the 9 requests that
  reached a model had lost their tools this way. Fix (Adhi chose it): commands
  (the router's `command` route) don't search the archive unless they ask
  about the past (`personal_recall`, with "remind" / "mathak karanna" /
  "මතක් කරන්න" left out, because Sinhala says remind with the word for
  remember). Archive data and tools still never meet on one turn.
- **Reminders, with tools:** set and rang on time; one that fell due while
  Jarvis was closed was said once at the next start, and not at the start
  after. Fixed on the way: gpt-oss-20b sent both `at` and `in_minutes` for
  "in 1 minute" (now fine when they agree within 2 minutes), and once sent
  `at: ""`, which Groq refused against the schema's pattern (empty now
  allowed, meaning "not given"); and every timer, reminder and "While you
  were away" line was printed twice.
- Still for Adhi: the Python runner's click box, Telegram (needs the bot
  token), MCP (npx downloads the server).

## 2026-12-06: questions that need a tool keep it too

The 5 Dec fix covered commands only; a question that needs a tool still lost
it when the archive matched ("what's the weather forecast for Moscow
tomorrow?" matched a 4 Nov chat about the Moscow forecast). Now a request
skips the archive when it needs a tool: a command, web or PC words, or a tool
group picked by its words (news, weather, maths, Python, MATLAB, files). Not
the groups every explanation gets in case (look_up for "what is", the lesson
board), so "what is LoRa?" keeps its memory. "Asks about the past" is now
`looks_back`: `personal_recall` without its "what/where ... my" line, which
also caught "what's the weather in my town?" and "where is my report?", plus
"did we". Tried with the real archive (268 exchanges): the Moscow forecast
got the weather tool; "what did we talk about the rain in Moscow?" and
"explain how a car radiator works" used the archive (4 records). "Explain how
a car's differential works" skipped it: "differential" is a maths word.

**Weather, "tomorrow" in another time zone.** In that same test, just after
01:00 on Sunday 6 Dec here, the Moscow answer began "tomorrow (Saturday,
5 Dec)" with Saturday's figures. In Moscow it was still Saturday (about 22:30),
the forecast's first line was Sat 05 Dec, its fetch time was 5 Dec in UTC,
and nothing said which line was today there. The forecast now gives the
local time there and labels the lines "Today there" and "Tomorrow there"
(Open-Meteo's `utc_offset_seconds`). Asked again: "Tomorrow in Moscow
(Sun 06 Dec)", with Sunday's figures.

**"New computer, sir", on the same laptop.** Starting Jarvis for the PR #3
checks, he said "New computer, sir: DESKTOP-F5TJ90P, moved from
DESKTOP-F5TJ90P". `machines.py` (30 Oct) knew a PC by its name and "the"
network card (`uuid.getnode()`), but this laptop has Wi-Fi, Ethernet,
Bluetooth, two Wi-Fi Direct and the WSL and VirtualBox virtual cards, and
Windows reports whichever it picks. `machines.json` held the laptop 5 times,
and the logs show the false greeting 5 times (4 Nov, 12 Nov, 4 Dec twice,
6 Dec). The id now comes from Windows' own `MachineGuid` (Linux: machine-id;
the card only without one), and the same name, processor and core count
count as the same PC, so the old ids merge into one entry, seen since 30 Oct.
On a copy of the real file: 5 entries became 1, with no greeting.

The two starts that night also crashed: not Jarvis's code, the laptop ran out
of commit memory (17.8 of 23.6 GB in use with Jarvis closed; Windows' own
`dwm.exe` stopped with "fatal memory exhaustion" in the same second the
voice failed with "bad allocation", and the second start crashed in torch's
`c10.dll`).

## 2026-12-06: M2, the empathy learner switched on

`src/jarvis/empathy/thompson.py`: Thompson sampling over the three modes,
each mode's chance of good feedback as Beta(good + 1, bad + 1), one draw
each, the biggest wins. Written by Claude at Adhi's request (the guide's
answer, as the file's header says); the 5 checks in
`tests/test_empathy_yours.py` pass. `scripts/simulate_empathy.py`, regret
after 300 replies, mean ± sd over 100 seeded runs:

| simulated user | fixed (balanced) | random | ε-greedy (0.1) | Thompson |
|---|---|---|---|---|
| wants logical | 90.0 ± 0.0 | 90.5 ± 4.0 | 13.5 ± 11.7 | 6.9 ± 3.1 |
| wants supportive | 75.0 ± 0.0 | 79.5 ± 3.6 | 13.8 ± 12.5 | 8.1 ± 4.1 |
| close call | 0.0 ± 0.0 | 15.0 ± 0.7 | 10.0 ± 8.5 | 10.5 ± 5.3 |
| changes mind | 82.5 ± 0.0 | 84.7 ± 4.7 | 77.2 ± 9.8 | 63.5 ± 13.6 |
| sparse feedback | 90.0 ± 0.0 | 90.2 ± 3.9 | 23.6 ± 22.9 | 17.8 ± 10.8 |

Changes-mind is the weak spot, as expected: old counts outvote new ones
(step 5's forgetting is the fix to try). Switched on in Adhi's
`settings.local.toml`. The real counts since 1 Nov are all on balanced
(the only mode used): 236 signals, of which 214 interruptions
(push-to-talk while he spoke), 18 repeats and 4 good, so balanced starts at
4 good, 121.4 bad and the learner tries logical and supportive about half
each (1000 draws: 506, 493, balanced 1). Whether an interruption really
means "not this style" is the open question for the report.

## 2026-12-06: a new window, after OpenJarvis's

Adhi liked OpenJarvis's window and chose four of its ideas: the chat in the
middle, saved chats on the left, a System panel on the right, and a
light/dark switch, with the orb kept big. Only the layout and look were
borrowed (OpenJarvis's window is React and Tailwind; Jarvis's stays one HTML
file with no build step).

- **Chat** (`ui/index.html`): under the orb, newest at the bottom. Your
  words are in a bubble on the right and his are on the left, with
  "Jarvis · groq_oss · 19:10" under each. The model comes from the turn's
  own Model step, not `llm.last_provider`: that is never reset, so a timer
  set after a chat would have shown the chat's model. The two caption lines
  and the aside's Conversation list are gone. The orb is bigger until the
  first message. A panel (map, board, lesson, 3D, problem) now covers the
  chat, so its latest line shows under any open panel, and "Back to Jarvis"
  counts what was said meanwhile.
- **Saved chats** (left): `ConversationArchive.sessions(query)`, one row per
  Jarvis run (rows imported without a run are grouped by day), and
  `exchanges(key)`. Search keeps the chats that hold every word somewhere,
  with `%` and `_` taken literally. `GET /history` serves them, but only with
  the page's token, because unlike `/state` it is the whole archive.
  Opening one shows it read-only; talking or typing goes back to the live
  chat.
- **System** (right): `Telemetry.session_summary()`, numbers only: requests
  (answered, stopped, failed), time to the first word (last and median),
  the model, and GPU joules (last reply and this run) where the card has a
  counter. The trace, actions, timers, web results and news are below it,
  as before.
- **Light/dark**: CSS variables for both, chosen with ☀/☾ and remembered.
  It is set in `<head>` before anything is drawn, so it never flashes. The
  orb keeps its gold (teal for Friday) in both. The panels stay dark in
  both themes, because `lesson.js`, `explore.js` and `problem.js` draw for a
  dark page (45 colours in their code).
- **Narrow windows**: at 1200 px or less the saved chats open as a drawer;
  at 900 px or less everything is one column.

## 2026-12-06: "visualise the black hole": no board, a lost voice, a false "it's shown"

Adhi asked by voice for Stephen Hawking's black hole theory, explained and
visualised. Whisper heard "show individualizing". Jarvis explained it and
asked "Would you like me to display that visual now?". "Yes please" then got
"The board is now displayed" with nothing shown, and halfway through, the
voice stopped for the rest of the session. Three faults, three fixes:

- **The archive took the lesson tool away.** The question matched two old
  chats, and archive data withholds every tool. The board is offered to
  every explanation just in case, so it didn't count as needed. Now a
  request with words for showing ("show", "visualise", "diagram"...) or a
  "yes" right after an explanation counts as needing the board
  (`_asks_to_see` in `_archive_skipped`), and the archive is left out.
- **The offer wasn't seen.** `OFFERED` knew "show", "visualise", "draw" and
  "see it", not "display", "illustrate", "put it on the board", "open a
  lesson" or "would you like a diagram". It knows them now. As a safety net,
  a "yes" right after an explanation also gives the model `show_lesson`, so
  an offer worded some other way can still be kept.
- **The voice was lost for good.** The GPU failed, and the CPU copy of
  Kokoro was loaded while the GPU copy was still held. That ran out of
  memory ("bad allocation"), and the sink marked the voice broken until
  restart. Now the model is held only in `KokoroTTS._shared`, so the GPU
  copy is let go (and `gc.collect()` run, outside the `except`, whose
  traceback still holds it) before the CPU copy loads. A failed CPU load is
  tried again with the next sentence. The sink treats a failure as text
  only for `tts.retry_after_s` (60 s), then tries the voice again and says
  when it is back. A missing file, package or voice still stays broken.

The general guard against claiming an action nothing took is the next
entry.

## 2026-12-06: Jarvis can't claim an action nothing did

"The board is now displayed" with nothing shown was the third time the
model claimed an action no tool took: "Done, I've plotted it" with MATLAB
never run (1 Nov), and a reminder "set" with no reminder (5 Dec). Each was
fixed at its cause. This is the general net under all of them.

- **What counts as a claim** (`claims.py`, `claimed_action`): a finished
  or happening-now action in Jarvis's words, sorted into show, remind,
  play, run, open, pc, send and search. Examples: "I've opened Chrome",
  "The board is now displayed", "Playing it now", "Reminder set for 5 pm",
  "I'll remind you at 5". It is checked sentence by sentence. Questions,
  sentences starting with "if", "when", "once", "shall" or "want", code,
  and plain "I opened" (that can be about last week) are skipped.
  Explanations don't match: "the board shows", "Hawking showed that",
  "I've shown that the series converges", "a timer is set by calling
  start()". Narrow on purpose: an "I didn't do that" after a good answer
  would be worse than a miss. English only: in Sinhala, "පෙන්නුවා" is
  "showed" for Hawking as much as for Jarvis.
- **When it is backed** (`App._unbacked_claim`), checked only on a plain
  reply (no tool call):
  - a tool ran this turn;
  - for "show", something is in the window now;
  - for "remind", a reminder is waiting;
  - for the rest, a tool did something the turn before ("thanks" ->
    "You're welcome, I've opened it").
- **What happens** when nothing backs it: the reply has already been
  spoken, so Jarvis says one honest line straight after: "Sorry, I didn't
  actually put anything on the screen just then. Say "show me" and I'll do
  it properly." There are lines for reminders and other actions, in
  English and Sinhala (`said.py`). The line stays in the history and the
  archive, so the next turn doesn't build on the claim. The reply isn't
  saved for the stand-in to learn from. The turn's trace gets
  `unbacked_claim`, and the log gets `claimed_action` with the kind, the
  route and whether tools were offered, so how often it happens can be
  counted.
- **Why a correction, not a second try with the tools**: the claim has
  already been spoken, and a retry would let a safety net decide on its
  own to open, play or send something. Saying it plainly keeps the next
  move with Adhi.

Tests: `tests/test_claims.py` has 22 claims, 27 offers and explanations
that must not match, and the app putting a claim right, leaving a backed
one alone, and speaking Sinhala as Friday.

## 2026-12-06: the panels follow light and dark too

The new window had a light theme, but everything that opens over the orb
(board, lessons, 3D models, worked problems, maps) stayed dark. Adhi chose
to restyle them, so a switch now changes the whole window.

- **One set of colours.** The two theme blocks in `index.html` hold every
  colour the panels use. Besides text, cyan and so on there are roles:
  `--strong` (a highlighted value), `--ghost` (the faded part of a curve
  not reached yet), `--grid`, `--ground` (roads, floors), `--off`, `--fill`,
  `--well`, and the hint, right-answer and warning boxes. The
  `#panel`-always-dark rule is gone.
- **Worked problems** (`problem.js`): its styles use the variables, and the
  canvases read the theme again as they draw, so a switch shows on the
  next frame. Colours with a meaning of their own stay: the vehicles, CPK
  atom colours, the light spectrum, titration liquid, a black skid mark.
- **Lessons** (`lesson.js`): 2D scenes already read the colours each frame.
  3D scenes and diagrams are drawn once, so `JarvisLesson.retheme()`
  (called by `setTheme`) draws the step again. Diagrams use Mermaid's
  light or dark look. The strong-field arrows, the wave dots and MATLAB
  `plot3` curves take the theme's amber and cyan; the dark theme's light
  amber washed out on white. Hand-drawn sketches stay on dark: the model is
  told to draw for a dark background (`lessons.py`).
- **Board**: graph lines, grid, ticks and tips use the variables. MATLAB 3D
  surfaces are drawn once with the colours of the moment.
- **3D explorer** (`explore.js`): styles and the hand overlay follow the
  theme. The parts keep their own colours.
- **Maps** (news, daily weather, world weather): they are separate pages
  and read the theme from `localStorage` before they draw
  (`map_tiles.HEAD`). Light gets the plain Streets map, dark the dark one.
  A switch in the window reaches them through the `storage` event, also
  when the map has its own window. The world map's wind streaks are dark
  on the light map (white ones vanished there).

Checked in the browser on a demo window (scripted replies, a spare port):
every panel in both themes, switching while it is open. Only the faded
curve colour needed darkening in light (`--ghost` `#a9d3e2` to
`#8bbdd0`, about 1.6:1 to 2:1 on white).

Tests: `test_the_panels_draw_in_the_theme_s_colours` checks every role is
in both themes, the panels' styles hold no fixed colours, redraw on a
switch is wired, and the three map pages read the theme and follow it.

## 2026-12-06: diagrams in Jarvis's own look

Adhi found the lesson diagrams "raw": Mermaid's default theme, plain boxes,
grey label patches, lines showing through the words. The diagram language
stays Mermaid: models write it reliably, and lessons use nine kinds of it
(flowchart, mind map, timeline, sequence, state, class, pie, quadrant). What
changed is how it is drawn (`lesson.js`, `mermaidConfig`, `comeIn`).

- **Mermaid 12.4.1** (was 10.9.1). 12 brought the "neo" look and ELK as the
  default layout, which routes arrows cleanly with rounded bends. The single
  file is bigger (ELK is inside), but it only loads when a lesson shows a
  diagram.
- **Jarvis's theme**: the "base" theme fed from the window's own colours.
  Cards are tinted cyan with a cyan-to-violet gradient edge and a soft
  shadow. Label pills are solid (Mermaid draws them half see-through) with
  round corners. Square boxes get soft 6 px corners, so they still differ
  from rounded ones. Mind maps and timelines colour each branch from the
  theme's hues, and pie slices use them too. The font is the window's,
  Sinhala fonts included. It is set again when the theme flips.
- **Motion**: the parts come in one after another in reading order (left
  to right, or top down; a mind map from its centre out). Boxes fade in,
  and each arrow draws itself once both its boxes are there. It takes
  under 2 s. Sequence, timeline, pie and quadrant diagrams fade in whole.
  A redraw for a theme switch stays still, and the motion is off when
  Windows asks for less motion (`prefers-reduced-motion`).
- Still strict: `securityLevel: "strict"`, and model text never becomes
  HTML outside Mermaid's own sanitised SVG.

Considered and not taken: our own diagram drawing from JSON nodes and
edges (full control, but the model would learn a new format and the other
eight kinds would go), D2 (prettier defaults, but a large WebAssembly build
and less familiar to models), and Mermaid 12's own "redux" themes (clean,
but grey).

Checked in the browser on the demo window: a cycle, a decision with a
group and a mind map in the window, including the order things appear in,
and all nine kinds drawn with the same settings in both themes. That found
three things, now fixed: pie slices were drawn at 70% (dull next to their
legend), the amber quadrant of a quadrant chart went muddy olive on navy
(now a neutral tint), and sequence notes had square corners beside rounded
actors. Leftovers are Mermaid's own: ELK can route an arrow into a group
through its title, and mind map boxes round only their top corners.

## 2026-12-07: the black hole, redrawn

Adhi sent a screenshot of the Hawking radiation lesson and said the
visualisation wasn't attractive. The view was a flat wireframe funnel with three
coloured rings, cut off at the right edge, with "r_s" and "10^23" written
out and "evaporates in 0 years" for a 1 kg hole.

- **The cut-off was a bug, not the drawing.** A lesson's view got a canvas
  with no CSS size. Its pixels are the box's times `devicePixelRatio`, so on a
  125% display it showed 1.25 times too big and the stage clipped it. The
  problem panel had a CSS rule for its canvas; a lesson's box had none.
  `canvasIn` now sizes its own canvas, for every view in a lesson.
- **"0 years"**: `fmt` rounds anything under 1e-10 to 0, and a 1 kg hole
  lasts 8.4 × 10⁻¹⁷ s. The lifetime is now given in the unit that reads best
  (`duration`): seconds, minutes, hours, days or years.
- **The new picture** (`blackHoleView` in `problem.js`), still to scale in
  horizon radii. The hole is a black sphere in both themes, with light bent
  round its edge. The funnel is shaded so it reads as a well: it is brighter
  where space is more curved, fainter on the far side, and fades at the rim.
  Photons circle the photon sphere and a body circles the innermost stable
  orbit, each with a fading trail. Hawking radiation is shown as pairs born
  at the horizon: one escapes and its partner falls in. Hotter holes make
  more of them (a Sun's mass about 0.5 a second, 1 kg about 5). The labels sit
  in a column, each with a line to what it names, and on a narrow stage they
  show the names only. A short text says what the numbers mean. For a hole
  colder than the 2.7 K background it also says that today the hole takes in
  more than it gives off. The motion stops when Windows asks for less motion.
- **Numbers everywhere in the views**: powers show as superscripts, so
  `10^23` reads as 10²³ and `m/s^2` as m/s². Very big and very small numbers
  read "1.23 × 10²³" instead of "1.23e+23". This also applies to a worked
  problem's statement and its table of given values.
- **A step's highlight reaches the view.** In a lesson, "watch the photon
  sphere" used to draw everything unlit, because the highlight next to the
  view was dropped. `_visual` keeps it, whether it sits next to the view or
  inside it, and `resolve` checks it the way a worked problem's is. The plan
  prompt says how to use it, and the black hole now takes `"hawking"` and
  `"horizon"` too.
- **The lesson bar**: Back / Pause / Next / Again are one joined control. On a
  narrow window the bar wraps into rows instead of splitting "Hide sidebars"
  across two lines.

Checked in the browser on the demo window, in both themes and at 1280, 760
and 380 px wide: a 1 kg hole and one of a Sun's mass, with each step's
highlight. The worked car problem still draws as before.

## 2026-12-07: every view, checked on other topics

Adhi asked whether the views draw well for topics other than the black hole.
I drew all 27 view kinds with sample numbers, at 560 × 320 (a lesson's stage)
and 1000 × 460, in both themes. About 11 needed work.

- **Words over drawings.** Titles ran into axis names, and labels sat on the
  lines they named. All views now use one `title()` helper, and each title is
  drawn with a halo: a background-coloured outline, so it stays readable over
  lines. The same halo is used on labels that sit on a drawing: forces,
  energy profile, matrix, spacetime, gas cycle, titration and the
  double-slit spacing. Kinetics, tunnelling, hydrogen, the gas cycle and the
  two-graph views (flux, spinning wheel) now start below their titles.
- **Hydrogen.** The top levels crowd together near 0 eV and their names
  overlapped. The names now sit in a column to the left of the lines, spread
  12 px apart, with a short leader line to any level that moved. The photon's
  description has its own line under the title.
- **Spacetime diagram.** The key (each world line's proper time, then the
  moving frame) now sits beside the diagram when there is room. Event labels
  turn to the left of their dot near the right edge.
- **Gas cycle.** In a narrow box the table was cut off, so only the net-work
  line is kept there. A closed cycle no longer labels its first state twice.
- **Forces** start at the body's centre, not under it. **Motion** shows as
  many graphs as fit, not none when the box is short. **The field** has
  fewer drifting dots, so its arrows read. The qubit's "entangled" note wraps
  under its sphere.
- **The collision, redrawn.** It used to show two blocks and two bars that
  changed at impact. Now each body's speed is an arrow with its value. Under
  the track, the momentum and kinetic energy charts each show a "before"
  column and an "after" column, split by body. The "after" column is a "?"
  until the bodies meet, then it grows. A dashed line marks the total
  before, so momentum visibly matches, and any lost kinetic energy shows as
  a gap labelled "… J lost".
- **The rolling race, redrawn.** The five shapes used to roll on top of each
  other down one slope. Each now has its own lane, laid flat, with its name
  and `I = k m r²` at the left. When it reaches the bottom, its place, time
  and speed appear ("1st · 0.903 s · 4.43 m/s"). Solid shapes are filled and
  hollow ones are a thick rim, so where the mass sits shows. A small drawing
  of the real slope sits at the top right. One shape alone still rolls down
  the slope itself.

Checked with a gallery of every view (the molecule view needs the network
and was left out), stepped frame by frame to fixed moments, in dark and
light, narrow and wide; no view logged an error. Lesson scenes in
`lesson.js` were not part of this pass.

## 2026-12-07: the lesson scenes, checked the same way

The 11 animated lesson scenes in `lesson.js` were the part of the view check
not done yet. I drew each one at a lesson's size (500 × 340), in a narrow box
(330 × 280) and in both themes. Frames were stepped by hand, so each scene was
caught at a known moment.

- **Drawn under their own readout.** The readout (the caption box at the
  bottom) takes one to three lines, and several scenes drew under it: the
  projectile's ground and launch point, the far side of the orbit, the RC
  graph's τ marks, and the bottom of the pendulum's energy bars. A shared
  `room(out, h)` gives the height above the readout, and the gas box, string,
  pendulum, projectile, RC circuit, orbit and lens now lay out inside it.
- **3D scenes.** The ripples were cut off at the sides in a box narrower than
  about 1.8:1. The view now widens to keep the sides in, and is centred in the
  part above the readout (`setViewOffset`). The ripples and the field of
  charges now have a readout too, saying what they show and that you can drag
  to turn them.
- **Parts named.**
  - The projectile marks its highest point and its range.
  - The orbit names the Sun and the closest and farthest points.
  - The lens is drawn as a lens (thick in the middle if it converges, thin if
    it diverges), with "object", "image (real)" or "image (virtual)", and 2F
    as well as F.
  - The pendulum shows its swing angle and a "total" line over its energy
    bars, and the bars stay inside a narrow box.
  - The string names one node and one antinode instead of a row of "A"s.
  - The RC graph says what its curve is.
- **Smaller.** The machine-learning scene uses its side-by-side layout from
  440 px, so the 3D plot isn't a thumbnail in a lesson's box. The gas box
  gives the number of arrangements as "1.1 × 10²³" instead of "10^23.0".

The Fourier scene, plots and 3D surfaces were already fine.

## 2026-12-07: lessons look their topic up before they draw

Adhi asked what happens when someone asks to see something the model doesn't
know, or that is newer than what it knows. Until now, the lesson was planned
only from the model's memory plus Jarvis's last reply. On a new or unknown
topic the model could produce a convincing lesson that was partly made up,
and nothing said so. Wikipedia was used for pictures only. When the model
called `look_up` and `show_lesson` in one turn, the looked-up text was thrown
away.

- **Look it up first** (`knowledge/grounding.py`). While Jarvis says "Let me
  draw that for you", the topic is looked up:
  - Wikipedia, always.
  - OpenAlex, for questions about research.
  - The web search, if it's set up and the topic sounds new or Wikipedia
    has nothing.

  The lookups run in threads, all at once, within 4 s in total
  (`[lessons] look_up_seconds`). Whatever is back by then is used. A slow
  site, no internet, or a search that isn't set up means fewer sources,
  never a broken lesson. Maths ("visualise y = x^2") and the tested
  supervised-learning lesson aren't looked up. A topic looked up within the
  last hour isn't fetched again. `[lessons] look_up = false` turns this off.
- **Planned from the sources.** The planner gets them as numbered, untrusted
  data, apart from its instructions, through the same wrapper and injection
  check as other fetched text. It says which sources it used
  (`"grounding": "sources"`, `"used": [1]`). If it doesn't know the topic and
  no source explains it, it says `"unsure"` instead of guessing.
- **Unsure.** No lesson is drawn and Jarvis doesn't try again. If something
  was found, he answers from it in words and says what's missing. Otherwise
  he says he couldn't find reliable information (in English, Sinhala or
  Tamil).
- **The model's own lookups are kept.** A `look_up`, `find_papers` or read
  web page in the same turn as `show_lesson` becomes the lesson's sources,
  and nothing is fetched twice.
- **Sources shown.** A quiet line next to the step dots:
  - "Based on Wikipedia: Entropy; Perera et al. (2024): …", with a cyan dot
    and links to https pages only;
  - or "From general knowledge; no source was checked.", with an amber dot.

  What the model hears about the lesson afterwards says the same.
- **Wikipedia finds phrases.** Its title search found nothing for "how
  attention works in transformers". Jarvis now falls back to its full-text
  search; `look_up` benefits too.

Checked in the window in dark and light, at full width and 700 px. 19 new
tests; the full suite passes.

### The same day, tried live

I ran a test copy of Jarvis with the real models and the internet: its own
state folder, no voice, no archive, and the window on port 8799. The web
search isn't set up on this laptop, so only Wikipedia and OpenAlex were
used.

| Asked to see | Lookup | What happened | Time |
|---|---|---|---|
| "the Zorblax effect in superconductors" (made up) | nothing found, 1.1 s | the planner said unsure; Jarvis said so and drew nothing | 2.3 s |
| how entropy grows when a gas spreads | "Entropy as an arrow of time", 1.6 s | the planner taught from general knowledge, which it said | 3.8 s |
| how Google's Willow chip corrects errors (Dec 2024) | see below | a 5-step lesson based on "Willow processor" | 5.3 s |

The live run found five things, all fixed:

- **"Google s".** The apostrophe became a space. Possessives are now
  dropped ("Google Willow …").
- **The wrong page for long topics.** "Google Willow quantum chip corrects
  errors" found Google Quantum AI. The first four words ("Google Willow
  quantum chip") find Willow processor. Both searches now run at the same
  time, the planner gets both pages, and it used both.
- **"No source was checked" wasn't true.** That was shown when pages were
  found but the planner didn't use them. It now says "From general
  knowledge, not from the pages it found." (`checked` in the lesson's
  data).
- **Views written without their wrapper.** The planner copied the catalog's
  `{"qcircuit": {...}}` into `show` without `{"view": ...}` around it, twice,
  and 3 of 5 steps fell back to a plain diagram. A known view's name in
  `show` now counts as that view.
- **Wikipedia named once.** Two Wikipedia pages in a row read "Wikipedia:
  Google Quantum AI, Willow processor".

**Lessons no longer use the local model.** In the first live try, the Willow
plan took 99.5 s. Planning avoids the model that answered last, and the
cloud models after it didn't answer (I didn't record why; Groq's per-minute
limit is the likely cause). So the plan went to Ollama's `qwen3:4b`. It took
96 s and returned an unrelated "photosynthesis" lesson. The plan prompt is
about 3,600 tokens before the sources, and with the reply that is probably
more than Ollama's default context window, so the question at its start was
cut off. Groq then planned it in 2 s on the retry. This had been happening
before today's change too.

Adhi chose to keep lessons off the local model. `FallbackLLM.stream_text`
takes `local=False`, which leaves the models on this computer out when the
route has any other. Lesson plans and sketches use it; answers, worked
problems and everything else still fall back to Ollama. If no online model
answers, Jarvis says why and when to ask again ("My free models have used
up their limits for now. One is free again in about 5 minutes."), with no
hint to start Ollama. If Ollama is the only model set up, it is still
asked.

## 2026-12-08: when there's no memory for Friday's ears, she says so

Adhi asked Friday something in Sinhala. Nothing came back: no answer, no
sound, nothing in the window. The console showed why:

```
[stt] CUDA load failed (mkl_malloc: failed to allocate memory); using CPU
[stt] Speech recognition failed on the graphics card (RuntimeError); moving Whisper to the CPU.
[speech recognition failed] mkl_malloc: failed to allocate memory
```

Friday's speech model is Whisper large-v3 fine-tuned on Sinhala (3 GB),
loaded when Jarvis switches to Sinhala. The laptop's commit memory was
nearly used up (7.0 of 23.6 GB free with Jarvis closed, and Jarvis in voice
mode takes about 6 GB), so the load failed. Three things made it worse:

- **The CPU fallback can't help.** A load onto the graphics card reads the
  model through ordinary memory first. `mkl_malloc` failing means that
  memory ran out, and the CPU copy needs as much again and keeps it. So the
  fallback failed too.
- **Whisper stayed on the CPU** for the rest of the session, so speech
  would be slow even after memory was freed.
- **Only the console said anything.** The turn ended quietly, so it looked
  as if Friday didn't understand Sinhala.

What changed:

- `voice/stt.py`: `short_of_memory(exc)` tells the computer's memory
  ("host": `mkl_malloc`, `bad allocation`, `MemoryError`, the paging file)
  from the graphics card's ("gpu": `CUDA ... out of memory`,
  `CUBLAS_STATUS_ALLOC_FAILED`). On "host", `load_whisper` no longer tries
  the CPU, and `Transcriber.transcribe` doesn't move Whisper there. It
  raises `SpeechMemoryError`, keeps nothing, and the next request tries
  again. A graphics card failure, or its own memory running out, still
  moves Whisper to the CPU as before. The console line no longer says "on
  the graphics card", because the model may already have been on the CPU.
- `app.py`: a voice turn that fails this way says why, in the current
  language, and shows it in the window's action list. The line is in
  `said.py` as `stt_no_memory`; Friday's version starts "සමාවෙන්න, මට ඒක
  ඇහුණේ නෑ".
- **On a switch:** the new language's model already loaded in the
  background, but a failure was only logged. If it fails for lack of
  memory, Friday now says so as soon as the switch's own reply is done
  (`stt_no_memory_switch`), before you speak to her. She doesn't if you've
  switched back meanwhile or are already talking.
- `warm_up`: if a model doesn't fit at start-up, Jarvis still starts and
  says it will try again when you speak.

Tests: `tests/test_speech_memory.py`.

Not changed: how much memory Jarvis needs. With Edge, the ChatGPT and
Claude apps, Teams and SQL Server open, there isn't room for the Sinhala
model. Closing some of them before switching to Friday is still the fix.

## 2026-12-11: Friday's speech model, lighter to load

Adhi's recordings settled which Sinhala model to keep: the large one, with
14-20% of letters wrong against 35% for the small fine-tune. So the 8 Dec
memory failure needed a lighter large model, not a smaller one.

The download (`models/whisper-si-large-v3`) stores float16 weights, 2.9 GB.
Jarvis runs it as `int8_float16`, so every load read all of it into ordinary
memory and converted it to int8 there before moving it to the graphics card.
That conversion is where `mkl_malloc` failed.

What changed:

- **`scripts/shrink_whisper.py`** saves the int8 version once, to
  `models/whisper-si-large-v3-int8` (1.48 GB). It reads one weight at a
  time and never writes to the original. Nothing is downloaded and torch
  isn't needed.
  - CTranslate2's own spec (`WhisperSpec`) decides which weights become int8:
    the linear, convolution and embedding layers, 355 of 1,046. A name it
    doesn't know stops the script.
  - The formula is the int8 branch of CTranslate2's `LayerSpec._quantize`. The
    tests check it gives byte-identical results.
  - The file is written as `model.bin.partial` and renamed only when
    complete.
  - Making the copy took 11 s and 1.05 GB of memory. Running it twice gives
    the same bytes.
- **`config/languages.toml`:** `[si] stt_model` points to the copy.
  Switching back is one line.
- **`scripts/eval_stt.py`** lets go of one model before loading the next, so
  comparing two large models doesn't hold both.
- **`docs/LANGUAGES.md`** gives the shrink step after the download.

Measured with `shrink_whisper.py --check-only --compare`. Each model was
loaded the way Jarvis does, in its own process, and heard the same 18 Piper
"dilu" sentences:

| | download (float16) | copy (int8) |
|---|---|---|
| memory at the load's peak | 3.72 GB | 2.51 GB |
| memory while loaded | 2.49 GB | 2.49 GB |
| load time | 5.9 s | 3.2 s |
| CER, dilu sentences | 9.1% | 8.9% |

17 of 18 sentences came out word for word the same. The one difference was a
single word in a sentence both got partly wrong.

**What this doesn't change.** "While loaded" is the same for both. About
0.4 GB of it is CUDA itself, and the rest follows the model: it's freed when
the model is released. On Windows, the graphics card's memory counts against
the same commit limit. So the copy removes the 1.2 GB spike of every load,
but not the cost of keeping Friday's ears loaded.

Tests: `tests/test_shrink_whisper.py`. `tests/test_voice_pipeline.py` now
reads the folder name from the config.

Adhi scored the copy on the recordings the same evening. On the first set,
the original got CER 0.20 and WER 0.42, and the copy CER 0.20 and WER 0.40.
On the study set, the original got CER 0.14 and WER 0.44, and the copy
CER 0.14 and WER 0.42. Speeds were about the same (median 892 against 934 ms,
and 1,223 against 1,252 ms).

## 2026-12-11: speech models Jarvis isn't using are let go

The same evening, Jarvis said "short of memory" to every question: even
Whisper small (240 MB) wouldn't load. With Jarvis closed, 15.7 of the 23.6 GB
commit limit was in use, so Jarvis had about 8 GB. Each part of it, loaded
the way Jarvis loads it, in one process, in this order:

| part | memory |
|---|---|
| Whisper small on the GPU (with CUDA itself) | 1.34 GB |
| Friday's Whisper (int8 copy) | 2.08 GB |
| Kokoro on the GPU | 1.56 GB |
| e5 sentence encoder (torch, CPU) | 1.44 GB |
| emotion model (torch, GPU) | 0.39 GB |
| Piper | 0.12 GB |

That's 7.3 GB before the window and the rest. `CUDA_MODULE_LOADING=LAZY`
changed nothing. Kokoro on the CPU takes 0.40 GB instead of 1.74, but a
long sentence takes 1.4 s instead of 0.32 s. Letting a GPU Kokoro go only
gave 0.5 GB back, so it can't make room on the fly.

The part Jarvis could fix: a speech model, once loaded, stayed loaded. After
one switch to Friday, her 2 GB stayed for the whole session in English too.
Now (`voice/stt.py`):

- **A switch lets go of the last language's model.** `prepare()` keeps only
  the new language's model and language detection's. Measured with the real
  models: 1.79 GB in English, 3.92 GB with Friday's model, and 1.86 GB back
  in English. Switching to Friday again loads it again, in the background,
  about 3 s.
- **A model that won't fit gets the room of the ones not in use.** It's
  loaded once more after they're let go.
- **Friday hears Sinhala even without language detection.** If Whisper
  small can't load while Friday's model can, she transcribes in Sinhala
  without detection and tries detection again a minute later. In English,
  small is the model that writes the words, so it's still required.

Tests: four more in `tests/test_speech_memory.py`.

What fixes it at the root is Windows. The laptop's RAM was mostly free (6 GB
free, 75 MB of the page file in use), but the commit limit (RAM plus the
8 GB page file) was nearly reached. A 16 GB page file raises the limit to
31.6 GB, and C: needs room for it. That's Adhi's to change.
