ALTER TABLE accounts ADD COLUMN next_income_paise bigint CHECK (next_income_paise > 0);
ALTER TABLE transactions ADD COLUMN account_last4 text;
ALTER TABLE captures ADD COLUMN parsed jsonb;
ALTER TABLE drafts ADD COLUMN missing jsonb NOT NULL DEFAULT '[]',
    ADD COLUMN possible_duplicate_of uuid,
    ADD FOREIGN KEY(user_id,possible_duplicate_of) REFERENCES transactions(user_id,id);
