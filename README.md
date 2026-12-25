# RewindRoom

**SpendWise is a queue where people decide on claims. RewindRoom is a machine at work: an AI agent repairs a loan ledger live, and people in the room can pause it, correct it, or rewind the data to any earlier step.**

**Live: [rewindroom.vercel.app](https://rewindroom.vercel.app)**. A recorded run plays at once. "Run live" opens a room with the real agent: choose a demo person, no sign-up. The free server may need up to a minute to wake, and live runs are limited to a few a day.

React and TypeScript, FastAPI, LangGraph, WebSockets, an MCP server, Postgres on Neon, Playwright and an agent eval in CI.

**Measured:**

- 100 of 100 random histories on 2,000 loans rewound to the exact ledger ([script](api/scripts/measure_rewind.py), [result](docs/measurements/rewind.json)).
- The agent fixed 12 of 12 planted errors with no wrong edits, in one recorded run with `gemini-3.5-flash-lite` on 25 December 2026 ([script](api/evals/run.py), [result](api/evals/results/gate.json)). CI replays it.
- The live first screen shows the ledger after 1.7 seconds on a simulated slow phone, median of 10 visits from India ([script](web/measure/first-screen.measure.ts), [result](docs/measurements/first-screen-live.json)).

## Run it

Needs [uv](https://docs.astral.sh/uv/), Node 22.22.2 or newer (or 24.15+) and Docker.

```bash
make setup    # installs everything and creates .env
make db       # Postgres in Docker
make demo     # the API with a scripted agent, no AI key needed
make web      # http://localhost:5173, in a second terminal
make check    # format, lint, types, tests, build
make e2e      # Chromium and Firefox against the real API
make e2e-live # the same against the live site, uses two of the day's live runs
```

## Use it from your own AI tool

The API is also an [MCP](https://modelcontextprotocol.io) server (specification 2026-07-28, stateless). Other AI tools can look for errors in a room's ledger and correct them. Everybody in the room sees it live and can rewind it. With `make demo` running, get a token for two hours and list the tools:

```bash
TOKEN=$(curl -s localhost:8100/v1/sessions -H 'Content-Type: application/json' \
  -d '{"email":"asha@demo.example","password":"rewind-demo"}' | sed 's/.*"token":"\([^"]*\)".*/\1/')
npx @modelcontextprotocol/inspector --cli http://localhost:8100/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/list
```

Any MCP client that can send this header works the same way. The `run_id` that each tool asks for is the end of the room's link. [How it works](docs/architecture.md#the-mcp-server).

## Read more

- [Architecture](docs/architecture.md): how pause, rewind and live rooms work
- [Decisions](docs/decisions.md): each choice, its cost, and what was rejected
- [Study guide](docs/study-guide.md): the ideas behind it, explained simply
- [Launch](docs/launch.md): how it went online, what was checked, how to go back

For runs with a real AI, put a model key in `.env` and use `make api` instead of `make demo`. [.env.example](.env.example) lists the names.

All loan data is synthetic. RewindRoom makes no claim of regulatory compliance.
