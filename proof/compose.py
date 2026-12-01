from dataclasses import dataclass
import sqlite3

from draft.sections import SectionKey, get_section
from proof.choices import build_choices
from proof.contexts import ProofContext, load_proof_context, save_proof_context
from review.placement import list_placed_annotations
from review.unplaced import list_unplaced
from revision.commit import write_transaction
from revision.history import ReplacementRecord, list_replacements, read_current_text


@dataclass(frozen=True)
class ProofView:
    context: ProofContext
    current: bool
    replacements: tuple[ReplacementRecord, ...] = ()


def snapshot_current(conn: sqlite3.Connection, key: SectionKey) -> ProofContext:
    section = get_section(conn, key)
    row = conn.execute(
        'SELECT id FROM proof_contexts WHERE section_id = ? AND generation = ?',
        (section.id, section.generation),
    ).fetchone()
    if row is not None:
        return load_proof_context(conn, row['id'], key)
    sentences = read_current_text(conn, section)
    choices = build_choices(sentences)
    placed = list_placed_annotations(conn, section, choices)
    pending = list_unplaced(conn, key)
    return save_proof_context(conn, section, sentences, choices, placed, pending)


def open_current_proof(conn: sqlite3.Connection, key: SectionKey) -> ProofView:
    with write_transaction(conn):
        context = snapshot_current(conn, key)
        replacements = list_replacements(conn, get_section(conn, key))
    return ProofView(context, True, replacements)


def open_historical_proof(conn: sqlite3.Connection, number: int) -> ProofView:
    return ProofView(load_proof_context(conn, number), False)
