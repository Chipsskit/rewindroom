# Decisions

Newest at the bottom. Each says what was chosen, why, and what it costs.

## Waiting for Shalvi

| Question | What was found (25 December 2026) | Needed before |
| --- | --- | --- |
| **Keep the name RewindRoom?** | No well-known software product has it. But **rewindroom.app** is an active clip channel called "Rewind Room", @rewindroom on TikTok and YouTube, which says it plans to sell its clipping tool as a subscription. rewindroom.com has been registered since 2024 and showed no page. rewind-room.com is an unrelated 1998-bedroom site. The names are free on npm and PyPI. This was a web search, not a trademark check. Recommendation: fine for a portfolio project in a different field, but searches will show theirs too | Making the repo public or deploying |

**A related product to know about:** Rubrik sells "Agent Rewind" (August 2025), which undoes AI agents' changes in company systems. So the README must not say or suggest that undoing an agent is a new idea. A large vendor sells a product for this problem. RewindRoom shows how such an undo works inside one app, live and with several people.

## Data and undo

**D1. The event log leads, LangGraph checkpoints follow.** Two stores cannot be changed in one step, so one must be the truth. *Cost:* the agent's memory is moved on resume, not at the moment of the rewind. *Rejected:* rewinding with checkpoints alone. LangGraph's docs say time travel re-runs nodes; it does not undo what they did to other data.

**D2. Event log plus a current-state table.** *Cost:* two writes for each change, in one transaction. *Rejected:* replaying the log on every read (slow), and an audit table beside normal updates (it can drift from the truth unnoticed).

**D3. A rewind is a new event.** History stays complete and a rewind can be undone. *Cost:* the log only grows. *Rejected:* deleting later events, which destroys the record of what the agent did.

**D4. Events store full rows before and after.** Undo is then "put the old row back", for every tool. *Cost:* larger events. *Rejected:* a hand-written inverse for each tool, where every new tool is a new chance for a bug.

**D5. Row lock on the run for every write.** Gives gapless numbers in commit order. *Cost:* one write at a time in each room, which is plenty here. *Rejected:* a Postgres sequence, which leaves gaps and can commit out of order, so a reconnecting client could miss an event.

**D6. Any person's later edit is a conflict, also on rows the agent never touched.** The brief asks for the same-row case. This is wider, because a rewind would erase both. *Cost:* one more question to the Operator.

**D7. Conflicts are per row.** Easy to explain and to show. *Cost:* keeping a row also keeps the agent's other changes to it. *Rejected:* per field, which can combine two halves into a row nobody ever saw.

**D8. The agent cannot overwrite a person's row.** Otherwise it could undo a correction a second later. *Cost:* it also cannot fix another error in that row.

**D9. Rewind only when paused or finished.** *Cost:* one more click. *Rejected:* rewinding under a running tool, which adds a race for no gain.

**D10. 2,000 loans, not 200.** The first plan was 200, but 200 rows do not need virtualising. The agent sees only what its tools return, so the model cost is the same. *Cost:* about 2,000 stored rows for each run, so runs are deleted after 24 hours.

## Agent

**D11. LangGraph with FaultNote's own model client, without LangChain's chat models.** FaultNote already had to handle Gemini refusing a second tool call when its signature was dropped, and that client is tested. *Cost:* no ready-made LangChain integrations. LangGraph does not need them.

**D12. One tool call at a time.** "Undo any step" needs a step to be one thing. *Cost:* slower runs.

**D13. Pause does not cancel a model request.** The answer is saved but not acted on. *Cost:* "Pausing" can last a few seconds. *Rejected:* cancelling, which spends the quota and gains nothing.

**D14. The runner is a task inside the API process.** The free plan has one instance. *Cost:* a restart interrupts runs, so start-up marks them as paused. *Rejected:* a job queue, which is a second system for one process.

**D15. The eval gate replays recorded answers.** Free, repeatable, no secret in CI. *Cost:* it does not notice the provider changing its model. *Rejected:* promptfoo or DeepEval, for now. The score here is a comparison with a known ledger, which is plain Python.

