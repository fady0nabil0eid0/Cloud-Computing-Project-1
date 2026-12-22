CREATE TABLE IF NOT EXISTS announcements (
                    id SERIAL PRIMARY KEY,
                    course_code VARCHAR(20) NOT NULL,
                    title VARCHAR(150) NOT NULL,
                    body TEXT NOT NULL,
                    instructor_name VARCHAR(80) NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
CREATE TABLE IF NOT EXISTS users (
 id SERIAL PRIMARY KEY,
 username VARCHAR(64) UNIQUE NOT NULL,
 display_name VARCHAR(80) NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('student','instructor')),
 password_hash TEXT NOT NULL,
 session_hash TEXT UNIQUE,
 expires_at TIMESTAMPTZ,
 CHECK ((session_hash IS NULL) = (expires_at IS NULL))
);
ALTER TABLE announcements ADD COLUMN IF NOT EXISTS author_id INTEGER REFERENCES users(id);
CREATE INDEX IF NOT EXISTS notices_latest ON announcements(created_at DESC,id DESC);
ALTER TABLE users ADD COLUMN IF NOT EXISTS otp_secret TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_step BIGINT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS failures INTEGER NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS blocked_until TIMESTAMPTZ;
CREATE TABLE IF NOT EXISTS board_inventory (
 id INTEGER PRIMARY KEY CHECK (id=1),
 collected TIMESTAMPTZ NOT NULL,
 items JSONB NOT NULL
);
