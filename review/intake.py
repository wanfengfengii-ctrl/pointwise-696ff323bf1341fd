from dataclasses import dataclass
import sqlite3

from draft.sections import SectionKey, get_section
from proof.choices import resolve_offered_choice
from proof.contexts import advance_proof_generation, load_proof_context
from review.origins import AnnotationOrigin, record_origin
from review.placement import set_disposition, target_is_available
from revision.commit import write_transaction
from revision.history import read_current_text


@dataclass(frozen=True)
class AnnotationReceipt:
    origin: AnnotationOrigin
    state: str


def submit_annotation(
    conn: sqlite3.Connection, key: SectionKey, proof_id: int, choice_token: str, text: str
) -> AnnotationReceipt:
    if not isinstance(text, str) or not text.strip():
        raise ValueError('补注不能为空')
    with write_transaction(conn):
        section = get_section(conn, key)
        seen = load_proof_context(conn, proof_id, key)
        target = resolve_offered_choice(seen.choices, choice_token)
        available = target_is_available(target, read_current_text(conn, section))
        origin = record_origin(conn, key, seen.number, target, text.strip())
        if available:
            set_disposition(conn, origin.id, target, seen.number)
            state = 'placed'
        else:
            set_disposition(conn, origin.id, None, None)
            state = 'unplaced'
        advance_proof_generation(conn, key)
    return AnnotationReceipt(origin, state)
