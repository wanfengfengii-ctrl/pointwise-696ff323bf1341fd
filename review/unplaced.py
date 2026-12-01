import sqlite3

from draft.sections import Conflict, SectionKey, get_section
from review.origins import AnnotationOrigin, origin_from_row, read_origin


_UNPLACED = '''
    FROM annotations AS a JOIN annotation_dispositions AS d ON d.annotation_id = a.id
    WHERE a.section_id = ? AND d.state = 'unplaced'
'''


def list_unplaced(conn: sqlite3.Connection, key: SectionKey) -> tuple[AnnotationOrigin, ...]:
    section = get_section(conn, key)
    rows = conn.execute('SELECT a.* ' + _UNPLACED + ' ORDER BY a.sequence', (section.id,))
    return tuple(origin_from_row(row) for row in rows)


def get_unplaced(conn: sqlite3.Connection, key: SectionKey, number: int) -> AnnotationOrigin:
    origin = read_origin(conn, key, number)
    row = conn.execute(
        'SELECT state FROM annotation_dispositions WHERE annotation_id = ?', (number,)
    ).fetchone()
    if row is None or row['state'] != 'unplaced':
        raise Conflict('原单已落稿')
    return origin


def has_unplaced(conn: sqlite3.Connection, key: SectionKey) -> bool:
    section = get_section(conn, key)
    row = conn.execute('SELECT 1 ' + _UNPLACED + ' LIMIT 1', (section.id,)).fetchone()
    return row is not None
