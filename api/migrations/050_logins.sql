CREATE TABLE logins (
    email text PRIMARY KEY,
    user_id uuid NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE
);
ALTER TABLE logins ENABLE ROW LEVEL SECURITY;
ALTER TABLE logins FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON logins USING (user_id = active_user_id());
CREATE POLICY login_lookup ON logins FOR SELECT
    USING (email = current_setting('app.login_email', true));
