# Course Notice Board | Access and testing

From the extracted project root with Docker Desktop running, use PowerShell.

    docker compose -f stage2-containers/docker-compose.yml up -d --build
    docker exec -it noticeboard-web flask --app app create-user instructor teacher01 "Course Instructor"
    docker exec -it noticeboard-web flask --app app create-user student student01 "Student One"

Use a different password of at least 12 characters per person. Enter it twice at the hidden prompts. Give each owner their own setup key privately. In Google Authenticator or another TOTP app, add an account manually with the displayed key, time based, SHA-1, six digits, 30 seconds. Keep device time automatic. Never commit or screenshot real keys.

Open http://localhost:8080 and select the assigned role. Enter the username, password and current code. Repeat create-user with a unique username per person. There is no public registration. For VM use the same flask command in the app directory with the virtual environment and DB variables active. For Kubernetes rebuild and deploy the changed image on every replica, then run the flask command through kubectl exec -it deploy/noticeboard-app -- against one replica per account.

## Database

The application runs app/schema.sql on startup under a PostgreSQL transaction lock. Back up existing databases first and reuse the original database volume. A new empty database receives two sample announcements. The DB role needs migration privileges.

- users.id is the primary key. The unique username maps to one display name and role. password_hash stores a salted password hash. otp_secret is a sensitive plaintext TOTP seed. last_step prevents code reuse. failures and blocked_until implement temporary lockout.
- users.session_hash holds one hashed random session token. expires_at is a fixed 30-minute expiry. A row lock serializes competing logins across workers. Closing the browser does not sign out. Sign out explicitly or wait until expiry. Use a fresh code after signing out.
- announcements.author_id references users.id. Historic and seed rows keep their original instructor_name and a null author_id. New posts derive both fields from the authenticated instructor. All students see the same board.

## Automated login cases

    docker compose -f compose.test.yml up --build --exit-code-from tests
    docker compose -f compose.test.yml down

This uses a separate temporary PostgreSQL database. Tests truncate its tables. Never point the test suite at real data.

| Case | Expected |
| --- | --- |
| Invalid username, role, password or missing code | 401 |
| Five failed attempts then another attempt | 429 for five minutes |
| Anonymous or student posts directly | 403 |
| Instructor posts with a forged name | Account name appears and students can search |
| Missing CSRF or empty announcement | 403 or 400 respectively |
| Two simultaneous logins | One redirect and one 409 |
| Logout then replay code | Rejected until a fresh code |
| Expired session | Login page, new login accepted with fresh code |

Use TLS and protect the database and authenticator seeds. Lab use only.
