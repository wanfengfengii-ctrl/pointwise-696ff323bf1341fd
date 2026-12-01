from dataclasses import asdict, dataclass
import json
import sqlite3

from draft.sections import NotFound, Section, SectionKey, get_section
from draft.sentences import Sentence
from proof.choices import Choice
from review.origins import AnnotationOrigin
from review.placement import PlacedAnnotation


@dataclass(frozen=True)
class ProofContext:
    number: int
    key: SectionKey
    generation: int
    sentences: tuple[Sentence, ...]
    choices: tuple[Choice, ...]
    placed: tuple[PlacedAnnotation, ...]
    pending: tuple[AnnotationOrigin, ...]


def save_proof_context(
    conn: sqlite3.Connection, section: Section,
    sentences: tuple[Sentence, ...], choices: tuple[Choice, ...],
    placed: tuple[PlacedAnnotation, ...], pending: tuple[AnnotationOrigin, ...],
) -> ProofContext:
    payload = json.dumps(
        {
            'sentences': [asdict(sentence) for sentence in sentences],
            'choices': [asdict(choice) for choice in choices],
            'placed': [asdict(entry) for entry in placed],
            'pending': [asdict(origin) for origin in pending],
        },
        ensure_ascii=False,
    )
    cursor = conn.execute(
        'INSERT INTO proof_contexts(section_id, generation, payload) VALUES (?, ?, ?)',
        (section.id, section.generation, payload),
    )
    return ProofContext(cursor.lastrowid, section.key, section.generation, sentences, choices, placed, pending)


def load_proof_context(
    conn: sqlite3.Connection, number: int, key: SectionKey | None = None
) -> ProofContext:
    row = conn.execute(
        '''SELECT p.generation, p.payload, s.manual, s.slug
           FROM proof_contexts AS p JOIN sections AS s ON s.id = p.section_id
           WHERE p.id = ?''',
        (number,),
    ).fetchone()
    if row is None:
        raise NotFound('找不到该校样')
    actual_key = SectionKey(row['manual'], row['slug'])
    if key is not None and key != actual_key:
        raise ValueError('该校样不属于本节')
    payload = json.loads(row['payload'])
    return ProofContext(
        number, actual_key, row['generation'],
        tuple(Sentence(**data) for data in payload['sentences']),
        tuple(Choice(**data) for data in payload['choices']),
        tuple(PlacedAnnotation.from_data(data) for data in payload['placed']),
        tuple(AnnotationOrigin.from_data(data) for data in payload['pending']),
    )


def read_proof_generation(conn: sqlite3.Connection, key: SectionKey) -> int:
    return get_section(conn, key).generation


def advance_proof_generation(conn: sqlite3.Connection, key: SectionKey) -> None:
    section = get_section(conn, key)
    conn.execute('UPDATE sections SET generation = generation + 1 WHERE id = ?', (section.id,))
