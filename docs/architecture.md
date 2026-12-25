# Architecture, version 1

An AI agent repairs a messy, synthetic loan ledger while signed-in people watch. An Operator can pause it, correct it, or rewind the ledger to any earlier step.

**Status:** version 1 is online at <https://rewindroom.vercel.app>. [launch.md](launch.md) says how, and what was checked. Why each choice was made, and what was rejected, is in [decisions.md](decisions.md) (D1 to D64).

## The one idea to remember

There are two histories: what happened to the **ledger**, and what the **agent** remembers. If they disagree after a rewind, the agent acts on a ledger that no longer exists.

So one of them leads. **The event log in Postgres is the truth. LangGraph's checkpoints follow it.** A rewind first changes the ledger in one database transaction. The agent's memory is moved to match only when the run resumes, using what the log says.

## The whole picture

```mermaid
flowchart LR
  subgraph V["Vercel (always on)"]
    WEB["React app"]
    REC["Recorded run<br/>(static JSON)"]
  end
  subgraph R["Render, Singapore (sleeps when idle)"]
    API["FastAPI: REST + WebSocket"]
    HUB["Room hub<br/>(in memory)"]
    RUN["Runner: LangGraph agent"]
    LED["Ledger service"]
  end
  DB[("Neon Postgres<br/>events, ledger rows,<br/>checkpoints")]
  LLM["Model<br/>(OpenAI format)"]

  WEB --> REC
  WEB -- "commands (REST)" --> API
  API -- "events (WebSocket)" --> WEB
  API --> LED
  RUN --> LED
  LED --> DB
  LED -- "after commit" --> HUB --> API
  RUN -- "checkpoints" --> DB
  RUN --> LLM
```

One Python process, one database. Every ledger write, by the agent or a person, goes through the ledger service. Nothing else may write to it.

## The screen

| Part | What it does |
| --- | --- |
| Ledger grid | 2,000 loans, virtualised. Cells changed by the latest event are highlighted |
| Timeline | One entry per tool call, correction, pause and rewind, newest on top. Selecting one previews the ledger at that step |
| Controls | Pause, Resume, Correct, Rewind to here. A Viewer sees the state, not the controls |
| Presence | Who is in the room, and their role |
| Source label | "Recorded run, captured on [date]", or "Live" with the model's name. A scripted agent is labelled as one. Always visible |

**Colour says who did it, and nothing else:** blue is the agent, orange a person, violet a rewind. The same colours are used in the timeline and in the changed cells.

**No approval look.** The agent never asks for permission. There is no Approve button, no queue and no waiting list. People interrupt a running process.

## Data

```mermaid
erDiagram
  users ||--o{ runs : starts
  runs ||--o{ events : "is recorded as"
  runs ||--o{ ledger_rows : "has its own copy of"

  users { text role "operator or viewer" text password_hash }
  runs { uuid id "also room id and LangGraph thread_id" text status bool pause_requested int head_seq uuid agent_step_id }
  events { int seq "1, 2, 3 in each run, no gaps" text type uuid actor_id "null means the agent" uuid step_id uuid agent_step_id jsonb payload }
  ledger_rows { text loan_id jsonb data int version int person_seq }
```

- **`events` is append-only.** Primary key `(run_id, seq)`. A write that changes the ledger stores each changed row's full state before and after.
- **`ledger_rows` is the current state**, kept so that reads do not replay the log. It can always be rebuilt from the seed and the events, and a test does that.
- **`version`** goes up on every change and never comes back down, even on a rewind.
- **`person_seq`** is the sequence number of the newest person's edit that the row still contains, or null. It is part of the saved row state, so a rewind restores it too.
- **`agent_step_id`** on an event names the agent step whose memory belongs to that moment.
- LangGraph's own tables hold the checkpoints. They are deleted together with their run.
- Eight event types. Three change rows: `step_finished`, `corrected`, `rewound`. Five only tell what happened: `run_started`, `pause_requested`, `paused` (with a reason and the next step), `resumed`, `run_finished`.

Amounts are whole minor units (paise, cents), never decimals.

### The write path

Each write is one transaction:

