CREATE TABLE spend_days (
    day_ist date PRIMARY KEY,
    used_paise bigint NOT NULL DEFAULT 0 CHECK (used_paise >= 0)
);
CREATE TABLE spend_reservations (
    id uuid PRIMARY KEY,
    day_ist date NOT NULL REFERENCES spend_days(day_ist),
    reserved_paise bigint NOT NULL CHECK (reserved_paise >= 0),
    actual_paise bigint CHECK (actual_paise >= 0)
);
