import sqlite3
import click
from flask import current_app, g
from flask.cli import with_appcontext
from pathlib import Path

SEED_FILE = Path(__file__).resolve().parent.parent / "tests" / "data.sql"


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    with current_app.open_resource("schema.sql") as f:
        db.executescript(f.read().decode("utf8"))


@click.command("init-db")
@with_appcontext
def init_db_command():
    init_db()
    click.echo("Initialized the database.")


def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
    app.cli.add_command(seed_db_command)

def seed_db():
    init_db()
    get_db().executescript(SEED_FILE.read_text(encoding="utf8"))


@click.command("seed-db")
@click.confirmation_option(prompt="This deletes everything in the database. Continue?")
@with_appcontext
def seed_db_command():
    seed_db()
    click.echo("Database reset and filled with seed data.")