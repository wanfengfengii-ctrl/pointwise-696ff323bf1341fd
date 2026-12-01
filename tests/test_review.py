from draft.sections import SectionKey
from review.origins import read_origin
from tests.http_fixture import ORIGINAL, P, Q, READING, WorkshopCase


KEY = SectionKey('workshop', 'reading')


class ReviewTests(WorkshopCase):
    def _pending(self):
        changed, replacement = self.replace()
        self.withdraw(changed, replacement)
        return self.annotate(changed, changed.gap(2), P, state='unplaced')

    def test_v4_old_browser_pages(self):
        first_browser = self.workshop.browser()
        second_browser = self.workshop.browser()
        changed, replacement = self.replace()
        first = first_browser.get(READING)
        second = second_browser.get(READING)
        self.assertEqual(first.proof, changed.proof)
        self.assertEqual(second.proof, changed.proof)
        restored = self.withdraw(changed, replacement)
        pending, p = self.annotate(first, first.gap(2), P, state='unplaced', browser=first_browser)
        placed, q = self.annotate(second, second.gap(4), Q, browser=second_browser)
        self.assertEqual(pending.text, restored.text)
        self.assertEqual(pending.note_text, [], 'V4_OLD_GAP_CHANGED_BODY')
        self.assertEqual(pending.pending_text, [P])
        self.assertEqual(pending.pending[0].number, p)
        self.assertEqual(pending.pending[0].attrs['data-origin'], str(first.proof))
        self.assertEqual(pending.pending[0].attrs['data-choice'], first.gap(2))
        self.assertEqual(placed.text, ORIGINAL)
        self.assertEqual(placed.note_text, [Q], 'V4_SURVIVING_GAP')
        self.assertEqual(placed.notes[0].number, q)
        self.assertEqual(placed.notes[0].attrs['data-origin'], str(second.proof))
        self.assertEqual(placed.notes[0].attrs['data-target'], placed.gap(4))
        self.assertEqual(placed.pending_text, [P])

    def test_v4_reused_line(self):
        old, replacement = self.replace()
        current = self.withdraw(old, replacement)
        pending, _ = self.annotate(old, old.gap(2), P, state='unplaced')
        placed, new_id = self.annotate(current, current.gap(2), '从原句之间慢读')
        self.assertNotEqual(old.gap(2), current.gap(2))
        self.assertEqual(pending.pending[0].attrs['data-choice'], old.gap(2))
        self.assertEqual(placed.pending_text, [P])
        self.assertEqual([(note.number, note.attrs['data-target']) for note in placed.notes], [(new_id, current.gap(2))])

    def test_v4_invalid_form(self):
        changed, _ = self.replace()
        foreign_choice = self.browser.post(self.base, 'annotate', choice=changed.gap(2), text=P)
        blank = self.browser.post(changed, 'annotate', choice=changed.gap(2), text=' \t ')
        unexpected = self.browser.post(changed, 'annotate', choice=changed.gap(2), text=P, extra='1')
        self.assertEqual([foreign_choice.status, blank.status, unexpected.status], [400, 400, 400])
        current = self.browser.get(READING)
        self.assertEqual(current.proof, changed.proof)
        self.assertEqual(current.pending_text, [])
        self.assertEqual(current.note_text, [])
        with self.workshop.connect() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM annotations').fetchone()[0], 0)

    def test_v6_relocation_after_target_disappears(self):
        pending, number = self._pending()
        chosen_gap = pending.gap(2)
        updated, _ = self.replace(pending)
        rejected = self.browser.post(pending, f'relocate-{number}', choice=chosen_gap)
        self.assertEqual(rejected.status, 409)
        still_pending = self.browser.get(READING)
        self.assertEqual(still_pending.proof, updated.proof)
        self.assertEqual(still_pending.note_text, [])
        self.assertEqual(still_pending.pending_text, [P])
        self.assertIn(f'relocate-{number}', still_pending.forms)
        target = still_pending.gap(4)
        placed = self.browser.post(still_pending, f'relocate-{number}', choice=target)
        self.assertEqual(placed.receipt, ('relocated', number))
        self.assertEqual(placed.status, 200)
        self.assertEqual(placed.pending_text, [])
        self.assertEqual([(note.number, note.attrs['data-target']) for note in placed.notes], [(number, target)])
        duplicate = self.browser.post(still_pending, f'relocate-{number}', choice=target)
        self.assertEqual(duplicate.status, 409)
        self.assertEqual(self.browser.get(READING).note_text, [P])

    def test_v6_origin_preserved(self):
        pending, number = self._pending()
        with self.workshop.connect() as conn:
            original = read_origin(conn, KEY, number)
        changed, replacement = self.replace(pending)
        moved = self.browser.post(changed, f'relocate-{number}', choice=changed.gap(2))
        self.assertEqual(moved.status, 200)
        self.assertEqual(moved.note_text, [P])
        self.assertNotEqual(moved.notes[0].attrs['data-target'], original.original.token)
        self.assertEqual(moved.notes[0].attrs['data-origin'], str(original.proof_id))
        self.assertEqual(moved.notes[0].attrs['data-sequence'], str(original.sequence))
        self.assertEqual(moved.notes[0].attrs['data-location'], str(changed.proof))
        restored = self.withdraw(moved, replacement)
        self.assertEqual(restored.note_text, [])
        self.assertEqual(restored.pending[0].number, number)
        self.assertEqual(restored.pending[0].attrs['data-choice'], original.original.token)
        with self.workshop.connect() as conn:
            self.assertEqual(read_origin(conn, KEY, number), original)
            rows = conn.execute('SELECT proof_id FROM relocations WHERE annotation_id = ?', (number,)).fetchall()
        self.assertEqual([row['proof_id'] for row in rows], [changed.proof])
