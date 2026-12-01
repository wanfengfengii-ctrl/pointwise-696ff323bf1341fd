from dataclasses import dataclass
import re
import sqlite3


class NotFound(LookupError):
    pass


class Conflict(Exception):
    pass


class SectionExists(Conflict):
    pass


@dataclass(frozen=True)
class SectionKey:
    manual: str
    section: str

    def __post_init__(self):
        for value in (self.manual, self.section):
            if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,47}', value):
                raise ValueError('册号和节号须以字母或数字开头，最多 48 个 ASCII 字符')

    @property
    def path(self) -> str:
        return f'/sections/{self.manual}/{self.section}'


@dataclass(frozen=True)
class Section:
    id: int
    key: SectionKey
    ordinal: int
    generation: int


def get_section(conn: sqlite3.Connection, key: SectionKey) -> Section:
    row = conn.execute(
        'SELECT id, ordinal, generation FROM sections WHERE manual = ? AND slug = ?',
        (key.manual, key.section),
    ).fetchone()
    if row is None:
        raise NotFound('找不到该节')
    return Section(row['id'], key, row['ordinal'], row['generation'])


def create_section(conn: sqlite3.Connection, key: SectionKey) -> Section:
    existing = conn.execute(
        'SELECT 1 FROM sections WHERE manual = ? AND slug = ?', (key.manual, key.section)
    ).fetchone()
    if existing:
        raise SectionExists('该节已登记')
    conn.execute('INSERT OR IGNORE INTO manuals(slug) VALUES (?)', (key.manual,))
    ordinal = conn.execute(
        'SELECT COALESCE(MAX(ordinal), 0) + 1 FROM sections WHERE manual = ?', (key.manual,)
    ).fetchone()[0]
    cursor = conn.execute(
        'INSERT INTO sections(manual, slug, ordinal) VALUES (?, ?, ?)',
        (key.manual, key.section, ordinal),
    )
    return Section(cursor.lastrowid, key, ordinal, 0)


def list_sections(conn: sqlite3.Connection) -> tuple[SectionKey, ...]:
    rows = conn.execute('SELECT manual, slug FROM sections ORDER BY manual, ordinal')
    return tuple(SectionKey(row['manual'], row['slug']) for row in rows)
