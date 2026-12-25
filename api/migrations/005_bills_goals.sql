-- Column defaults reach existing rows, where an UPDATE would be stopped by row level security.
ALTER TABLE bills
    ADD COLUMN name text NOT NULL DEFAULT 'Bill',
    ADD COLUMN repeats text NOT NULL DEFAULT 'once' CHECK (repeats IN ('once','monthly')),
    -- The day a monthly bill started on, so 28 February is followed by 31 March.
    ADD COLUMN anchor_day integer CHECK (anchor_day BETWEEN 1 AND 31),
    -- Next month's bill has been added, so paying this one again must not add another.
    ADD COLUMN next_added boolean NOT NULL DEFAULT false,
    ADD COLUMN version integer NOT NULL DEFAULT 1;
-- Payments live in accounts.ledger_snapshot, not in the transactions table.
ALTER TABLE bills DROP CONSTRAINT bills_user_id_paid_transaction_id_fkey;
CREATE UNIQUE INDEX one_bill_per_payment ON bills(user_id,paid_transaction_id);
ALTER TABLE goals
    ADD COLUMN name text NOT NULL DEFAULT 'Goal',
    ADD COLUMN saved_paise bigint NOT NULL DEFAULT 0 CHECK (saved_paise >= 0),
    ADD COLUMN version integer NOT NULL DEFAULT 1;
