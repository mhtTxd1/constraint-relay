"""Read-only checks for the storage location chosen by the user."""
from pathlib import Path
import stat


def validate_storage(home) -> Path | None:
    """Return the existing ledger path or None. Never create or open a database."""
    home = Path(home)
    try:
        # A new home may have missing parents. Check the first existing entry
        # with lstat so a dangling link isn't mistaken for an unused name.
        parent = home
        while True:
            try:
                parent.lstat()
                break
            except FileNotFoundError:
                if parent == parent.parent:
                    raise
                parent = parent.parent
        if not parent.is_dir():
            raise ValueError("Storage path (--home) and its parents must be directories.")

        ledger = home.resolve() / "ledger.sqlite3"
        try:
            mode = ledger.lstat().st_mode
        except FileNotFoundError:
            return None
    except (OSError, RuntimeError):
        raise ValueError("Cannot inspect storage path (--home) or ledger.sqlite3.") from None
    if not stat.S_ISREG(mode):
        raise ValueError("Storage file ledger.sqlite3 must be a regular file.")
    return ledger
