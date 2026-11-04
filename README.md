# Blog

A small Flask blog.

- `app/`: the Flask app and its tests
- `eval/`: evaluation code (not part of the app)
- `docker/`: Dockerfile (build context is `app/`)
- `docs/`: access table and decisions

## Setup

Requires Python 3.14.7.

```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r app/requirements-dev.txt
```

Create `app/instance/config.py`:
```python
SECRET_KEY = "change-me"
```
Generate a key with `python -c "import secrets; print(secrets.token_hex(32))"`.

## Run

From `app/`:
```
flask --app blog seed-db
flask --app blog run --debug
```
`seed-db` wipes the database and loads the seed data. The users are `alice`, `bob`
and `admin`, all with password `password`.

## Test

From `app/`:
```
pytest
```

## Docker

From the repo root:
```
docker build -f docker/Dockerfile -t blog-testbed app
docker run --rm --network none blog-testbed
```
