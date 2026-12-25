CREATE TABLE users (
    id uuid PRIMARY KEY, is_demo boolean NOT NULL, expires_at timestamptz,
    locale text NOT NULL DEFAULT 'en-IN',
    CHECK (NOT is_demo OR expires_at IS NOT NULL)
);
CREATE TABLE sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    token_hash bytea NOT NULL UNIQUE, expires_at timestamptz NOT NULL, revoked_at timestamptz
);
CREATE TABLE accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    account_last4 text, balance_paise bigint, as_of timestamptz, next_income_date date,
    income_confirmed boolean NOT NULL DEFAULT false, buffer_paise bigint NOT NULL DEFAULT 0 CHECK (buffer_paise >= 0),
    daily_essentials_paise bigint CHECK (daily_essentials_paise >= 0),
    ledger_version bigint NOT NULL DEFAULT 0
);
CREATE TABLE requests (
    user_id uuid NOT NULL, key uuid NOT NULL, request_hash bytea NOT NULL,
    status_code integer, response jsonb, PRIMARY KEY(user_id,key)
);
CREATE TABLE captures (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    idempotency_key uuid NOT NULL, fingerprint text, result jsonb,
    UNIQUE(user_id,idempotency_key),
    FOREIGN KEY(user_id,idempotency_key) REFERENCES requests(user_id,key)
);
CREATE INDEX capture_repeat ON captures(user_id,fingerprint);
CREATE TABLE transactions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    account_id uuid NOT NULL, amount_paise bigint NOT NULL CHECK (amount_paise BETWEEN 1 AND 9007199254740991),
    txn_type text NOT NULL, category text, direction text NOT NULL CHECK (direction IN ('credit','debit')),
    status text NOT NULL, merchant text, ref_id text, event_time timestamptz NOT NULL,
    version integer NOT NULL DEFAULT 1, voided_at timestamptz, essential boolean NOT NULL DEFAULT false,
    linked_transaction_id uuid
);
CREATE INDEX payment_refs ON transactions(user_id,account_id,ref_id);
CREATE INDEX payment_times ON transactions(user_id,account_id,event_time);
CREATE TABLE evidence (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    capture_id uuid NOT NULL, row_no integer NOT NULL DEFAULT 0, transaction_id uuid NOT NULL,
    source text NOT NULL, source_app text, ref_id text, event_time timestamptz NOT NULL,
    confidence numeric CHECK (confidence BETWEEN 0 AND 1), UNIQUE(user_id,capture_id,row_no)
);
CREATE TABLE drafts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    capture_id uuid NOT NULL, proposed jsonb NOT NULL, reason text NOT NULL,
    state text NOT NULL DEFAULT 'open' CHECK (state IN ('open','confirmed','rejected')),
    version integer NOT NULL DEFAULT 1
);
CREATE TABLE jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    capture_id uuid NOT NULL, provider_job_id text UNIQUE, state text NOT NULL,
    next_poll_at timestamptz, lease_until timestamptz
);
CREATE TABLE bills (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    amount_paise bigint NOT NULL CHECK (amount_paise > 0), due_date date NOT NULL,
    paid_at timestamptz, paid_transaction_id uuid, CHECK (paid_transaction_id IS NULL OR paid_at IS NOT NULL)
);
CREATE TABLE goals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    target_paise bigint CHECK (target_paise > 0), target_date date,
    allocation_per_cycle_paise bigint NOT NULL CHECK (allocation_per_cycle_paise >= 0)
);
CREATE TABLE merchant_rules (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    match_key text NOT NULL, category text NOT NULL, UNIQUE(user_id,match_key)
);
CREATE TABLE consents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    purpose text NOT NULL, policy_version text NOT NULL, language text NOT NULL,
    granted_at timestamptz NOT NULL, revoked_at timestamptz
);
CREATE TABLE audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    transaction_id uuid NOT NULL, version integer NOT NULL, before_json jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE verdicts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    ledger_version bigint NOT NULL, result jsonb NOT NULL
);
CREATE TABLE quota (
    scope text NOT NULL, bucket timestamptz NOT NULL, used bigint NOT NULL CHECK (used >= 0),
    PRIMARY KEY(scope,bucket)
);

-- Fail closed even for the schema owner. The app refuses superusers and BYPASSRLS roles.
CREATE FUNCTION active_user_id() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.user_id',true),'')::uuid $$;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['users','sessions','accounts','requests','captures','transactions',
        'evidence','drafts','jobs','bills','goals','merchant_rules','consents','audit','verdicts']
    LOOP
        IF t <> 'users' THEN
            EXECUTE format('ALTER TABLE %I ADD FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE',t);
            IF t <> 'requests' THEN
                EXECUTE format('ALTER TABLE %I ADD UNIQUE(user_id,id)',t);
            END IF;
        END IF;
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
        EXECUTE format('CREATE POLICY owner_only ON %I USING (%I = active_user_id())',
            t, CASE WHEN t='users' THEN 'id' ELSE 'user_id' END);
    END LOOP;
END $$;

CREATE POLICY token_lookup ON sessions FOR SELECT
    USING (token_hash = decode(current_setting('app.token_hash',true),'hex'));
ALTER TABLE transactions ADD FOREIGN KEY(user_id,account_id) REFERENCES accounts(user_id,id),
    ADD FOREIGN KEY(user_id,linked_transaction_id) REFERENCES transactions(user_id,id);
ALTER TABLE evidence ADD FOREIGN KEY(user_id,capture_id) REFERENCES captures(user_id,id),
    ADD FOREIGN KEY(user_id,transaction_id) REFERENCES transactions(user_id,id);
ALTER TABLE drafts ADD FOREIGN KEY(user_id,capture_id) REFERENCES captures(user_id,id);
ALTER TABLE jobs ADD FOREIGN KEY(user_id,capture_id) REFERENCES captures(user_id,id);
ALTER TABLE bills ADD FOREIGN KEY(user_id,paid_transaction_id) REFERENCES transactions(user_id,id);
ALTER TABLE audit ADD FOREIGN KEY(user_id,transaction_id) REFERENCES transactions(user_id,id);
