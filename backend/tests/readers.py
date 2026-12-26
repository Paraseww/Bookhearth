"""Several readers for tests. Echo itself has one reader per computer; the tests use more to prove that books, AI
accounts and places in books are always kept under their own reader."""
import hashlib

READER_HEADER = "x-test-reader"


def add_reader(accounts, name):
    """The reader called ``name`` (the same one when asked again)."""
    from app.accounts import User

    reader = User(hashlib.sha256(name.encode()).hexdigest()[:32], name)
    with accounts._connect() as con:
        con.execute("INSERT OR IGNORE INTO users (id, google_sub, name, created_at) VALUES (?, ?, ?, 0)", (reader.id, f"sub-{name}", name))
    return reader
