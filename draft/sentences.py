from dataclasses import dataclass
import sqlite3

from draft.order import restore_sentence_order
from draft.sections import Section


@dataclass(frozen=True)
class Sentence:
    id: int
    text: str


def insert_initial_sentences(
    conn: sqlite3.Connection, section: Section, texts: tuple[str, ...]
) -> None:
    conn.executemany(
        'INSERT INTO sentences(section_id, body, initial_position) VALUES (?, ?, ?)',
        ((section.id, text, position) for position, text in enumerate(texts)),
    )


def read_initial_sentences(conn: sqlite3.Connection, section: Section) -> tuple[Sentence, ...]:
    rows = conn.execute(
        'SELECT id, body, initial_position FROM sentences '
        'WHERE section_id = ? AND initial_position IS NOT NULL',
        (section.id,),
    )
    return restore_sentence_order(
        (row['initial_position'], Sentence(row['id'], row['body'])) for row in rows
    )


def insert_replacement_sentences(
    conn: sqlite3.Connection, section: Section, texts: tuple[str, ...]
) -> tuple[Sentence, ...]:
    inserted = []
    for text in texts:
        cursor = conn.execute('INSERT INTO sentences(section_id, body) VALUES (?, ?)', (section.id, text))
        inserted.append(Sentence(cursor.lastrowid, text))
    return tuple(inserted)


def read_section_sentences(conn: sqlite3.Connection, section: Section) -> dict[int, Sentence]:
    rows = conn.execute('SELECT id, body FROM sentences WHERE section_id = ?', (section.id,))
    return {row['id']: Sentence(row['id'], row['body']) for row in rows}
