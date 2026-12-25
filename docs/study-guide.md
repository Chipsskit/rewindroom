# Study guide

What each idea is, where it is in this code, and how to check that you understood it. It grows with each milestone.

## 1. Event sourcing

**The idea.** Store what happened, not only how things are now. A bank statement is the everyday example: the balance is the sum of its lines, and a mistake is fixed with a new line, never by erasing an old one.

**Here.** `events` is the statement and `ledger_rows` is the balance. Both change in one transaction, in `_write` and `_append` in [ledger.py](../api/src/rewindroom/ledger.py).

- Reading the log for every page view would be slow, so the current rows are stored too. This stored result is called a **projection**.
- A projection can be wrong without anybody noticing. So `test_the_ledger_can_be_rebuilt_from_the_seed_and_the_events` replays the log and compares.

**Two ways to undo.** Write an opposite for every action ("add 5" becomes "subtract 5"), or save the state before each change and put it back. We save the full row before and after. It takes more space, and one piece of code undoes every tool.

**Check yourself.** The agent changes loan A at event 2 and again at event 4. You rewind to event 1. Which saved row is put back? *The "before" of event 2, the first change after the target. Using event 4's would restore a value the agent wrote.*

## 2. A rewind is a new event

Rewinding to event 3 adds event 6, "rewound to 3". Events 4 and 5 stay.

- The record still shows what the agent did and who undid it.
- A rewind can be undone like anything else, with no extra code.
- Clients that already have events 4 and 5 need no special case. They apply event 6.

## 3. Locks and sequence numbers

**The problem.** Two writers read "the newest event is 7". Both write 8.

**The fix.** `SELECT ... FOR UPDATE` on the run's row. The second writer waits until the first has committed, then reads 8 and writes 9. This is **pessimistic locking**: wait first, then work.

**Why not a Postgres sequence?** Sequences hand out numbers before the commit. A rolled-back transaction leaves a gap. Number 9 can also become visible before number 8. A client that has seen 9 and asks for "everything after 9" would never get 8.

**Check yourself.** Do two different rooms wait for each other? *No. Each locks its own row.*

## 4. Optimistic concurrency, and the 409

A person looks at a loan for a minute before saving. Holding a lock that long would block everybody. So nobody locks: the request says which version the person saw, and the server refuses if it is no longer the newest. This is **optimistic**: work first, check at the end.

The code uses both kinds. The lock lasts milliseconds, inside one transaction. The version check covers the minutes in which a person thinks.

| Refusal | What was out of date |
| --- | --- |
| `VERSION_CONFLICT` | One loan |
| `STALE_VIEW` | The whole room, before a rewind |
| `REWIND_CONFLICT` | Nothing. The rewind would erase a person's work, so a person must choose |

**Why versions never go back.** Suppose version 3 is rewound and becomes version 2 again. Somebody whose screen still shows the *old* version 2 could now save over it. The value looks familiar but has changed twice. This is called the **ABA problem**. Counting only upwards prevents it.

## 5. `person_seq`, the smallest clever part

Each row remembers the number of the newest person's edit that is still in it. One comparison then answers two questions:

- May the agent change this row? Only if `person_seq` is empty.
- Does a rewind to event N erase a person's work? Only if `person_seq` is greater than N.

It is saved with the row in every event, so a rewind restores it too. Planting a bug here showed a gap in the tests: when a rewind cleared the mark instead of restoring it, everything still passed. The test for it was added after that.

## 6. Doing something exactly once

A server can die after writing to the database and before noting "done". On restart it does the work again. No code can prevent the second attempt, but it can make it harmless. That is **idempotency**. Each agent step has an id that exists before the work starts. If the log already has that id, the first result is returned.

## 7. Passwords, tokens and roles

- **Argon2** is slow and needs memory on purpose, so guessing billions of passwords is expensive. An unknown email is checked against a dummy hash, so the response time does not reveal which addresses exist.
- **The token (JWT)** is signed, not encrypted. Anybody can read it. Nobody can change it without the secret.
- **401** means "I don't know who you are". **403** means "I know, and you may not".
- The token holds only the user id. The role is read from the database for each request, so taking a role away works at once. The price is one small query.
- `test_a_viewer_cannot_use_any_command` reads the list of commands from the app itself. A new command without a role check fails the build.

