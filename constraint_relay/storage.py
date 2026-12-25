"""Borrow an existing SQLite ledger without creating or migrating it."""
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3


class LedgerUnavailable(ValueError):
    """A busy or unavailable database is not an invalid user request."""


def _stamp(path):
    info = path.stat()
    return info.st_ino, info.st_size, info.st_mtime_ns


@contextmanager
def existing_ledger(path, *, write=False, timeout=2):
    # mode=ro alone can create -shm and -wal on a closed WAL database. Only
    # use immutable for a quiet file, and discard the snapshot if it changed.
    try:
        mode = "rw" if write else "ro"
        before = None
        if not write:
            wal, shm, journal = (Path(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal"))
            before = _stamp(path)
            live = wal.is_file()
            if (live != shm.is_file() or journal.exists()
                    or any(p.is_symlink() for p in (path, wal, shm))):
                raise LedgerUnavailable("ledger is busy")
            if live:
                before = None
            else:
                mode += "&immutable=1"
        with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True,
                                     timeout=timeout, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("BEGIN")
            yield db
            if before and (wal.exists() or journal.exists() or _stamp(path) != before):
                raise LedgerUnavailable("ledger changed during read")
            db.commit()
    except (OSError, sqlite3.Error, UnicodeError):
        raise LedgerUnavailable("ledger unavailable or incompatible") from None
