-- A spoken call with the coach. Sarvam's agent reads this person's answers with a short-lived pass.
-- Only a one-way code of the pass is stored. `facts` are the exact sentences given to the agent.
CREATE TABLE calls (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    pass_hash bytea NOT NULL UNIQUE,
    language text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    connected_at timestamptz, expires_at timestamptz, ended_at timestamptz,
    uses integer NOT NULL DEFAULT 0,
    facts jsonb NOT NULL DEFAULT '[]',
    reservation text NOT NULL, reserved_day text NOT NULL, reserved_paise integer NOT NULL
);
CREATE INDEX calls_user_idx ON calls(user_id);
CREATE INDEX calls_age_idx ON calls(created_at);
ALTER TABLE calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE calls FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON calls USING (user_id = active_user_id());
CREATE POLICY pass_lookup ON calls FOR SELECT
    USING (pass_hash = decode(current_setting('app.call_pass',true),'hex'));
CREATE POLICY expired_seen ON calls FOR SELECT
    USING (current_setting('app.cleanup',true) = 'on' AND created_at <= now() - interval '24 hours');
CREATE POLICY expired_gone ON calls FOR DELETE
    USING (current_setting('app.cleanup',true) = 'on' AND created_at <= now() - interval '24 hours');