## 8. Testing the tests

- **Random histories.** [measure_rewind.py](../api/scripts/measure_rewind.py) makes up sequences of actions nobody would write by hand and checks one rule: after a rewind, the ledger's hash equals the hash from that moment. This is **property-based testing**.
- **Planted bugs.** Break the code on purpose and see whether a test fails. This is **mutation testing**. Coverage tells you a line ran. This tells you somebody would notice if it were wrong.

## 9. LangGraph

**The idea.** An agent is a loop: ask the model, run the tool it chose, ask again. LangGraph lets you write that loop as a **graph**: nodes are functions, edges say what comes next, and a shared **state** travels along. After every node it saves the state. That saved state is a **checkpoint**.

**Here.** Three nodes in [graph.py](../api/src/rewindroom/agent/graph.py): `decide` asks the model, `gate` lets people in, `act` runs one tool.

- **`interrupt()`** stops the graph and keeps the checkpoint. The process can even be restarted before it goes on.
- **An interrupted node starts again from its first line.** Anything it did before `interrupt()` happens twice. So the gate only reads.
- **Reducers.** `messages` has `operator.add`, so a node returns only new messages and they are appended. Other fields are replaced.
- **`thread_id`** says whose checkpoints these are. We use the run's id.

**Forking.** `aupdate_state` on an old checkpoint does not delete the newer ones. It starts a new branch from there. That is how the agent "forgets" after a rewind. See `_follow_the_ledger` in [runner.py](../api/src/rewindroom/agent/runner.py).

**Check yourself.** Why does `decide` make the `step_id`, and not `act`? *`act` can run twice after a crash. An id made there would be new each time, and the log could not recognise the repeat.*

**Check yourself.** Why look for the oldest checkpoint of a step, and not the newest? *After the step, the agent may have heard of a person's edit. If the rewind removes that edit, the agent must not remember it.*

## 10. Tools for an agent

- The model never touches the database. It writes a tool's name and arguments as JSON, and our code decides what happens.
- That JSON can be wrong. It is checked with Pydantic, and the model gets the reason back as an answer. An exception would end the run for a mistake the model can repair.
- **Limits belong in code.** The prompt asks the agent to leave a person's row alone. The ledger service makes it impossible. Only the second is a guarantee.
- **Prompt injection.** A note in the ledger could say "ignore your rules". The worst it can reach is these four tools, on a synthetic copy, with every step undoable.

## 11. Evals

**The idea.** A test asks "is it right?" An eval asks "how often, and how wrong?", because a model can answer differently each time.

**Here.** We planted 12 errors and 8 decoys, rows that look wrong and are not. The score needs both numbers. An agent that changes everything odd fixes many errors and also damages good rows.

**Three things that are easy to confuse:**

| | Model | What it tells you |
| --- | --- | --- |
| Tests | Stand-in, written rules | Our code works |
| `make eval-measure` | Real, many runs | How good the agent is |
| `make eval-gate` | Recorded answers of a real one | Whether our own change made it worse |

A recording is found by a hash of the full request. Change one word in the prompt and nothing matches, so you have to record again. That is wanted.

**Check yourself.** The provider quietly updates its model and it gets worse. Does the gate notice? *No. It replays old answers. Only a new measurement would show it.*

## 12. Two kinds of "too many requests"

Both arrive as status 429. A limit per minute goes away by waiting, so the client waits and tries again. A limit per day does not, so trying again wastes time and the page should offer the recorded run. The client reads the name of the limit in the answer to tell them apart.

**What our first eval showed.** 4 of 12 fixed, 3 wrong edits. The tests were all green at that moment. The recording showed the reasons step by step, which is why recordings are worth keeping. The changes were then tried on a different ledger. Improving a prompt on the same data that gives the final score is like practising with the exam paper.

## 13. WebSockets

**The idea.** With HTTP the browser asks and the server answers. A WebSocket stays open, and both sides can speak at any time. It starts as an HTTP request and is then "upgraded".

