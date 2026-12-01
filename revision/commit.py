from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
from typing import TypeVar


T = TypeVar('T')
_SCHEMA = Path(__file__).resolve().parent.parent / 'schema.sql'


def connect_database(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def initialize_database(path: str | Path) -> None:
    with closing(connect_database(path)) as conn:
        conn.executescript(_SCHEMA.read_text(encoding='utf-8'))


@contextmanager
def write_transaction(conn: sqlite3.Connection) -> Iterator[None]:
    conn.execute('BEGIN IMMEDIATE')
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def commit_revision(conn: sqlite3.Connection, operation: Callable[[], T]) -> T:
    with write_transaction(conn):
        return operation()
