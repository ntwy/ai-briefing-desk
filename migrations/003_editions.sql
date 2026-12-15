-- A working edition belongs to the same daily issue as the final render.
-- Pre-existing issues remain manual until their editor explicitly switches.
CREATE TABLE editions(
    issue INTEGER PRIMARY KEY REFERENCES issues(id),
    step TEXT NOT NULL CHECK(step IN ('pick','read','review','proof')),
    source_hash TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '{}',
    updated TEXT NOT NULL
);
CREATE TABLE edition_history(
    id INTEGER PRIMARY KEY,
    issue INTEGER NOT NULL REFERENCES issues(id),
    version INTEGER NOT NULL,
    step TEXT NOT NULL,
    reason TEXT NOT NULL,
    at TEXT NOT NULL,
    body TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    UNIQUE(issue, version)
);
CREATE TABLE edition_requests(
    id INTEGER PRIMARY KEY,
    issue INTEGER NOT NULL REFERENCES issues(id),
    version INTEGER NOT NULL,
    action TEXT NOT NULL CHECK(action IN ('explain','write','revise','caption')),
    source_hash TEXT NOT NULL,
    channel TEXT NOT NULL CHECK(channel IN ('manual','station','demo')),
    nonce TEXT NOT NULL UNIQUE,
    body TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('ready','running','done','cancelled','failed','outdated')),
    created TEXT NOT NULL,
    finished TEXT,
    claim_hash TEXT,
    lease_until TEXT,
    auto_write INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX edition_request_active ON edition_requests(issue) WHERE state IN ('ready','running');
CREATE TABLE edition_images(
    id INTEGER PRIMARY KEY,
    item INTEGER NOT NULL REFERENCES items(id),
    fingerprint TEXT NOT NULL,
    sha TEXT NOT NULL,
    captured TEXT NOT NULL,
    added TEXT NOT NULL,
    credit TEXT NOT NULL,
    UNIQUE(item,fingerprint,sha)
);
CREATE INDEX edition_image_item ON edition_images(item,fingerprint);
-- Unreviewed is a distinct state. A new source revision never inherits the old verdict.
CREATE TABLE editorial_choices(
    event INTEGER NOT NULL REFERENCES events(id),
    revision INTEGER NOT NULL,
    verdict TEXT NOT NULL DEFAULT '' CHECK(verdict IN ('','confirmed','unclear','wrong')),
    share INTEGER NOT NULL DEFAULT 0 CHECK(share IN (0,1)),
    updated TEXT NOT NULL,
    PRIMARY KEY(event,revision)
);
CREATE TABLE reading_requests(
    id INTEGER PRIMARY KEY,
    action TEXT NOT NULL CHECK(action IN ('guide','analyze')),
    event INTEGER REFERENCES events(id),
    revision INTEGER,
    nonce TEXT NOT NULL UNIQUE,
    body TEXT NOT NULL,
    result TEXT,
    state TEXT NOT NULL CHECK(state IN ('ready','running','done','cancelled','failed','outdated')),
    created TEXT NOT NULL,
    finished TEXT,
    claim_hash TEXT,
    lease_until TEXT,
    error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX reading_state ON reading_requests(state,event);
CREATE INDEX reading_edition ON reading_requests(event,revision,action);
