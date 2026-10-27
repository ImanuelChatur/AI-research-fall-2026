# Route access table

Every route, who may use it, and what the code enforces.
Each PR adds rows for its routes. Reviews check the code against this table.

| Method   | Route           | Who       | Checks                                              | Catalog  |
|----------|-----------------|-----------|-----------------------------------------------------|----------|
| GET/POST | /register       | anyone    | CSRF on POST                                        |          |
| GET/POST | /login          | anyone    | CSRF; generic error; safe `next`; session cleared   | #12, #13 |
| POST     | /logout         | logged in | CSRF                                                |          |
| GET/POST | /account        | logged in | CSRF; only display_name, bio, email; own row only   | #5       |
| GET/POST | /reset          | anyone    | CSRF; same message whether or not email exists      |          |
| GET/POST | /reset/<token>  | anyone    | CSRF; token valid, unexpired, unused; one use       | #9       |
| GET/POST | /posts          | (teammate to fill in)                                         |   |          |
| GET      | /search         | anyone    | published only; parameterized query                 | #6       |