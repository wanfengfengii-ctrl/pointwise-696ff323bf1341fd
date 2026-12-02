"""附读发行与核回回执的 SQLite 持久化。

发行一旦签出，完整安排以 JSON 快照冻结在 ``return_issues.plan_payload``；
之后工作稿编辑、服务重开都只按原号读回同一份安排。核回回执同样只追加、不改写。
"""

from dataclasses import dataclass
import json
import sqlite3

from draft.sections import NotFound
from return_reading.plan import Plan, plan_from_json
from revision.commit import write_transaction


@dataclass(frozen=True)
class StoredIssue:
    number: int
    main_edition_id: int
    paper_quota: int
    slip_quota: int
    plan: Plan


@dataclass(frozen=True)
class Receipt:
    number: int
    issue_id: int
    entry: int
    paper: int
    slip: int | None
    actual: int
    snapshot: dict


def create_issue(conn: sqlite3.Connection, plan: Plan) -> int:
    with write_transaction(conn):
        cursor = conn.execute(
            '''INSERT INTO return_issues(main_edition_id, paper_quota, slip_quota, plan_payload)
               VALUES (?, ?, ?, ?)''',
            (plan.main, plan.paper_quota, plan.slip_quota, plan.to_json()),
        )
        return cursor.lastrowid


def read_issue(conn: sqlite3.Connection, number: int) -> StoredIssue:
    row = conn.execute(
        '''SELECT id, main_edition_id, paper_quota, slip_quota, plan_payload
           FROM return_issues WHERE id = ?''',
        (number,),
    ).fetchone()
    if row is None:
        raise NotFound('找不到该附读发行号')
    return StoredIssue(
        number=row['id'],
        main_edition_id=row['main_edition_id'],
        paper_quota=row['paper_quota'],
        slip_quota=row['slip_quota'],
        plan=plan_from_json(row['plan_payload']),
    )


def create_receipt(
    conn: sqlite3.Connection, issue_id: int, *, entry: int, paper: int,
    slip: int | None, actual: int, snapshot: dict,
) -> int:
    with write_transaction(conn):
        cursor = conn.execute(
            '''INSERT INTO return_receipts(
                   issue_id, entry_sentence_id, paper_no, slip_no,
                   actual_sentence_id, result_payload
               ) VALUES (?, ?, ?, ?, ?, ?)''',
            (issue_id, entry, paper, slip, actual,
             json.dumps(snapshot, ensure_ascii=False, separators=(',', ':'))),
        )
        return cursor.lastrowid


def _read_receipt(row: sqlite3.Row) -> Receipt:
    return Receipt(
        number=row['id'],
        issue_id=row['issue_id'],
        entry=row['entry_sentence_id'],
        paper=row['paper_no'],
        slip=row['slip_no'],
        actual=row['actual_sentence_id'],
        snapshot=json.loads(row['result_payload']),
    )


def read_receipt(conn: sqlite3.Connection, number: int) -> Receipt:
    row = conn.execute(
        '''SELECT id, issue_id, entry_sentence_id, paper_no, slip_no,
                  actual_sentence_id, result_payload
           FROM return_receipts WHERE id = ?''',
        (number,),
    ).fetchone()
    if row is None:
        raise NotFound('找不到该核回回执号')
    return _read_receipt(row)


def list_receipts(conn: sqlite3.Connection, issue_id: int) -> tuple[Receipt, ...]:
    rows = conn.execute(
        '''SELECT id, issue_id, entry_sentence_id, paper_no, slip_no,
                  actual_sentence_id, result_payload
           FROM return_receipts WHERE issue_id = ? ORDER BY id''',
        (issue_id,),
    ).fetchall()
    return tuple(_read_receipt(row) for row in rows)


def count_issues(conn: sqlite3.Connection) -> int:
    return conn.execute('SELECT COUNT(*) FROM return_issues').fetchone()[0]
