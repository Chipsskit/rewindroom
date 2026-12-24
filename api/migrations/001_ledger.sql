CREATE TABLE users (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email         text NOT NULL UNIQUE,
    name          text NOT NULL,
    role          text NOT NULL CHECK (role IN ('operator', 'viewer')),
    password_hash text NOT NULL
);

-- One run is one room, with its own copy of the ledger.
CREATE TABLE runs (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_by    uuid NOT NULL REFERENCES users (id),
    status        text NOT NULL CHECK (status IN ('running', 'paused', 'finished')),
    -- The newest event's number. Writers lock this row, so numbers have no gaps and follow commit order.
    head_seq      int NOT NULL DEFAULT 0,
    -- The agent step whose memory fits the ledger as it is now. Null: the agent has done nothing yet.
    agent_step_id uuid,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX runs_created_at ON runs (created_at);

-- What happened. Rows are only ever added.
CREATE TABLE events (
    run_id        uuid NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    seq           int NOT NULL CHECK (seq > 0),
    type          text NOT NULL CHECK (type IN ('run_started', 'step_finished', 'corrected', 'rewound')),
    actor_id      uuid REFERENCES users (id), -- null: the agent
    step_id       uuid,
    agent_step_id uuid,
    payload       jsonb NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, seq),
    -- An agent step that runs again after a crash cannot be recorded twice.
    UNIQUE (run_id, step_id),
    CHECK ((type = 'step_finished') = (step_id IS NOT NULL))
);

-- The ledger as it is now. It can be rebuilt from the seed and the events.
CREATE TABLE ledger_rows (
    run_id     uuid NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    loan_id    text NOT NULL,
    loan       jsonb NOT NULL,
    -- Goes up on every change, also on a rewind. So an old version number never becomes valid again.
    version    int NOT NULL DEFAULT 1,
    -- The newest person's edit that this row still contains. A rewind restores it with the row.
    person_seq int,
    PRIMARY KEY (run_id, loan_id)
);
