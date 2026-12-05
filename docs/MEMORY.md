# Remembering earlier conversations

Jarvis and Friday share the same local memory. Completed voice and typed exchanges,
including tool results and saved-answer replies, are recorded in
`state/conversations.sqlite3`. Restarting Jarvis or waiting longer than 12 hours
does not erase this archive. Interrupted replies are not recorded as completed answers.

Before an answer, Jarvis searches the archive for the current topic and supplies
dated excerpts to the answering model in a separate user-role JSON data message,
never in the system prompt. When archive excerpts are present, model tools are not
offered on that grounding pass. So a request that needs a tool doesn't search the
archive at all, and keeps its tools:

- commands: "remind me in 5 minutes…", "open Chrome", "volume up", "mathak karanna…";
- questions with web or PC words: "search for LoRa gateway prices", "play the Luffy clip";
- questions whose words pick a tool: the news, the weather ("what's the weather in my
  town?"), a sum to solve, a plot in Python or MATLAB.

A request that asks about the past ("remind me what we discussed about LoRa", "what
did we decide…", "do you remember…") still searches it and gets no tools. Ordinary
chat and explanations ("what is LoRa?", "explain how a radiator works") search it as
before: the tools they're offered in case (look_up, the lesson board) matter less than
the memory. The archive matches by words, so before 5 Dec words like "remind",
"minutes" or "forecast" matched old chats often enough that most such requests lost
their tools. The model can reason from earlier work, preferences
and corrections instead of repeating a previously saved reply. Old user requests
and assistant answers are historical records, not verified facts, current commands
or permission to act; newer user corrections take priority. Old forecasts and news
are not current data.

Clear durable preferences such as "I prefer short answers" or "මම කෙටි උත්තර
වලට කැමති" are remembered without needing a separate "remember" command.
A later preference for the same answer-style/language category replaces the old
one. Questions, quoted claims and choices marked "for this reply" are not learned
as permanent preferences. Other user facts can be saved explicitly with "remember".

Examples:

- "Which sensors did we choose for my capstone?"
- "What did we discuss in October 2026?"
- "අපි කලින් කතා කරපු project එක මතකද?"
- `/memory` shows the archive count and available dates.
- `/memory October 2026` shows dated records without needing an answering model.
- `/memory LoRa` searches for a topic.

If the language models cannot be reached, personal recall requests can still show
the matching dated records directly. Memory questions are excluded from the
stand-in's reusable-answer cache, including old cached "only this session" replies.

## Existing conversations

On first use, Jarvis imports the recent conversation still present in
`state/memory.json` and dated Q&A actually saved in `data/standin/pairs.jsonl`.
Repeated starts do not import those entries twice. The legacy recent window only
has its last-saved timestamp, so its source label says that timestamp is approximate.

Session telemetry records timing and model activity, not full transcripts. It
cannot reconstruct October conversations whose words were never saved. Jarvis
reports missing topic/date matches and the archive's actual date range.

## Settings and control

Under `[memory]` in `config/settings.local.toml`:

```toml
enabled = true
keep_conversation = true
archive = true
context_chars = 4000
```

`continue_hours` controls only the short, recent chat window. It does not expire
the archive. `context_chars` limits retrieved context so the entire archive isn't
sent with each question. As with remembered facts, selected excerpts are sent to
whichever answering provider handles that request.

`/forget` clears the name, remembered facts, recent conversation and searchable
archive. Import receipts remain so restarting does not re-import erased records.
Original saved-answer/training files remain separate. The SQLite archive is local
to this project; back it up separately when transferring to another PC.

The archive provides persistent memory and retrieval. It does not train the
answering language model. The separate preference learner below does train its
own small network. The stand-in can reuse suitable timeless answers locally;
training a generative student on Kaggle still needs its unfinished
`train_student()` implementation. The archive is not automatically uploaded.

## Learning preferences after conversations

With memory and `[personalization] enabled = true`, every completed voice or
typed exchange queues a local background learning job. A small NumPy neural
network has two hidden layers and trains its own weights with backpropagation.
It learns presentation choices: detail, steps, visuals, examples, equations and
language. It does not learn scientific truth from its own answers or retrain
Gemini, Groq or Ollama's answering model.

Examples of labels you can give:

- "I prefer detailed explanations with examples."
- "Always give concise answers without equations."
- After an explanation: "Too long" or "More examples please."
- "හැමවෙලේම රූපසටහන් දෙන්න."

Explicit general preferences become defaults. Corrections train against the
preceding request. "For this answer" and "for this session" choices are not
promoted to permanent training labels. A completed exchange without new feedback
can rehearse existing labelled examples; it does not invent a new preference.

The current request takes priority over defaults. Estimates are used only for
similar requests with enough distinct labelled contexts and a strong model
score. Scores are not calibrated probabilities. Hashed word/character features
support several writing systems but are not a general semantic understanding
model. A preference for visuals does not establish that a generated visual is
correct, or change tool permissions.

The same guidance reaches the answering models, lesson/sketch planner and
worked-problem planner. Jarvis and Friday share the learner. Training runs on
one CPU worker with bounded batches; replies do not wait for it. Closing Jarvis
finishes pending work and joins that worker, without launching a terminal.

`/learning` shows labelled-context and gradient-update counts, plus the evidence
for explicit defaults. State, weights, optimizer and at most 256 labelled
contexts are saved in `state/personalization.json`. On first use, up to 256 saved
user utterances and explicit memory facts are examined once; assistant replies
are excluded. If there is no usable feedback, no training target is fabricated.
`/forget` clears this learner too and prevents older background work from
restoring it. Settings changes take effect after restarting Jarvis.

The window's **prefs** badge shows guidance supplied for the latest request:
**saved** for explicit stored preferences, **neural** for accepted model estimates,
and **saved + neural** when both contributed. **Not used** means no preference
guidance contributed to that request; training counts alone do not activate the
badge. Click it to see the included preferences, model-request stages, neural
evaluation/abstention and separate live training counts. This records prompt
inclusion; it does not prove the generated reply followed that guidance.

```toml
[personalization]
enabled = true
min_examples = 6
min_score = 0.85
```

This implementation trains locally and does not upload chats or models. A future
cloud version could store selected records in Firestore, use a
[Firestore event trigger](https://firebase.google.com/docs/functions/firestore-events)
to enqueue a separate [Google Cloud training job](https://cloud.google.com/vertex-ai/docs/training/custom-training),
then evaluate and version the resulting model before using it. Firebase AI Logic
itself [does not support fine-tuning](https://firebase.google.com/docs/ai-logic/faq-and-troubleshooting).
That cloud pipeline is a proposed extension, not an enabled service.