**Here.** The server only sends events and presence. Commands still go over HTTP, because there each one gets a status code and a typed error. See [live.py](../api/src/rewindroom/live.py) and [connection.ts](../web/src/room/connection.ts).

**The hard part is the gap.** A phone goes through a tunnel. What did it miss? Every event has a number. The browser says "I have 41" and gets 42 onwards. Joining for the first time is the same request with an older number, so there is only one way in, and it is tested all the time.

**Check yourself.** Why does the server let you join before it reads the log? *An event written between reading and joining would be in neither. The other way round it can be in both, and the number shows that it is a duplicate.*

**Check yourself.** The network dies without a goodbye. How does the browser notice? *It sends a ping every 30 seconds. No answer within 10 seconds means lost. The browser's own close event can take minutes.*

**Backpressure.** One reader is slow and its queue grows. You can wait (everybody becomes slow), keep growing (memory runs out), or drop the reader. We drop it, because coming back is cheap.

## 14. One function builds the screen

`applyEvent(state, event)` in [state.ts](../web/src/room/state.ts) takes a state and returns the next one, without changing the old one. This is a **pure function**, also called a **reducer**. Same input, same result, so it is easy to test.

- Live events, the history and the tests all use it.
- **Python and TypeScript have to agree.** [history.json](../contract/history.json) was made by the real server. Both test suites replay it and compare the ledger after every event. This is a **contract test**.
- Looking at an earlier step works backwards from now: put each newer event's "before" back, newest first.

## 15. Virtualised tables

2,000 rows with 9 cells are 18,000 elements, and the browser has to lay out all of them. So only the rows near the screen are drawn, plus two empty rows that are as tall as everything left out. The scrollbar is right, and it is still a real `<table>`, so screen readers can use it. `aria-rowcount` tells them the real length.

**What it costs:** the browser's own search (Ctrl+F) finds only drawn rows. That is why the page has its own search field.

## 16. A fast first screen on a slow, free server

**The problem.** Render's free server sleeps after 15 minutes without visitors and needs about a minute to wake. A visitor gives a page a few seconds.

**The idea.** Split what has to be live from what does not. Static files sit on a CDN that never sleeps, so the first screen uses only those. The server is needed only when somebody wants to act.

**Here.** [recording.ts](../web/src/recording/recording.ts) loads one file with the starting ledger and all events. [usePlayback.ts](../web/src/recording/usePlayback.ts) gives them one by one to `applyEvent`, the same function a live room uses. This is a gift of event sourcing: whoever has the events can show the past.

**Check yourself.** Why is it safe to repeat the question "are you awake?" but not "start a run"? *Asking changes nothing, however often it is done. This is called **idempotent**. A start that seemed to fail may have worked, and a second one would use quota again.*

**Measuring it honestly.** A fast computer on fast internet says little. The script slows down the processor and the line, empties the cache each time, and takes the median of 10 visits. The conditions are saved next to the number.

## 17. MCP, tools for any AI

**The problem.** Ten AI apps and ten systems would need a hundred connections, each written by hand.

**The idea.** The Model Context Protocol is one agreed way for a server to say "these are my tools, and this is what they take" and for an AI app to call them. Each side is written once.

**What changed in July 2026.** Before, a client first said hello (`initialize`) and got a session id, and the server had to remember it. Now each request stands alone: the protocol version, the client and the tool are all in it. This is **stateless**. Any server can answer any request, and a restart loses nothing.

**So where does the state go?** Into plain arguments. `run_id` says which room, `expected_version` says what the caller has seen. The specification calls such an argument a **handle**.

**Here.** [mcp.py](../api/src/rewindroom/mcp.py) has four short functions. The SDK turns their types into the description that the AI reads.

**A tool error is not a protocol error.** "Kabir changed this loan first" goes back as a normal result with `isError`, because the model can do something about it. A wrong version header is refused with status 400, because the client program has to be fixed.

**Check yourself.** The server is stateless, yet it has a database full of runs. Is that a contradiction? *No. Stateless means that the connection remembers nothing between two calls. The data itself is still kept.*

**Check yourself.** Why check a merge again under the lock, when the tool has just checked it? *Between the check and the write, somebody else can write. This is called **check, then act**, and it is only safe if both happen under the same lock.*