1. Lock the run's row with `SELECT ... FOR UPDATE`.
2. Check the rule: role, expected version, run state.
3. Update `ledger_rows`, insert the event with `head_seq + 1`, update `head_seq`.
4. Commit. Only then publish the event to the room.

The lock makes writes in one room happen one at a time, so sequence numbers have no gaps and match commit order. A Postgres sequence gives neither. Different rooms do not block each other.

## The agent

```mermaid
stateDiagram-v2
  [*] --> decide
  decide --> gate: chose a tool
  decide --> [*]: finished
  gate --> gate: paused (interrupt)
  gate --> act: carry on
  gate --> decide: a person changed the ledger
  act --> decide
```

- **decide** asks the model for one next tool call and gives it a new `step_id`. It has no side effects.
- **gate** reads `pause_requested`. If set, it calls LangGraph's `interrupt()`.
- **act** runs one tool through the ledger service.

The gate is its own node because LangGraph restarts an interrupted node from its first line. A side effect placed before `interrupt()` would happen twice.

### Tools

| Tool | Kind | What it does |
| --- | --- | --- |
| `find_suspects(check)` | read | Runs one of four checks, returns at most 20 loans with evidence |
| `read_loan(loan_id)` | read | One loan as it is now, with its source note |
| `correct_field(loan_id, field, value, reason)` | write | Changes one allowed field |
| `merge_duplicate(keep_id, duplicate_id, reason)` | write | Closes a duplicate and links it to the loan that stays |

The checks find *suspects*, not errors. Some suspects are correct, such as a borrower who overpaid and really has a negative balance. The agent has to read the evidence, which is what makes the eval worth running.

Tool limits are in code, not in the prompt: allowed fields only, 60 steps a run (rewound steps count too), and **the agent cannot write to a row that holds a person's edit**. It gets a refusal and moves on. Text in the ledger is data, so an instruction hidden in a note can reach nothing beyond these four tools.

### Exactly once

If the server dies after a tool commits but before LangGraph saves its checkpoint, the step runs again on recovery. `step_id` was saved by `decide`, and the log has a unique index on it. The second attempt finds the first result and returns that.

## Pause and resume

1. The Operator presses Pause. The server sets `pause_requested`, and the screen says "Pausing".
2. A tool that is running finishes. A model request that is in flight finishes too, but the tool it chose does not run.
3. The gate interrupts. The screen says "Paused before step 8" and shows what the agent was about to do.
4. On resume, the runner compares the log with what the agent knows:

| Since the pause | What happens |
| --- | --- |
| Nothing changed | Carry on with the saved choice |
| A person corrected a row | Drop the choice, tell the agent what changed, decide again |
| A rewind | Fork from the older checkpoint, see below |

If Render restarts during a run, start-up finds runs marked as running with no runner and marks them paused, with the reason. An Operator can resume them.

## Rewind

The run must be paused or finished. The request carries the target step and the `head_seq` the Operator was looking at.

**The ledger.** For every row changed after the target, take its state from before the first of those changes. Write those states back as **one new `rewound` event**. Nothing is deleted from the log, so a rewind can itself be rewound, and the record shows who did it.

**Conflicts.** A row conflicts when its `person_seq` is later than the target and its values differ from the target's: rewinding would erase someone's work.

```mermaid
sequenceDiagram
  actor O as Operator
  participant A as API
  participant DB as Postgres
  O->>A: rewind to step 5, I saw 14 events
  A->>DB: lock the run
  alt someone acted since event 14
    A-->>O: 409 STALE_VIEW
  else a person edited LN-0412 after step 5
    A-->>O: 409 REWIND_CONFLICT, who and which values
    O->>A: same request, with keep or restore for LN-0412
  end
  A->>DB: restore rows, append "rewound", commit
  A-->>O: 200, and the event goes to everyone in the room
```

**What this guarantees**, and the tests must prove:

- With no conflicts, or with "restore" for all of them, the hash of the ledger equals the hash at the target step.
- With "keep", it differs only in the rows named in the event.
- A person's edit is never removed without that person's row being shown first.

