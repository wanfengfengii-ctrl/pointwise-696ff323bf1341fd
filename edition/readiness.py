import sqlite3

from draft.sections import Conflict, SectionKey
from proof.contexts import ProofContext, load_proof_context, read_proof_generation
from review.unplaced import has_unplaced


def check_seal_readiness(conn: sqlite3.Connection, key: SectionKey, proof_id: int) -> ProofContext:
    proof = load_proof_context(conn, proof_id, key)
    if proof.generation != read_proof_generation(conn, key):
        raise Conflict('校样已有更新，请重新打开当前页')
    if not proof.sentences:
        raise Conflict('空节不可签样')
    if has_unplaced(conn, key):
        raise Conflict('仍有待定位原单')
    return proof
