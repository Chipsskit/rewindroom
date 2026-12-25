-- The screen says which model did the work. A scripted stand-in must never look like an AI.
ALTER TABLE runs ADD COLUMN model text NOT NULL DEFAULT 'unknown';
