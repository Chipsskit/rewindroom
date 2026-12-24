# RewindRoom

**SpendWise is a queue where people decide on claims. RewindRoom is a machine at work: an AI agent repairs a loan ledger live, and people in the room can pause it, correct it, or rewind the data to any earlier step.**

> **Not live yet.** Built so far: the API with the agent (LangGraph, four tools), pause, resume, corrections, rewind with conflict detection, sign-in and roles. The live screen comes next. The agent has run with a scripted stand-in only, so there is no AI score here yet.

**Measured:** 100 of 100 random histories on 2,000 loans rewound to the exact ledger ([script](api/scripts/measure_rewind.py), [result](docs/measurements/rewind.json)).

## Run it

Needs [uv](https://docs.astral.sh/uv/), Node 22.22.2 or newer (or 24.15+) and Docker.

```bash
make setup    # installs everything and creates .env
make db       # Postgres in Docker
make api      # http://localhost:8100
make web      # http://localhost:5173, in a second terminal
make check    # format, lint, types, tests, build
make e2e      # Chromium and Firefox against the real API
```

## Read more

- [Architecture](docs/architecture.md): how pause and rewind work, and how live rooms will
- [Decisions](docs/decisions.md): each choice, its cost, and what was rejected
- [Study guide](docs/study-guide.md) and [interview prep](docs/interview-prep.md)
- [Research](docs/research.md): why this project

Live runs need a model key in `.env`. [.env.example](.env.example) lists the names.

All loan data is synthetic. RewindRoom makes no claim of regulatory compliance.
