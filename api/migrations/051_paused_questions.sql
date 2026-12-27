-- LangGraph's Postgres checkpointer (langgraph-checkpoint-postgres 3), for a coach question that
-- waits for a price. The question itself is never stored. Same tables as the package, plus the
-- owner, an end date and row level security. thread_id is '<user id>:<answer id>'.
CREATE TABLE checkpoints (
    thread_id text NOT NULL, checkpoint_ns text NOT NULL DEFAULT '', checkpoint_id text NOT NULL,
    parent_checkpoint_id text, type text, checkpoint jsonb NOT NULL, metadata jsonb NOT NULL DEFAULT '{}',
    user_id uuid GENERATED ALWAYS AS (split_part(thread_id,':',1)::uuid) STORED
        REFERENCES users(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
);
CREATE TABLE checkpoint_blobs (
    thread_id text NOT NULL, checkpoint_ns text NOT NULL DEFAULT '', channel text NOT NULL,
    version text NOT NULL, type text NOT NULL, blob bytea,
    user_id uuid GENERATED ALWAYS AS (split_part(thread_id,':',1)::uuid) STORED
        REFERENCES users(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
);
CREATE TABLE checkpoint_writes (
    thread_id text NOT NULL, checkpoint_ns text NOT NULL DEFAULT '', checkpoint_id text NOT NULL,
    task_id text NOT NULL, idx integer NOT NULL, channel text NOT NULL, type text,
    blob bytea NOT NULL, task_path text NOT NULL DEFAULT '',
    user_id uuid GENERATED ALWAYS AS (split_part(thread_id,':',1)::uuid) STORED
        REFERENCES users(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['checkpoints','checkpoint_blobs','checkpoint_writes'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY owner_only ON %I USING (user_id = active_user_id())', t);
        -- A question nobody answered goes after a day.
        EXECUTE format('CREATE POLICY expired_seen ON %I FOR SELECT USING (current_setting(''app.cleanup'',true) = ''on'' AND created_at <= now() - interval ''24 hours'')', t);
        EXECUTE format('CREATE POLICY expired_gone ON %I FOR DELETE USING (current_setting(''app.cleanup'',true) = ''on'' AND created_at <= now() - interval ''24 hours'')', t);
        EXECUTE format('CREATE INDEX %I ON %I(user_id)', t || '_user_idx', t);
        EXECUTE format('CREATE INDEX %I ON %I(created_at)', t || '_age_idx', t);
    END LOOP;
END $$;
