import json
from pathlib import Path
import sqlite3

from draft.intake import import_section
from draft.sections import SectionExists, SectionKey


_SAMPLE = Path(__file__).resolve().parent.parent / 'samples' / 'workshop.json'


def initialize_sample(conn: sqlite3.Connection) -> tuple[SectionKey, ...]:
    rows = json.loads(_SAMPLE.read_text(encoding='utf-8'))
    created = []
    for row in rows:
        key = SectionKey(row['manual'], row['section'])
        try:
            import_section(conn, key, row['sentences'])
        except SectionExists:
            continue
        created.append(key)
    return tuple(created)