## Live rooms

**D16. WebSocket for events, REST for commands.** Commands need status codes, typed errors and simple tests. *Cost:* two channels. *Rejected:* SSE as in FaultNote. Rooms also need presence and pings from the browser.

**D17. The token goes in the first message.** *Cost:* an unauthenticated socket exists for up to 5 seconds. *Rejected:* a cookie (Vercel to Render is cross-site, and browsers restrict third-party cookies) and a token in the address (ends up in logs).

**D18. `sessionStorage` for the token.** Separate for each tab, which the two-role demo needs. *Cost:* a script injected into the page could read it. The CSP allows only our own scripts, and the token lasts two hours.

**D19. An in-memory hub.** *Cost:* one process only. Named openly as the first thing to change when scaling.

## Browser

**D20. One reducer for live, recorded and preview.** *Cost:* the undo result has to be in the event, not computed in the browser. A shared test file keeps both languages equal.

**D21. Tailwind with own components.** Known from SpendWise, and small. *Cost:* long class lists. The look will be new, so it is not mistaken for SpendWise.

**D22. No Redux.** Nearly all state comes from the server, and TanStack Query holds it.

## Tools and delivery

**D23. The type generator lives in its own small package with TypeScript 5.** `openapi-typescript` 7.13 crashes with TypeScript 7 (tried on 25 December 2026). The app stays on 7. *Cost:* a second `package-lock.json`. Remove it when the generator supports 7.

**D24. FastAPI is pinned to an exact version.** It is still 0.x and had breaking releases in 2026. Other packages are held by `uv.lock`.

**D25. Direct Neon connection, small pool, connections checked before use.** One process does not need the pooler, and Neon closes connections when it sleeps. *Cost:* must be changed with many processes.

**D26. Operator in Chromium, Viewer in Firefox, in one test.** This is literally two browsers, and it checks a second engine. *Cost:* CI installs Firefox too.

## Milestone 1

**D27. The role is read from the database for each request.** Taking a role away works at once. *Cost:* one small query. *Rejected:* the role inside the token, where it would stay valid for up to two hours.

**D28. A row that already has the target's values is no conflict.** If a person's edit made the row equal to the target, there is nothing to choose. This makes D6 slightly narrower.

**D29. In a correction, a missing field and `null` both mean "leave it".** No editable field can be empty, so the two never need to differ. An unknown field is refused, so a typing mistake is noticed.

**D30. A run starts as paused until the agent exists.** The status rules are already enforced and tested. *Ended with milestone 2:* runs now start as running.

**D31. At most 100 runs a day, and runs are deleted after 24 hours, when the next one starts.** Anybody can use the demo's Operator accounts, so the database needs a limit. *Cost:* one visitor can use up the day for others. The recorded run still works then.

**D32. The token secret is made at start-up when none is set.** No default secret can end up in production. *Cost:* without a set secret, a restart signs everybody out. `render.yaml` lets Render generate one.

**D33. Argon2 with 19 MB and one lane.** The free server has 512 MB and a tenth of a CPU. This is a small setting, not the library's default. *Cost:* weaker than the default, which is acceptable for accounts whose password is public.

## Milestone 2

**D34. Resuming continues from the checkpoint and passes no answer to `interrupt()`.** The gate then runs again and reads the pause flag afresh, so Pause pressed right after Resume still stops the same tool. *Cost:* it is not the pattern shown in most LangGraph examples. *Rejected:* `Command(resume=...)`, which would carry on past the second pause.

**D35. The agent's memory is written only by finished steps.** A choice that was dropped, because a person changed the ledger meanwhile, leaves no trace in the conversation. *Cost:* the model may suggest the same thing twice.

**D36. Bad calls and refusals are recorded as steps without changes.** The timeline shows everything the agent tried. *Cost:* they count towards the step limit.

**D37. The step limit is 60 and counts rewound steps.** Otherwise rewinding again and again could spend the whole day's quota on one run. *Cost:* a run rewound many times ends early, with a message saying so.

