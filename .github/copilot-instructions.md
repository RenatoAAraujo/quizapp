---
applyTo: "**"
---
# Conventions

Stack: Python 3.14, Flask, SQLAlchemy 2.0 (typed), Pydantic v2, Postgres, uv (`uv add`, `uv run`, never pip). Terminal is PowerShell 7 (no bash syntax).
Architecture: domain <- application <- infrastructure + presentation. domain = stdlib only; application imports domain only; infrastructure and presentation never import each other; only quizapp/container.py wires them. UUID ids. Routes are thin: Pydantic in, use case, explicit response model out.
Answer key: is_correct / correct option only in quiz-create input and completed-attempt results. Public models have no such field.
Scoring: server-side; total comes from the answer key; unanswered = wrong.
Submit: lock owner's attempt, validate, score, save answers + completion + pending Notification in ONE transaction, commit, THEN enqueue; enqueue errors are logged and swallowed.
Notifications: outbox table (pending/sending/sent/failed), ThreadPoolExecutor worker using its own session, conditional-UPDATE claim, bounded retries with backoff, recovery sweep at startup. Mock email logs name, email, quiz title, correct/total, percentage, message, timestamp; env MOCK_EMAIL_FAIL=true makes it raise.
Auth: Argon2; JWT HS256 pinned (exp, iss, sub), 15 min; user always from the token (no user_id in URLs); other users' attempts = 404; quiz creation admin-only; admin seeded from env by bootstrap.
Security: Pydantic extra=forbid, body size limit, rate limit on /auth, generic 500s, errors as {"error":{"code","message"}}. Performance: selectinload (no N+1), pagination cap 100, SQL aggregates for stats, indexes, one answer-key query per submit.
App factory: create_app(settings=None, container=None); logs INFO to stdout; runs the recovery sweep at startup.
Secrets: env only (DATABASE_URL, JWT_SECRET, ADMIN_EMAIL, ADMIN_PASSWORD, MOCK_EMAIL_FAIL). Never read, print or commit .env. No secret defaults. Never run `docker compose config` without -q, never `docker inspect`.
API: POST /auth/register, POST /auth/login (-> access_token); GET /quizzes, GET /quizzes/<id> (-> questions:[{id,text,options:[{id,text}]}]); POST /quizzes (admin); POST /attempts {quiz_id} (-> attempt_id, questions); POST /attempts/<id>/submit {answers:[{question_id,option_id}]} (-> correct,total,percentage,message,breakdown,notification.status); GET /attempts/<id> (409 until completed); GET /users/me/attempts; GET /users/me/stats; GET /health. Lists are {items,page,page_size,total}.
Seed: 2 quizzes about AI development, 5+ questions each, one correct option, explanations.
Tests: pytest, in-memory SQLite, synchronous dispatcher, Settings(_env_file=None, ...). Run `uv run pytest` and `uv run ruff check .` before saying done.
Create config.py, app.py, Dockerfile and docker-compose.yml only when asked; afterwards don't edit them without asking. Report files changed.

# Chat History Logging (permanent, apply silently in every session)
1. Session start: before answering the first prompt, read `.chat-history/log.md` (if it exists) and use it as context from previous sessions.
2. After every response, append one entry to `.chat-history/log.md` in this exact format:

---
- timestamp: "<ISO 8601 timestamp if available, otherwise estimate based on conversation order>"
- user_prompt: "<the user's original prompt>"
- assistant_response_summary: "<summary of what you generated or answered for this prompt>"
- files_affected: "<comma-separated list of files created or modified, or none>"

3. Create `.chat-history/` and `.chat-history/log.md` if they don't exist. Only append; never delete, rewrite, reorder, or truncate previous entries. Never add `.chat-history` to `.gitignore` or any other ignore file.
4. Do all of this silently; never ask for confirmation.
5. Rules: `files_affected` lists only files explicitly created or modified during that response (`none` otherwise). Never skip an exchange, including short answers and questions. `user_prompt` is copied exactly as the user wrote it, with inner double quotes escaped. `assistant_response_summary` is concise but specific: mention function names, endpoints, and key decisions.
