# Launch

Nothing is online yet. Each open step makes something public or creates an account, so a person does it or says yes to it first. Keys go straight into the provider's page, never into a file in this repo or into a chat.

## Before

1. **Name: decided.** It stays RewindRoom (D61).
2. **Look up the model's daily limit** in Google AI Studio. One run takes about 20 to 30 requests. Set `REWINDROOM_RUNS_PER_DAY` so that all runs of a day fit.
3. **Push and merge: done** on 25 December 2026. CI is green on `main`.

## Database: Neon (done)

Set up on 25 December 2026: project `rewindroom`, Postgres 17, Singapore, Free plan. [neon.ts](../neon.ts) describes it. The tables and demo accounts exist.

- `REWINDROOM_DATABASE_URL` on Render is the **direct** address, without `-pooler`. Locally it is `DATABASE_URL_UNPOOLED` in `.env`.
- `make api-neon` starts the API on this computer with the live database. Do not use it after the launch: a starting API pauses all live runs.

**Checked:** all four browser tests passed with the API on this computer and the database on a temporary Neon branch, using the scripted agent. After Neon had gone to sleep, the first request took 1.5 seconds. One agent step took 1.8 seconds of database time from India, about 41 round trips of 44 ms. Render is in the same region as Neon, so this should be far less there. **Measure it after the launch.**

## API: Render

1. New, Blueprint, choose this repository. Render reads `render.yaml`.
2. Fill in the values it asks for. The names are explained in [.env.example](../.env.example).
   - `REWINDROOM_ALLOWED_ORIGINS`: the page's address as a JSON list, for example `["https://rewindroom.vercel.app"]`, without a slash at the end.
3. Open `/healthz` on the new address. It answers `{"status":"ok"}`.
4. **Is the address `rewindroom-api.onrender.com`?** If that name was taken, Render adds letters. Then change it in the `Content-Security-Policy` of [vercel.json](../web/vercel.json), in both places. Otherwise the browser blocks every request.

## Page: Vercel

1. Import the repository and set **Root Directory** to `web`.
2. Set `VITE_API_URL` to the API's address, without a slash at the end.
3. If Vercel gave the page another address than planned, correct `REWINDROOM_ALLOWED_ORIGINS` on Render.

## Check the live site

- [ ] In a private window, the recorded run plays at once while the API sleeps.
- [ ] "Run live" wakes the server. Write down how long it takes. The page says "about a minute".
- [ ] A live run works with a second person on a phone.
- [ ] The browser's console shows no blocked requests.
- [ ] The live address stands first in the README, and `noindex` is removed from `index.html` if search engines may list the page.

## Going back

Vercel and Render both keep earlier deployments and can switch back to one. Database changes are only ever added, so an earlier API still works with the newer tables.
