-- Public news metadata is shared; saved/dismissed choices and voice belong to an owner.
-- topic_discovery (0005) is no longer used. It stays so an older release can still start.
CREATE TABLE radar_items (
    id text PRIMARY KEY CHECK (char_length(id) BETWEEN 8 AND 64),
    source_id text NOT NULL,
    channel text NOT NULL CHECK (channel IN ('official','research','news','community','social','code','fixture')),
    url text NOT NULL CHECK (char_length(url) BETWEEN 1 AND 2048),
    title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 300),
    summary text NOT NULL DEFAULT '' CHECK (char_length(summary) <= 1000),
    publisher text NOT NULL CHECK (char_length(publisher) BETWEEN 1 AND 120),
    authority smallint NOT NULL CHECK (authority BETWEEN 0 AND 5),
    engagement integer NOT NULL DEFAULT 0 CHECK (engagement >= 0),
    discussion_url text CHECK (char_length(discussion_url) <= 2048),
    published_at timestamptz,
    first_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    last_seen_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX radar_items_recent ON radar_items((COALESCE(published_at,first_seen_at)) DESC);
CREATE TABLE radar_sources (
    source_id text PRIMARY KEY,
    etag text,
    last_modified text,
    next_due_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    last_checked_at timestamptz,
    last_ok_at timestamptz,
    failures integer NOT NULL DEFAULT 0 CHECK (failures >= 0),
    last_error text
);
CREATE TABLE radar_usage (
    day date PRIMARY KEY,
    searches integer NOT NULL DEFAULT 0 CHECK (searches >= 0)
);
CREATE TABLE radar_choices (
    owner_id text NOT NULL,
    item_id text NOT NULL REFERENCES radar_items(id) ON DELETE CASCADE,
    choice text NOT NULL CHECK (choice IN ('saved','dismissed')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (owner_id,item_id)
);
CREATE TABLE radar_visits (
    owner_id text PRIMARY KEY,
    seen_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE author_profiles (
    owner_id text PRIMARY KEY,
    profile jsonb NOT NULL CHECK (jsonb_typeof(profile)='object'),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