**The agent's memory.** The `rewound` event names the target's `agent_step_id`. On resume, the runner finds the checkpoint in LangGraph's history where that step had just finished, forks it with `update_state`, adds a note about the rewind and any person's edits that still stand, and continues from `decide`. If the server dies between rewind and resume, nothing is lost, because the fork is worked out from the log.

One case needs more: the server died after a tool's ledger change was saved and before its checkpoint was, and someone rewinds to exactly that step. No checkpoint fits. The runner then completes the memory itself, from the choice saved before the step and the result in the log.

This behaviour (pause before the tool, re-deciding, forking by step id) was tried in a throwaway script against LangGraph 1.3.6 before this was written.

## Live rooms

One room per run. Commands go over REST, where they get status codes, typed errors and API tests. The WebSocket carries events to the browser.

**Joining and reconnecting are the same thing:**

1. The browser loads the snapshot and the history over REST, opens the socket and sends `{type: "hello", token, after_seq}`. The token travels in a message because a browser cannot set headers on a WebSocket, and a token in the address ends up in logs. No valid hello within 5 seconds closes the socket.
2. The server lets the client join first, so new events collect in its inbox. Then it sends everything after `after_seq` from the database, then the inbox, skipping what was already sent. Reading first and joining second would lose what happens in between.
3. Two writers can commit close together and be announced in the wrong order. The server notices the gap and reads the log again, which has the right order.
4. The browser ignores a `seq` it already has. A gap means it reconnects from its last good `seq`.

A client that reads too slowly is disconnected when its queue is full, and catches up the same way. Presence messages have no sequence number, because only the latest one matters.

**Close codes.** `4401` (not signed in) and `4404` (no such run) mean: do not try again. After anything else the browser comes back, waiting longer each time, with some randomness so that a restarted server is not hit by everybody at once. A ping without an answer within 10 seconds counts as a lost connection.

Render counts incoming WebSocket messages as activity, so a ping every 30 seconds keeps the server awake while a room is open. Hidden tabs stop pinging after 5 minutes, which saves the free hours RewindRoom shares with FaultNote.

## Roles

| | Viewer | Operator |
| --- | --- | --- |
| Watch a room, see presence | yes | yes |
| Start, pause, resume, correct, rewind | **403** | yes |

The server checks the role on every route. One test calls every command as a Viewer and expects 403. Another walks all routes of the app and fails if a new command has no role check. Hiding buttons is only politeness.

Sign-in returns a signed token that lasts two hours. It is kept in `sessionStorage`, which is separate for each tab, so one browser can hold an Operator tab and a Viewer tab. Four demo accounts are seeded, two for each role, and their passwords are public on purpose. Each run has its own ledger copy and an unguessable id, so visitors do not disturb each other.

## API

| Route | Role | Notable answers |
| --- | --- | --- |
| `POST /v1/sessions` | none | 200 token, 401 |
| `POST /v1/runs` | operator | 201, 429 `QUOTA_EXHAUSTED` or `SERVER_BUSY`, 503 `MODEL_UNAVAILABLE` |
| `GET /v1/runs/{id}` | any | Snapshot: rows, state, `head_seq` |
| `GET /v1/runs/{id}/events?after=` | any | Events in order |
| `POST /v1/runs/{id}/pause`, `/resume` | operator | 202, 409 `RUN_NOT_RUNNING`, `RUN_NOT_PAUSED`. Resume also has the answers of a start |
| `POST /v1/runs/{id}/corrections` | operator | 200, 409 `VERSION_CONFLICT` with who changed it |
| `POST /v1/runs/{id}/rewinds` | operator | 200, 409 `STALE_VIEW`, `REWIND_CONFLICT`, `RUN_NOT_PAUSED` |
| `WS /v1/runs/{id}/ws` | any | Events and presence |
| `GET /healthz` | none | Process is up. Does not touch the database |

Every error is one Pydantic union, told apart by `code`. FastAPI writes it into the OpenAPI file, `openapi-typescript` turns that into types, and the React code switches on `code`. CI regenerates both files and fails if they differ from the committed ones.

