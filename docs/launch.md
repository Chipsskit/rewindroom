# Launch

Version 1 is online since 26 December 2026: <https://rewindroom.vercel.app>. Each step made something public or creates an account, so a person did it or said yes to it first. Keys go straight into the provider's page, never into a file in this repo or into a chat.

## Before

1. **Name: decided.** It stays RewindRoom (D61).
2. **Look up the model's daily limit** in Google AI Studio. One run takes about 20 to 30 requests. Set `REWINDROOM_RUNS_PER_DAY` so that all runs of a day fit.
3. **Push and merge: done** on 25 December 2026. CI is green on `main`.

## Database: Neon (done)

Set up on 25 December 2026: project `rewindroom`, Postgres 17, Singapore, Free plan. [neon.ts](../neon.ts) describes it. The tables and demo accounts exist.

- `REWINDROOM_DATABASE_URL` on Render is the **direct** address, without `-pooler`. Locally it is `DATABASE_URL_UNPOOLED` in `.env`.
- `make api-neon` starts the API on this computer with the live database. Do not use it after the launch: a starting API pauses all live runs.

**Checked:** all four browser tests passed with the API on this computer and the database on a temporary Neon branch, using the scripted agent. After Neon had gone to sleep, the first request took 1.5 seconds. One agent step took 1.8 seconds of database time from India, about 41 round trips of 44 ms. Render is in the same region as Neon, so this should be far less there. The live measurement is under Render below.

## API: Render (done)

Live since 25 December 2026 at `https://rewindroom-api.onrender.com`, the address that `vercel.json` expects. Later deploys are started by hand.

**Checked on the live API:** both roles can sign in, a Viewer cannot start a run (403), and browsers may only use it from the page's own address. One real Gemini run repaired 12 of 12 mistakes with no wrong edits.

**Measured from India, one run:** 19 steps in 81 seconds. A typical step took 1.8 seconds, including Gemini and the database, and the fastest took 1.0. One step took 44 seconds. The likely cause is Gemini's limit per minute, which the client waits out, but retries are not logged, so this is not proven.

How it was set up:

1. New, Blueprint, choose this repository. Render reads `render.yaml`. Since the move to the public repository, the service is connected to it directly and not through the Blueprint, so a change to `render.yaml` must also be made in the service's settings.
2. Fill in the values it asks for. The names are explained in [.env.example](../.env.example).
   - `REWINDROOM_ALLOWED_ORIGINS`: the page's address as a JSON list, for example `["https://rewindroom.vercel.app"]`, without a slash at the end.
3. Open `/healthz` on the new address. It answers `{"status":"ok"}`.
4. **Is the address `rewindroom-api.onrender.com`?** If that name was taken, Render adds letters. Then change it in the `Content-Security-Policy` of [vercel.json](../web/vercel.json), in both places. Otherwise the browser blocks every request.

## Page: Vercel (done)

Live at `https://rewindroom.vercel.app`, the planned address, so Render needed no change. Vercel deploys every merge to `main` by itself, and Render does not. After a change to both, deploy the API first.

How it was set up:

1. Import the repository and set **Root Directory** to `web`.
2. Set `VITE_API_URL` to the API's address, without a slash at the end.
3. If Vercel gave the page another address than planned, correct `REWINDROOM_ALLOWED_ORIGINS` on Render.

## Check the live site

- [x] The recorded run plays at once while the API cannot be reached. Tested on the live page with the API blocked. The ledger is visible after 1.7 seconds on a simulated slow phone.
- [ ] "Run live" wakes the server. A direct request woke it in 22 seconds, once. Not yet tried through the page.
- [x] A live run works with two people, an Operator in Chromium and a Viewer in Firefox: shared room, pause, correction, finish, and a rewind that keeps the correction. After a lost connection nothing is missing or doubled. `make e2e-live` runs it.
  - The two-person test went through every step, then failed on its own error filter, which did not know the shorter 409 message of the live server. The filter is fixed and passes locally. It has not run online again, to save live runs.
- [ ] The same with a real phone.
- [x] The browser's console shows no blocked requests, only the 409 that asks what to keep.
- [x] The live address stands first in the README.
- [x] `noindex` is removed from `index.html`, so search engines may list the page.

## Going back

Vercel and Render both keep earlier deployments and can switch back to one. Database changes are only ever added, so an earlier API still works with the newer tables.
