# RewindRoom

**SpendWise is a queue where people decide on claims. RewindRoom is a machine at work: an AI agent repairs a loan ledger live, and people in the room can pause it, correct it, or rewind the data to any earlier step.**

> **Not live yet.** The design is written and the project skeleton runs. Pausing, correcting and rewinding are planned, not built.

## Run it

Needs [uv](https://docs.astral.sh/uv/), Node 22.22.2 or newer (or 24.15+) and, from milestone 1, Docker.

```bash
make setup    # installs everything and creates .env
make api      # http://localhost:8100
make web      # http://localhost:5173, in a second terminal
make check    # format, lint, types, tests, build
make e2e      # Chromium and Firefox against the real API
```

## Read more

- [Architecture](docs/architecture.md): how pause, rewind and live rooms will work
- [Decisions](docs/decisions.md): each choice, its cost, and what was rejected
- [Research](docs/research.md): why this project

All loan data will be synthetic. RewindRoom makes no claim of regulatory compliance.