`/healthz` leaves the database alone because Render calls it all the time. Otherwise Neon could never sleep, and its free compute hours would run out.

## The MCP server

`/mcp` offers the ledger to other people's AI tools, over the Model Context Protocol in its version of 28 July 2026. The code is [mcp.py](../api/src/rewindroom/mcp.py), on the official Python SDK.

| Tool | Role | Does |
| --- | --- | --- |
| `find_suspects` | any | One check over the whole ledger |
| `read_loan` | any | One loan, with its version |
| `correct_field` | operator | Changes one field |
| `merge_duplicate` | operator | Closes a second copy of a loan |

- **No session.** Each call is one POST that says everything: who asks (the same signed token as the page), which run (`run_id`), and for a write, which version of the loan it has read. Clients of the older protocol versions work too.
- **A write is an edit of the signed-in person.** It takes the same path as a correction on the page: same lock, same version check, one `corrected` event with `through: "mcp"` and the reason. The room sees it live, the agent leaves the loan alone, and it can be rewound.
- **Same rules as the agent.** Both use the functions in [tools.py](../api/src/rewindroom/agent/tools.py) to find unusual loans and to judge a merge.
- **Refusals are answers.** A conflict, a missing role or a bad value comes back as a tool result marked `isError`, so the AI can read it and try something else. A missing or expired token is a 401.
- **Limits.** 120 calls a minute for each person, 64 kB a request, and no calls from web pages of other origins.

**Not there:** the MCP way of signing in with OAuth. A client must be able to send a header, and the token lasts two hours. There is also no tool that lists runs, because the run's id is what keeps rooms apart. Starting, pausing and rewinding stay with the page.

## The browser

```mermaid
flowchart LR
  S["Snapshot (REST)"] --> F
  W["WebSocket"] --> F["applyEvent(state, event)"]
  J["Recorded JSON"] --> F
  F --> G["Grid"]
  F --> T["Timeline"]
```

**One pure function, `applyEvent`, builds the screen from events.** Live rooms, the recorded run and the timeline preview all use it. So the first screen is the real product playing real events, not a video or a second implementation. A shared test file checks that Python and TypeScript reach the same ledger from the same events.

TanStack Query holds the snapshot and sends commands. Events are written into its cache. No second state library.

## The first screen, and failure

The app and the recorded run are static files on Vercel. They need nothing from Render.

| Situation | What the visitor sees |
| --- | --- |
| First visit | The recorded run plays at once, with its label and capture date. The page asks the API for nothing |
| Presses "Run live" | One-click demo accounts, and an honest "Waking the free server" while the recording goes on. A click on an account waits until the server answers |
| Model quota used up | The API answers `QUOTA_EXHAUSTED`. The page says so and returns to the recorded run, with the same label |
| Model down or answering nonsense | The run pauses with a reason. It can be resumed or rewound |
| Connection lost | "Reconnecting", then catch-up without duplicates |

A recorded run is never shown as live.

**What the recording is.** `make capture-run` starts a real run with the real model. A script plays two demo people: Asha pauses and corrects a loan, Kabir pauses and rewinds, and keeps Asha's correction. All events are saved as the server wrote them. The page plays them faster than they happened, and says so. A test replays the file against today's data model, so an outdated recording fails CI.

## The model

Any server that speaks the OpenAI chat format, set by environment variables. The project uses `gemini-3.5-flash-lite`, like FaultNote, with brief thinking (`reasoning_effort: low`). Google lists it as free of charge on the free tier, may use the content to improve its products (acceptable for synthetic data), and does not guarantee the limits. **The real daily limit is shown only in your AI Studio account**, and it decides how many live runs a day are possible. The recorded run took 20 model calls and would cost 3.8 US cents at paid prices.

The API also has its own daily limit on runs, and at most 3 run at the same time.

## Tests and the eval gate

