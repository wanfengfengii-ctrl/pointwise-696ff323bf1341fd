import sqlite3

from draft.sections import Conflict, SectionKey, get_section
from proof.choices import resolve_offered_choice
from proof.contexts import advance_proof_generation, load_proof_context
from review.origins import AnnotationOrigin, encode_choice
from review.placement import set_disposition, target_is_available
from review.unplaced import get_unplaced
from revision.commit import write_transaction
from revision.history import read_current_text


def relocate_annotation(
    conn: sqlite3.Connection, key: SectionKey, number: int, proof_id: int, choice_token: str
) -> AnnotationOrigin:
    with write_transaction(conn):
        section = get_section(conn, key)
        origin = get_unplaced(conn, key, number)
        seen = load_proof_context(conn, proof_id, key)
        target = resolve_offered_choice(seen.choices, choice_token)
        if not target_is_available(target, read_current_text(conn, section)):
            raise Conflict('新目标已失效，原单仍待定位')
        set_disposition(conn, origin.id, target, seen.number)
        conn.execute(
            'INSERT INTO relocations(annotation_id, proof_id, choice) VALUES (?, ?, ?)',
            (origin.id, seen.number, encode_choice(target)),
        )
        advance_proof_generation(conn, key)
    return origin
