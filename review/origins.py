from dataclasses import asdict, dataclass
import json
import sqlite3

from draft.sections import NotFound, SectionKey, get_section
from proof.choices import Choice


@dataclass(frozen=True)
class AnnotationOrigin:
    id: int
    sequence: int
    proof_id: int
    original: Choice
    text: str

    @classmethod
    def from_data(cls, data: dict) -> 'AnnotationOrigin':
        return cls(data['id'], data['sequence'], data['proof_id'], Choice(**data['original']), data['text'])


def encode_choice(choice: Choice) -> str:
    return json.dumps(asdict(choice), ensure_ascii=False)


def decode_choice(payload: str) -> Choice:
    return Choice(**json.loads(payload))


def origin_from_row(row: sqlite3.Row) -> AnnotationOrigin:
    return AnnotationOrigin(
        row['id'], row['sequence'], row['proof_id'], decode_choice(row['original_choice']), row['body']
    )


def record_origin(
    conn: sqlite3.Connection, key: SectionKey, proof_id: int, choice: Choice, text: str
) -> AnnotationOrigin:
    section = get_section(conn, key)
    sequence = conn.execute(
        'SELECT COALESCE(MAX(sequence), 0) + 1 FROM annotations WHERE section_id = ?', (section.id,)
    ).fetchone()[0]
    cursor = conn.execute(
        '''INSERT INTO annotations(section_id, sequence, proof_id, original_choice, body)
           VALUES (?, ?, ?, ?, ?)''',
        (section.id, sequence, proof_id, encode_choice(choice), text),
    )
    return AnnotationOrigin(cursor.lastrowid, sequence, proof_id, choice, text)


def read_origin(conn: sqlite3.Connection, key: SectionKey, number: int) -> AnnotationOrigin:
    section = get_section(conn, key)
    row = conn.execute(
        'SELECT * FROM annotations WHERE section_id = ? AND id = ?', (section.id, number)
    ).fetchone()
    if row is None:
        raise NotFound('找不到本节的校改原单')
    return origin_from_row(row)
