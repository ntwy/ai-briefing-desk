CREATE TABLE feed_index(source_id INTEGER NOT NULL REFERENCES sources, uid TEXT NOT NULL, status INTEGER NOT NULL,
                         PRIMARY KEY(source_id,uid)) WITHOUT ROWID;
CREATE TABLE service_requests(id INTEGER PRIMARY KEY,type TEXT NOT NULL,source_id INTEGER REFERENCES sources,created TEXT NOT NULL,
                              status TEXT NOT NULL DEFAULT '排队中',finished TEXT);
CREATE UNIQUE INDEX unique_request ON service_requests(type,coalesce(source_id,0)) WHERE status='排队中';
