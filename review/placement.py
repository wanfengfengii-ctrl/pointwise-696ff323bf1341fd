from dataclasses import dataclass
import sqlite3

from draft.sections import Section
from draft.sentences import Sentence
from proof.choices import Choice, build_choices
from review.origins import AnnotationOrigin, decode_choice, encode_choice, origin_from_row


@dataclass(frozen=True)
class PlacedAnnotation:
    origin: AnnotationOrigin
    target: Choice
    location_proof: int

    @classmethod
    def from_data(cls, data: dict) -> 'PlacedAnnotation':
        return cls(
            AnnotationOrigin.from_data(data['origin']), Choice(**data['target']), data['location_proof']
        )


def target_is_available(target: Choice, sentences: tuple[Sentence, ...]) -> bool:
    return any(choice.token == target.token for choice in build_choices(sentences))


def set_disposition(
    conn: sqlite3.Connection, annotation_id: int, target: Choice | None, location_proof: int | None
) -> None:
    if target is None:
        state, payload = 'unplaced', None
    else:
        state, payload = 'placed', encode_choice(target)
    conn.execute(
        '''INSERT INTO annotation_dispositions(annotation_id, state, target, location_proof)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(annotation_id) DO UPDATE SET state = excluded.state,
               target = excluded.target, location_proof = excluded.location_proof''',
        (annotation_id, state, payload, location_proof),
    )


_PLACED = '''
    SELECT a.*, d.target, d.location_proof
    FROM annotations AS a JOIN annotation_dispositions AS d ON d.annotation_id = a.id
    WHERE a.section_id = ? AND d.state = 'placed'
'''


def reconcile_placements(conn: sqlite3.Connection, section: Section, sentences: tuple[Sentence, ...]) -> None:
    available = {choice.token for choice in build_choices(sentences)}
    rows = conn.execute(_PLACED + ' ORDER BY a.sequence', (section.id,)).fetchall()
    for row in rows:
        if decode_choice(row['target']).token not in available:
            set_disposition(conn, row['id'], None, None)


def list_placed_annotations(
    conn: sqlite3.Connection, section: Section, choices: tuple[Choice, ...]
) -> tuple[PlacedAnnotation, ...]:
    rows = conn.execute(_PLACED, (section.id,))
    annotations = [
        PlacedAnnotation(origin_from_row(row), decode_choice(row['target']), row['location_proof'])
        for row in rows
    ]
    positions = {choice.token: position for position, choice in enumerate(choices)}
    annotations.sort(key=lambda entry: (positions[entry.target.token], entry.origin.sequence))
    return tuple(annotations)
