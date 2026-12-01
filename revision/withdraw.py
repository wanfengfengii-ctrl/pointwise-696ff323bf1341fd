import sqlite3

from draft.order import find_run
from draft.sections import Conflict, SectionKey, get_section
from proof.compose import snapshot_current
from proof.contexts import advance_proof_generation
from review.placement import reconcile_placements
from revision.commit import commit_revision
from revision.history import (
    ReplacementRecord, publish_text, read_current_text, read_replacement, read_text_by_ids,
    record_withdrawal, sentence_ids,
)


def _restore_position(record: ReplacementRecord, current: tuple[int, ...]) -> int:
    if record.inserted:
        start = find_run(current, record.inserted)
        if start is not None:
            return start
    else:
        stop = record.start + len(record.removed)
        left = record.before[record.start - 1] if record.start else None
        right = record.before[stop] if stop < len(record.before) else None
        left_edges = (None, *current)
        right_edges = (*current, None)
        for position, pair in enumerate(zip(left_edges, right_edges)):
            if pair == (left, right):
                return position
    raise Conflict('当前正文已无法确定原句的恢复位置')


def withdraw_replacement(conn: sqlite3.Connection, key: SectionKey, number: int) -> int:
    def apply() -> int:
        section = get_section(conn, key)
        record = read_replacement(conn, key, number)
        if record.withdrawn:
            raise Conflict('该换句已撤回')
        current = sentence_ids(read_current_text(conn, section))
        start = _restore_position(record, current)
        before = snapshot_current(conn, key)
        restored_ids = current[:start] + record.removed + current[start + len(record.inserted):]
        restored = read_text_by_ids(conn, section, restored_ids)
        publish_text(conn, section, restored_ids)
        reconcile_placements(conn, section, restored)
        advance_proof_generation(conn, key)
        after = snapshot_current(conn, key)
        record_withdrawal(conn, number, before.number, after.number)
        return number

    return commit_revision(conn, apply)
