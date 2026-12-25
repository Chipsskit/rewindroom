# Launch

Nothing here has been done yet. Each step makes something public or creates an account, so a person does it or says yes to it first. Keys go straight into the provider's page, never into a file in this repo or into a chat.

## Before

1. **Decide on the name.** An active clip channel uses rewindroom.app, and Rubrik sells a product called Agent Rewind. The name is in the page title, `render.yaml`, `vercel.json` and the README.
2. **Look up the model's daily limit** in Google AI Studio. One run takes about 20 to 30 requests. Set `REWINDROOM_RUNS_PER_DAY` so that all runs of a day fit.
3. **Push the branches and open a pull request.** CI has to be green.

## Database: Neon

1. Create a project in Singapore, with Postgres 17.
2. Copy the **direct** connection string, not the pooled one. The API has its own pool.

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
