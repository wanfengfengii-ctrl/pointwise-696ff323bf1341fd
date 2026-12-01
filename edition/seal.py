import sqlite3

from draft.sections import SectionKey
from edition.payload import capture_payload, encode_payload
from edition.readiness import check_seal_readiness
from revision.commit import write_transaction


def seal_proof(conn: sqlite3.Connection, key: SectionKey, proof_id: int) -> int:
    with write_transaction(conn):
        proof = check_seal_readiness(conn, key, proof_id)
        payload = capture_payload(proof)
        cursor = conn.execute(
            'INSERT INTO editions(proof_id, payload) VALUES (?, ?)', (proof.number, encode_payload(payload))
        )
        number = cursor.lastrowid
    return number