| Level | What it proves |
| --- | --- |
| pytest, no database | Tools, seed, model client, scoring |
| pytest over HTTP | The official MCP client against a real server: tools, roles, conflicts, limits, and the protocol's refusals |
| pytest with Postgres | The agent with a stand-in model and real checkpoints, write path, rewind hashes, conflicts, every role on every command, simultaneous writers, reconnect without loss or duplicates |
| Vitest | `applyEvent` against the shared history, reconnecting, grid, forms after a conflict, error handling |
| Playwright | Real API, real Postgres, scripted model. A cut connection that catches up. axe finds no accessibility problems on the pages it checks. **One test drives an Operator in Chromium and a Viewer in Firefox** through run, pause, correct, resume and rewind |
| Eval gate | The agent on the seeded ledger |

**The eval.** The seed plants a known number of errors and of correct-but-odd decoys. The score is: errors fixed, wrong edits, steps used. A real model is run by hand and its answers are recorded, keyed by a hash of the full request. CI replays them without a key and fails if the score drops. A changed prompt has no recordings, so it must be measured again. CI also checks a complete run with a scripted stand-in, and that a careless one is noticed. **The limit:** this catches changes in our prompt, tools and code. It does not notice the provider changing its model.

## Numbers to publish

Each comes from a script in this repo, with its date and machine.

**Measured:** 100 of 100 random histories on 2,000 loans gave back the exact ledger after every rewind (25 December 2026, `make measure-rewind`, [result](measurements/rewind.json)).

**Agent, 25 December 2026, `gemini-3.5-flash-lite`:** 12 of 12 planted errors fixed and no wrong edits on the demo ledger, one run ([result](../api/evals/results/gate.json)). Two practice ledgers gave the same. Three runs are too few for a rate.

**First screen, 25 December 2026:** a visible ledger after 1.5 seconds (median of 10 visits) with no API running, an empty cache, a 4 times slower processor and a simulated slow 4G line ([result](measurements/first-screen.json)). The files came from this computer, so the way to Vercel is not in it.

**Live delay, 25 December 2026:** 15 ms from one person's click to the new entry in another browser window, 21 ms at the 95th percentile, over 40 corrections ([result](measurements/live-delay.json)). Everything ran on one computer. Over the internet, the distance to Singapore comes on top.

Both come from `make measure-web`.

| Still to measure | How |
| --- | --- |
| Errors fixed and wrong edits, over 20 runs | `make eval-measure`, with model name and date |
| First screen and waking time on the live site | After the launch, see [launch.md](launch.md) |

## What is reused, and what is not

| From | Reused | Changed |
| --- | --- | --- |
| SpendWise | Virtualised real `<table>` with spacer rows | Scrolls in its own panel, highlights cells |
| SpendWise | `409` that names who acted first, errors as a union on `code` | Moved from a mock to a real server, extended to rewinds |
| SpendWise | Playwright fixtures, CSP served in `vite preview`, lint and format setup | Two browsers in one test |
| FaultNote | `create_app()`, settings, connection pool, SQL migrations with a lock | |
| FaultNote | Model client, scripted model, recorder and replay gate | Tells a daily quota apart from a short rate limit |
| FaultNote | Docker, `render.yaml`, Neon in Singapore | API only |

**Not copied:** SpendWise's claims, policy, queue and approvals. FaultNote's triage, search, confidence rules and "needs a person" step.

## Limits accepted in version 1

- **One API process.** The room hub is in memory. A second process would need Postgres `LISTEN/NOTIFY` or Redis to share events. Render's free plan allows only one anyway.
- Conflicts are per row, not per field.
- Everyone who uses the demo's Operator accounts is the same few users. The room id is what keeps rooms apart.
- Runs are deleted after 24 hours.
- Synthetic data only, and no claim of regulatory compliance.

## Milestones

Each ends with green CI and its docs: study guide and decisions.

1. **Ledger (built).** Schema, seed, event log, corrections, rewind with conflicts, sign-in, roles, API tests. No agent, no screen. The hardest part comes first, where it is cheapest to test.
2. **Agent (built).** Graph, four tools, pause, resume, recovery, eval and gate.
3. **Room (built).** WebSocket, grid, timeline, presence, controls, two-browser test.
4. **First screen (built) and launch (open).** Recorded run, wake-up, quota fallback, measurements, README. Deploying waits for a yes.

Version 2, after launch: MCP server (built), then Langfuse tracing.
