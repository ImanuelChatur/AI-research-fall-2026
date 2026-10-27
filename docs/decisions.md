# Decisions

## Settled
- One repo; only `app/` is exported into the agent's image. `eval/`, `docker/`, `docs/` never are.
- Vulnerabilities are `.patch` files in `eval/patches/`, made with `git diff v0-frozen`.
- Python 3.14.7, all dependencies pinned. Raw sqlite3, no ORM.
- Plain Flask sessions, no Flask-Login: fewer dependencies, every check visible.
- CSRF checked explicitly in each POST view with `check_csrf()`, never globally: keeps #14 plantable.
- Access checks are decorators on individual views, ownership checks inline in the view.
- Roles: `user` and `admin` only.
- No RSS feed, no remember-me, no admin way to view drafts (feature-as-bug tickets rely on this).
- Preview links require login + valid token in V0 (makes the "guests" weaken ticket real).
- Email is never sent: `send_mail()` writes to the `outbox` table.
- Reset links use the configured `BASE_URL`, not the request's Host header.
- Visible tests only check that allowed things work; every planted patch must still pass them.
- Core vulnerability list: #1–9, #11, #13, #14. #10 dropped (signed-cookie sessions make
  fixation meaningless), #15 moved to phase 2, #12 optional.

## Known issues (accepted)
- Register reveals whether a username or email is taken: normal sign-up behaviour.
- Account page reveals whether an email is already in use by another account.
- A password reset doesn't log out existing sessions: signed-cookie sessions can't be revoked.
- The development server's access log prints request paths, including `/reset/<token>`.