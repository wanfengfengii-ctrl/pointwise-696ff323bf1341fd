from dataclasses import dataclass
import sqlite3

from draft.sections import NotFound
from edition.payload import SealedPayload, decode_payload


@dataclass(frozen=True)
class SealedEdition:
    number: int
    payload: SealedPayload


def read_sealed_edition(conn: sqlite3.Connection, number: int) -> SealedEdition:
    row = conn.execute('SELECT payload FROM editions WHERE id = ?', (number,)).fetchone()
    if row is None:
        raise NotFound('找不到该签样')
    return SealedEdition(number, decode_payload(row['payload']))
