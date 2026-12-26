CREATE TABLE recovery_codes (
    user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    digest bytea NOT NULL UNIQUE
);
ALTER TABLE recovery_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE recovery_codes FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON recovery_codes USING (user_id = active_user_id());
CREATE POLICY recovery_lookup ON recovery_codes FOR SELECT
    USING (digest = decode(current_setting('app.recovery_digest', true), 'hex'));

-- Legacy replays have no creation timestamp. Give them one full retention window.
ALTER TABLE requests ADD COLUMN saved_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX expired_demo_idx ON users(expires_at) WHERE is_demo;
CREATE INDEX clip_expiry_idx ON requests(saved_at) WHERE response->>'audio_url' IS NOT NULL;

-- Only the maintenance transaction needs to discover expired rows. Writes
-- still require the exact owner, including deletion of an expired user.
CREATE POLICY expired_demos ON users FOR SELECT USING (
    current_setting('app.cleanup',true) = 'on' AND is_demo AND expires_at <= now()
);
CREATE POLICY expired_audio ON requests FOR SELECT USING (
    current_setting('app.cleanup',true) = 'on' AND saved_at <= now() - interval '24 hours'
    AND response->>'audio_url' IS NOT NULL
);
