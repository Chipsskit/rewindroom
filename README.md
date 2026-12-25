# RewindRoom

**SpendWise is a queue where people decide on claims. RewindRoom is a machine at work: an AI agent repairs a loan ledger live, and people in the room can pause it, correct it, or rewind the data to any earlier step.**

> **Not live yet.** Version 1 is built and runs on your computer. The first screen plays a recorded run, "Run live" opens a room with a LangGraph agent, presence, pause, corrections, and rewind with conflict detection.

**Measured:**

- 100 of 100 random histories on 2,000 loans rewound to the exact ledger ([script](api/scripts/measure_rewind.py), [result](docs/measurements/rewind.json)).
- The agent fixed 12 of 12 planted errors with no wrong edits, in one recorded run with `gemini-3.5-flash-lite` on 25 December 2026 ([script](api/evals/run.py), [result](api/evals/results/gate.json)). CI replays it.
- The first screen shows the ledger after 1.5 seconds with no server running, on a simulated slow phone ([script](web/measure/first-screen.measure.ts), [result](docs/measurements/first-screen.json)).

## Run it

Needs [uv](https://docs.astral.sh/uv/), Node 22.22.2 or newer (or 24.15+) and Docker.

```bash
make setup    # installs everything and creates .env
make db       # Postgres in Docker
make demo     # the API with a scripted agent, no AI key needed
make web      # http://localhost:5173, in a second terminal
make check    # format, lint, types, tests, build
make e2e      # Chromium and Firefox against the real API
```

## Read more

- [Architecture](docs/architecture.md): how pause, rewind and live rooms work
- [Decisions](docs/decisions.md): each choice, its cost, and what was rejected
- [Study guide](docs/study-guide.md) and [interview prep](docs/interview-prep.md)
- [Launch steps](docs/launch.md): what is left before it is online
- [Research](docs/research.md): why this project

For runs with a real AI, put a model key in `.env` and use `make api` instead of `make demo`. [.env.example](.env.example) lists the names.

All loan data is synthetic. RewindRoom makes no claim of regulatory compliance.