**D38. When a missing checkpoint makes a rewind impossible to follow, the memory is completed from the log.** Found while reading the code again after all tests had passed: a crash at one exact moment, followed by a rewind to that step, left a run that could never resume. A test now covers it.

**D39. `QUOTA_EXHAUSTED` is remembered until midnight Pacific time,** when Google says daily limits reset. New runs are refused at once instead of failing on their first request. *Cost:* a restart forgets it, and then one run pauses to find out again.

**D40. Checkpoints use their own small connection pool.** LangGraph needs each statement saved by itself, the ledger needs transactions. Loading a checkpoint may only create plain values, never other Python objects.

**D41. Tests and the eval use a stand-in: written rules that answer in the model's format.** It makes the agent testable for free and in seconds. *Cost:* it proves that our code works, and says nothing about how well an AI does. Its score is never published.

**D42. The eval gate is skipped, with a warning, until a real model has been recorded once.** *Ended on 25 December 2026:* a real run is recorded and the gate always runs. *Rejected:* recording the stand-in to have a green gate, which would look like a measured AI. *Rejected:* a gate that fails until then, which would teach everybody to ignore a red build.

## Milestone 3

**D43. The first real score was bad, and it changed the agent.** On 25 December 2026, `gemini-3.5-flash-lite` fixed 4 of 12 errors and made 3 wrong edits. It stopped after the first mistake of a list, skipped sums, and mixed up the days when it swapped dates. Three changes: the prompt says to finish each list, the tool does the sum, and a correction answers with the whole row. Brief thinking was switched on. The changes were tried on another ledger (seed 101), then checked on seed 102 and on the demo ledger: 12 of 12 and no wrong edits on each. *Limits:* one run each, and the first failure was seen on the demo ledger, so that one is not a perfectly blind test. The four changes were made together, so nobody knows how much each one helped.

**D44. Code does the sums, the model decides.** `find_suspects` gives the sum next to the balance. *Cost:* balance errors became easy, so the eval says less about them.

**D45. Hidden thinking counts as output.** Gemini leaves it out of `completion_tokens`, but it is in the total and is paid for. Without this, the cost per run was reported too low.

**D46. Evals, demos and browser tests each use their own database.** A starting API pauses every run it finds (D14). It did that to an eval that shared its database. *Rejected:* a lock or a heartbeat, which only matters with several servers.

**D47. The server repairs the order for each reader.** It does not promise the order of announcements, only of the log. *Cost:* a small read when two writers are close together. *Rejected:* announcing while the lock is held, where one slow step would block every writer.

**D48. A slow browser is dropped, not waited for.** It comes back and catches up from the log. *Cost:* a short "Reconnecting" for that person.

**D49. The WebSocket messages are described as a webhook in the OpenAPI file.** OpenAPI cannot describe WebSockets. This way the browser's types are still generated. *Cost:* the word "webhook" is not quite true, and a comment says so.

**D50. No router.** The page has one parameter, `?run=`. *Cost:* a second kind of page would need one.

**D51. Nothing is chosen in advance in the conflict dialog.** Either choice loses something, so a person has to pick. *Cost:* one more click for each loan.

**D52. The run stores the name of its model, and the screen shows it.** `make demo` works without a key, and a scripted agent must never look like an AI.

## Milestone 4

**D53. The first screen is the product playing saved events.** It uses the same reducer, timeline and table as a live room, so a visitor can open any step and look at the ledger there. *Cost:* the ledger of 2,000 loans has to be loaded, about 70 kB compressed. *Rejected:* a video, which nobody can touch, and a second small demo, which would drift away from the real thing.

**D54. A script plays the people in the recording, and the label says so.** The agent's part is not scripted. *Rejected:* recording it by hand, which nobody could repeat after a change.

**D55. The recording showed a mistake of the agent, and that was fixed.** Asha's correction arrived while the agent was about to correct LN-1169. The agent was told about her edit but not that its own step had been dropped, so it forgot that loan. Only the rewind brought it back. Now it hears which call was not run. In the next recording it corrected LN-1169 right after the pause. *Limits:* seen once before and once after. The eval gate only covers runs without people.

