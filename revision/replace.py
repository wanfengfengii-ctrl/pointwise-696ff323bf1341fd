from collections.abc import Sequence
import sqlite3

from draft.order import find_run, validate_sentence_texts
from draft.sections import Conflict, SectionKey, get_section
from draft.sentences import insert_replacement_sentences
from proof.choices import resolve_offered_choice
from proof.compose import snapshot_current
from proof.contexts import advance_proof_generation, load_proof_context
from review.placement import reconcile_placements
from revision.commit import commit_revision
from revision.history import publish_text, read_current_text, record_replacement, sentence_ids


def replace_sentences(
    conn: sqlite3.Connection, key: SectionKey, proof_id: int, first: str, last: str,
    texts: Sequence[str],
) -> int:
    replacement_text = validate_sentence_texts(texts)

    def apply() -> int:
        section = get_section(conn, key)
        seen = load_proof_context(conn, proof_id, key)
        start_choice = resolve_offered_choice(seen.choices, first)
        end_choice = resolve_offered_choice(seen.choices, last)
        if start_choice.kind != 'sentence' or end_choice.kind != 'sentence':
            raise ValueError('换句端点必须为句次')
        seen_ids = sentence_ids(seen.sentences)
        first_index = seen_ids.index(start_choice.left)
        last_index = seen_ids.index(end_choice.left)
        if first_index > last_index:
            raise ValueError('换句起点须在终点之前或与终点相同')
        removed = seen_ids[first_index:last_index + 1]
        current = read_current_text(conn, section)
        before_ids = sentence_ids(current)
        start = find_run(before_ids, removed)
        if start is None:
            raise Conflict('所选原句组已无法连续换入')
        before = snapshot_current(conn, key)
        inserted = insert_replacement_sentences(conn, section, replacement_text)
        candidate = current[:start] + inserted + current[start + len(removed):]
        candidate_ids = sentence_ids(candidate)
        publish_text(conn, section, candidate_ids)
        reconcile_placements(conn, section, candidate)
        advance_proof_generation(conn, key)
        after = snapshot_current(conn, key)
        return record_replacement(
            conn, section, source=seen.number, before_proof=before.number, after_proof=after.number,
            start=start, removed=removed, inserted=sentence_ids(inserted), before=before_ids,
            after=candidate_ids,
        )

    return commit_revision(conn, apply)
