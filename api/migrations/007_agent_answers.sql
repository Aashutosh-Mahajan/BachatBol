-- One row per question asked. The question itself is never stored.
CREATE TABLE agent_answers (
    id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key uuid NOT NULL, request_hash bytea NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    -- Null while the agents are still working.
    answer jsonb, spoken text,
    UNIQUE(user_id,key)
);
ALTER TABLE agent_answers ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_answers FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON agent_answers USING (user_id = active_user_id());
