ALTER TABLE runs ADD COLUMN pause_requested boolean NOT NULL DEFAULT false;

ALTER TABLE events DROP CONSTRAINT events_type_check;
ALTER TABLE events ADD CONSTRAINT events_type_check CHECK (type IN (
    'run_started', 'step_finished', 'corrected', 'rewound',
    'pause_requested', 'paused', 'resumed', 'run_finished'
));
