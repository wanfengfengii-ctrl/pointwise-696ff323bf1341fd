from collections.abc import Sequence
import sqlite3

from draft.order import validate_sentence_texts
from draft.sections import Section, SectionKey, create_section
from draft.sentences import insert_initial_sentences
from revision.commit import write_transaction


def import_section(conn: sqlite3.Connection, key: SectionKey, texts: Sequence[str]) -> Section:
    sentences = validate_sentence_texts(texts)
    with write_transaction(conn):
        section = create_section(conn, key)
        insert_initial_sentences(conn, section, sentences)
    return section