**D56. The page does not wake the server until somebody presses "Run live".** *Why:* RewindRoom shares its free server hours with FaultNote. *Cost:* the first live visitor waits about a minute.

**D57. One question wakes the server, and everything else waits for its answer.** Signing in and starting a run share one repeated request to `/healthz`. So visitors can choose an account at once and are signed in when the server is up. *Rejected:* repeating the start of a run itself, which could start two.

**D58. Without quota, the page goes back to the recording and starts it again.** In a live room that runs out in the middle, a button leads there, because the room itself is still worth looking at.

**D59. Playback can be stopped.** Things that move by themselves for more than five seconds need a way to stop them (WCAG 2.2.2). The button says "Stop playback", because "Pause" already means the agent.

**D60. Two measurements with their limits written in the result file.** The delay between two browsers is measured on one computer, so both use the same clock. *Rejected:* comparing the server's time with the browser's time across machines, where the clocks differ by more than the result.

## Launch

**D61. The name stays RewindRoom.** It says what the product does. *Known:* a clip channel uses rewindroom.app, and Rubrik sells a product called Agent Rewind. *Limit:* this was a web search, not a trademark check.

**D62. Local work stays on Docker, and Neon's address has its own name.** `neon deploy` writes `DATABASE_URL` into `.env`, but the app only reads `REWINDROOM_DATABASE_URL`. So a local test or eval can never reach the live database by accident. *Cost:* one extra command, `make api-neon`.

**D63. Tests on Neon use a temporary branch.** A branch is a copy that costs nothing until it changes and is deleted afterwards, so the live database stays clean.

**D64. The live site has its own test command, started by hand.** `make e2e-live` runs the browser tests against the real page, API and model. It is not in CI, because each start uses two of the day's five live runs and depends on a free model's limits.

**D65. The page works out by itself that the model is slow.** One live step took 44 seconds, and the page only said that the agent was at work. Now it says it is waiting for the AI model when the room is connected, the run is going and no step has arrived for 6 seconds. A normal step takes about 2. *Rejected:* a "waiting" event from the server. It would put something in the event log that did not change the ledger. *Cost:* the page infers the reason, it does not know it.

## Version 2: MCP server

**D66. The MCP server lives inside the API.** Its writes go through the same ledger service and the same room hub, so they appear live and obey the same lock. *Rejected:* a separate program that calls the API. It would be one more thing to host and sign in to. *Cost:* the API now depends on the MCP SDK.

**D67. What an AI tool writes counts as an edit of its person.** The event is `corrected`, in that person's name, marked "Through an AI tool (MCP)" and with the reason. *Why:* somebody has to answer for a change, and the role is that person's. *Rejected:* recording it as a step of the agent. The agent's memory after a rewind is found through its steps, and a foreign one would break that. *Cost:* the room's agent treats these loans as settled by a person, although an AI chose the value.

**D68. Every write must name the version it has read.** The room's agent does not need this, because its tool call reads and writes in one go. An outside AI may think for minutes between the two. *Cost:* one more argument that a model can get wrong. Then it is refused, not applied.

**D69. The page's token, not OAuth.** MCP describes a full OAuth sign-in. The demo accounts and their passwords are public, so it would protect nothing here. *Cost:* clients that only support OAuth cannot connect, and a token has to be renewed after two hours. For real accounts this would have to change.

**D70. A merge checks its target under the lock.** While testing two AI tools at once, one merged loan A into B and the other B into A at the same moment. Both succeeded and both loans were closed, so the debt was gone. The rule was only checked before the lock. Now the ledger itself refuses to merge into a closed loan, for the room's agent too, and a test sends both merges together.

**D71. The limit on calls is kept in memory.** 120 a minute for each person. *Why:* the specification asks for one, and there is only one process. *Cost:* a restart forgets the count, and visitors who share a demo account share its limit.
