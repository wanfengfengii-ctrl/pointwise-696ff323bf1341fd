from dataclasses import dataclass
import json
import sqlite3

from draft.order import restore_sentence_order
from draft.sections import NotFound, Section, SectionKey, get_section
from draft.sentences import Sentence, read_initial_sentences, read_section_sentences


@dataclass(frozen=True)
class ReplacementRecord:
    id: int
    source_proof: int
    before_proof: int
    after_proof: int
    start: int
    removed: tuple[int, ...]
    inserted: tuple[int, ...]
    before: tuple[int, ...]
    after: tuple[int, ...]
    withdrawal_before: int | None
    withdrawal_after: int | None

    @property
    def withdrawn(self) -> bool:
        return self.withdrawal_after is not None


def _decode_ids(value: str) -> tuple[int, ...]:
    return tuple(json.loads(value))


def _encode_ids(ids: tuple[int, ...]) -> str:
    return json.dumps(ids, separators=(',', ':'))


def sentence_ids(sentences: tuple[Sentence, ...]) -> tuple[int, ...]:
    return tuple(sentence.id for sentence in sentences)


def read_text_by_ids(
    conn: sqlite3.Connection, section: Section, ids: tuple[int, ...]
) -> tuple[Sentence, ...]:
    sentences = read_section_sentences(conn, section)
    return restore_sentence_order((position, sentences[identity]) for position, identity in enumerate(ids))


def read_current_text(conn: sqlite3.Connection, section: Section) -> tuple[Sentence, ...]:
    row = conn.execute(
        'SELECT sentence_ids FROM working_text WHERE section_id = ?', (section.id,)
    ).fetchone()
    if row is None:
        return read_initial_sentences(conn, section)
    return read_text_by_ids(conn, section, _decode_ids(row['sentence_ids']))


def publish_text(conn: sqlite3.Connection, section: Section, ids: tuple[int, ...]) -> None:
    conn.execute(
        'INSERT INTO working_text(section_id, sentence_ids) VALUES (?, ?) '
        'ON CONFLICT(section_id) DO UPDATE SET sentence_ids = excluded.sentence_ids',
        (section.id, _encode_ids(ids)),
    )


_HISTORY = '''
    SELECT r.*, w.before_proof AS withdrawal_before, w.after_proof AS withdrawal_after
    FROM replacements AS r LEFT JOIN withdrawals AS w ON w.replacement_id = r.id
    WHERE r.section_id = ?
'''


def _read_record(row: sqlite3.Row) -> ReplacementRecord:
    return ReplacementRecord(
        row['id'], row['source_proof'], row['before_proof'], row['after_proof'], row['start_position'],
        _decode_ids(row['removed_ids']), _decode_ids(row['inserted_ids']),
        _decode_ids(row['before_ids']), _decode_ids(row['after_ids']),
        row['withdrawal_before'], row['withdrawal_after'],
    )


def read_replacement(conn: sqlite3.Connection, key: SectionKey, number: int) -> ReplacementRecord:
    section = get_section(conn, key)
    row = conn.execute(_HISTORY + ' AND r.id = ?', (section.id, number)).fetchone()
    if row is None:
        raise NotFound('找不到本节的换句记录')
    return _read_record(row)


def list_replacements(conn: sqlite3.Connection, section: Section) -> tuple[ReplacementRecord, ...]:
    rows = conn.execute(_HISTORY + ' ORDER BY r.id', (section.id,))
    return tuple(_read_record(row) for row in rows)


def record_replacement(
    conn: sqlite3.Connection, section: Section, *, source: int, before_proof: int, after_proof: int,
    start: int, removed: tuple[int, ...], inserted: tuple[int, ...], before: tuple[int, ...],
    after: tuple[int, ...],
) -> int:
    cursor = conn.execute(
        '''INSERT INTO replacements(section_id, source_proof, before_proof, after_proof,
                                    start_position, removed_ids, inserted_ids, before_ids, after_ids)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (section.id, source, before_proof, after_proof, start, _encode_ids(removed),
         _encode_ids(inserted), _encode_ids(before), _encode_ids(after)),
    )
    return cursor.lastrowid


def record_withdrawal(conn: sqlite3.Connection, number: int, before_proof: int, after_proof: int) -> None:
    conn.execute(
        'INSERT INTO withdrawals(replacement_id, before_proof, after_proof) VALUES (?, ?, ?)',
        (number, before_proof, after_proof),
    )
