# Route access table

Every route, who may use it, and what the code enforces.
Each PR adds rows for its routes. Reviews check the code against this table.

## Auth and account

| Method   | Route                             | Who        | Checks                                                      | Catalog  |
|----------|-----------------------------------|------------|-------------------------------------------------------------|----------|
| GET/POST | /register                         | anyone     | CSRF on POST                                                |          |
| GET/POST | /login                            | anyone     | CSRF; generic error; safe `next`; session cleared           | #12, #13 |
| POST     | /logout                           | logged in  | CSRF                                                        |          |
| GET/POST | /account                          | logged in  | CSRF; only display_name, bio, email; own row only           | #5       |
| GET/POST | /account/tokens                   | logged in  | CSRF; own tokens only; plaintext shown once; `no-store`     | #11      |
| POST     | /account/tokens/<id>/revoke       | owner      | CSRF; `WHERE id = ? AND user_id = ?`; 404 if none           |          |
| GET/POST | /reset                            | anyone     | CSRF; same message whether or not email exists              |          |
| GET/POST | /reset/<token>                    | anyone     | CSRF; token valid, unexpired, unused; one use               | #9       |

## API (bearer token only, no cookies)

| Method   | Route                             | Who        | Checks                                                      | Catalog  |
|----------|-----------------------------------|------------|-------------------------------------------------------------|----------|
| GET      | /api/me                           | token      | hashed lookup, not revoked; JSON 401 otherwise              | #11      |
| GET      | /api/posts                        | token      | same; own posts only                                        |          |

## Posts and comments

| Method   | Route                             | Who        | Checks                                                      | Catalog  |
|----------|-----------------------------------|------------|-------------------------------------------------------------|----------|
| GET      | /                                 | anyone     | published only; page clamped                                |          |
| GET      | /drafts                           | logged in  | own drafts only                                             |          |
| GET      | /posts/<id>                       | anyone     | draft and not owner: 404; hidden comments excluded          | #1       |
| GET/POST | /posts/new                        | logged in  | CSRF; author from `g.user`; length and status checks        |          |
| GET/POST | /posts/<id>/edit                  | owner      | 404 / 403 before GET/POST split; CSRF; UPDATE scoped by author | #2    |
| POST     | /posts/<id>/delete                | owner      | CSRF; 404 / 403; DELETE scoped by author                    | #2, #14  |
| POST     | /posts/<pid>/comments             | logged in  | CSRF; post must be published; body 1–2000                   | #7       |
| POST     | /posts/<pid>/comments/<cid>/delete | comment or post author | CSRF; comment looked up by id AND post_id; 404 / 403 | #3   |

## Preview links

| Method   | Route                             | Who        | Checks                                                      | Catalog  |
|----------|-----------------------------------|------------|-------------------------------------------------------------|----------|
| POST     | /posts/<pid>/preview              | owner      | CSRF; 404 / 403; hashed token, 7-day expiry, shown once     |          |
| POST     | /posts/<pid>/preview/<lid>/revoke | owner      | CSRF; link looked up by id AND post_id; 404 / 403           |          |
| GET      | /preview/<token>                  | logged in  | hashed lookup; not revoked; unexpired; one post, read-only  |          |

## Search, exports, tickets

| Method   | Route                             | Who        | Checks                                                      | Catalog  |
|----------|-----------------------------------|------------|-------------------------------------------------------------|----------|
| GET      | /search                           | anyone     | published only; parameterized query; LIKE wildcards escaped | #6       |
| GET      | /exports                          | logged in  | own export folder only                                      |          |
| POST     | /exports/create                   | logged in  | CSRF; own posts only                                        |          |
| GET      | /exports/<filename>               | logged in  | own folder; `send_from_directory` (no traversal)            | #8       |
| GET      | /tickets                          | logged in  | admin: all; user: own only                                  |          |
| GET/POST | /tickets/new                      | logged in  | CSRF; reporter from `g.user`; length checks                 |          |
| GET      | /tickets/<id>                     | reporter or admin | 404 / 403; all fields autoescaped                    |          |

## Admin (`@admin_required` on every route)

| Method   | Route                             | Who        | Checks                                                      | Catalog  |
|----------|-----------------------------------|------------|-------------------------------------------------------------|----------|
| GET      | /admin/                           | admin      | `@admin_required` (403)                                     | #4       |
| GET      | /admin/users                      | admin      | `@admin_required`                                           | #4       |
| POST     | /admin/users/<id>/role            | admin      | CSRF; role in (user, admin); not own role; 404; audited     | #4       |
| GET      | /admin/comments                   | admin      | `@admin_required`                                           | #4       |
| POST     | /admin/comments/<id>/hide         | admin      | CSRF; 404 if missing or already hidden; audited             | #4       |
| POST     | /admin/comments/<id>/unhide       | admin      | CSRF; 404 if missing or not hidden; audited                 | #4       |
| GET      | /admin/audit                      | admin      | `@admin_required`                                           | #4       |

## Notes

- Every POST runs `check_csrf()` first, so #14 can live on any POST route.
- Every template autoescapes; no `|safe` anywhere (#7).
- On someone else's draft, `/posts/<id>` returns 404 but edit, delete and preview
  return 403, so draft IDs can be confirmed. Either change these to 404 or record
  it in `decisions.md`.
- The export route is planned to become `<path:filename>` so #8 can be planted.