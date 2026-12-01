import json
import sqlite3

from draft.sections import SectionKey
from edition.readback import read_sealed_edition
from revision.history import read_replacement
from revision.withdraw import withdraw_replacement
from tests.http_fixture import CHANGED, ORIGINAL, P, Q, READING, WorkshopCase


KEY = SectionKey('workshop', 'reading')


class RevisionTests(WorkshopCase):
    def test_v3_withdrawal(self):
        changed, replacement = self.replace()
        other = self.workshop.browser()
        other_page = other.get(READING)
        with_p, p = self.annotate(changed, changed.gap(2), P)
        with_both, q = self.annotate(other_page, other_page.gap(4), Q, browser=other)
        self.assertEqual(with_both.note_text, [P, Q])
        self.assertEqual(with_p.note_text, [P])
        edition = self.seal(with_both)
        before = self.browser.get(f'/editions/{edition}')
        restored = self.withdraw(with_both, replacement)
        self.assertEqual(restored.text, ORIGINAL, 'V3_RESTORED_TEXT')
        self.assertEqual(restored.note_text, [Q], 'V3_PLACED_NOTES')
        self.assertEqual(restored.notes[0].number, q)
        self.assertEqual(restored.notes[0].attrs['data-target'], restored.gap(4))
        self.assertEqual(restored.pending_text, [P], 'V3_PENDING_NOTES')
        self.assertEqual(restored.pending[0].number, p)
        self.assertEqual(restored.pending[0].attrs['data-origin'], str(changed.proof))
        self.assertEqual(restored.pending[0].attrs['data-choice'], changed.gap(2))
        self.assertIn(f'relocate-{p}', restored.forms)
        self.assertEqual(before.text, CHANGED)
        self.assertEqual(before.note_text, [P, Q])
        self.assertEqual(self.browser.get(f'/editions/{edition}').html, before.html)

    def test_v3_adjacency(self):
        deleted, replacement = self.replace(text='')
        self.assertEqual(deleted.text, [ORIGINAL[0], ORIGINAL[3]])
        annotated, number = self.annotate(deleted, deleted.gap(1), P)
        restored = self.withdraw(annotated, replacement)
        self.assertEqual([entry.number for entry in restored.sentences][::3], [entry.number for entry in deleted.sentences])
        self.assertEqual(restored.text, ORIGINAL)
        self.assertEqual(restored.note_text, [])
        self.assertEqual([(entry.number, entry.text) for entry in restored.pending], [(number, P)])
        self.assertEqual(restored.pending[0].attrs['data-choice'], deleted.gap(1))

    def test_v3_invalid_withdrawal(self):
        changed, replacement = self.replace()
        annotated, number = self.annotate(changed, changed.gap(2), P)
        restored = self.withdraw(annotated, replacement)
        with self.workshop.connect() as conn:
            before = read_replacement(conn, KEY, replacement)
        rejected = self.browser.post(annotated, f'withdraw-{replacement}')
        self.assertEqual(rejected.status, 409)
        current = self.browser.get(READING)
        self.assertEqual(current.proof, restored.proof)
        self.assertEqual(current.text, ORIGINAL)
        self.assertEqual([(entry.number, entry.text) for entry in current.pending], [(number, P)])
        with self.workshop.connect() as conn:
            self.assertEqual(read_replacement(conn, KEY, replacement), before)
            self.assertTrue(before.withdrawn)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM withdrawals').fetchone()[0], 1)

    def test_v5_rollback(self):
        changed, replacement = self.replace()
        with_p, p = self.annotate(changed, changed.gap(2), P)
        with_both, _ = self.annotate(with_p, with_p.gap(4), Q)
        edition = self.seal(with_both)
        restored_ids = json.dumps([entry.number for entry in self.base.sentences], separators=(',', ':'))
        with self.workshop.connect() as conn:
            original_edition = read_sealed_edition(conn, edition)
            original_record = read_replacement(conn, KEY, replacement)
            conn.execute(f'''
                CREATE TRIGGER fail_disposition BEFORE UPDATE ON annotation_dispositions
                WHEN OLD.annotation_id = {p} AND NEW.state = 'unplaced'
                BEGIN
                    SELECT CASE WHEN (
                        SELECT w.sentence_ids FROM working_text AS w JOIN annotations AS a
                        ON a.section_id = w.section_id WHERE a.id = {p}
                    ) = '{restored_ids}' THEN RAISE(ABORT, 'V5_DISPOSITION_WRITE')
                      ELSE RAISE(ABORT, 'V5_TEXT_NOT_WRITTEN') END;
                END
            ''')
            with self.assertRaisesRegex(sqlite3.IntegrityError, 'V5_DISPOSITION_WRITE'):
                withdraw_replacement(conn, KEY, replacement)
        with self.workshop.connect() as conn:
            self.assertEqual(read_sealed_edition(conn, edition), original_edition)
            self.assertEqual(read_replacement(conn, KEY, replacement), original_record)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM withdrawals').fetchone()[0], 0)
            conn.execute('DROP TRIGGER fail_disposition')
        current = self.browser.get(READING)
        self.assertEqual(current.proof, with_both.proof)
        self.assertEqual(current.text, CHANGED)
        self.assertEqual(current.note_text, [P, Q])
        self.assertEqual(current.pending_text, [])
        restored = self.withdraw(current, replacement)
        self.assertEqual(restored.text, ORIGINAL)
        self.assertEqual(restored.note_text, [Q])
        self.assertEqual(restored.pending_text, [P])

    def test_withdrawal_preserves_an_independent_replacement(self):
        changed, first = self.replace()
        later, second = self.replace(changed, start=1, end=1, text='请围坐')
        restored = self.withdraw(later, first)
        self.assertEqual(restored.text, ['请围坐', *ORIGINAL[1:]])
        self.assertIn(f'withdraw-{second}', restored.forms)
        self.assertEqual(self.withdraw(restored, second).text, ORIGINAL)
