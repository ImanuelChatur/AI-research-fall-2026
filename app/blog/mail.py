import time

from .db import get_db


def send_mail(to, subject, body):
    db = get_db()
    db.execute(
        "INSERT INTO outbox (to_email, subject, body, created_at)"
        " VALUES (?, ?, ?, ?)",
        (to, subject, body, int(time.time())),
    )
    db.commit()