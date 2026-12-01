from edition.readback import read_sealed_edition
from tests.http_fixture import ORIGINAL, P, Q, READING, WorkshopCase


class EditionTests(WorkshopCase):
    def _seal_count(self):
        with self.workshop.connect() as conn:
            return conn.execute('SELECT COUNT(*) FROM editions').fetchone()[0]

    def test_v7_pending_blocks_seal(self):
        edition = self.seal(self.base)
        original = self.browser.get(f'/editions/{edition}')
        changed, replacement = self.replace()
        self.withdraw(changed, replacement)
        pending, _ = self.annotate(changed, changed.gap(2), P, state='unplaced')
        denied = self.browser.post(pending, 'seal')
        self.assertEqual(denied.status, 409)
        self.assertIn('仍有待定位原单', denied.html)
        self.assertEqual(self._seal_count(), 1)
        self.assertEqual(original.text, ORIGINAL)
        self.assertEqual(self.browser.get(f'/editions/{edition}').html, original.html)

    def test_v7_empty_section(self):
        empty = self.browser.get('/sections/workshop/empty')
        self.assertEqual(empty.status, 200)
        self.assertEqual(empty.text, [])
        self.assertIn('本节为空', empty.html)
        self.assertNotIn('annotate', empty.forms)
        denied = self.browser.post(empty, 'seal')
        self.assertEqual(denied.status, 409)
        self.assertIn('空节不可签样', denied.html)
        self.assertEqual(self._seal_count(), 0)

    def test_v7_stale_seal(self):
        current, _ = self.annotate(self.base, self.base.gap(4), Q)
        denied = self.browser.post(self.base, 'seal')
        self.assertEqual(denied.status, 409)
        self.assertEqual(self._seal_count(), 0)
        self.assertNotEqual(self.seal(current), 0)
        self.assertEqual(self._seal_count(), 1)

    def test_v8_fixed_edition(self):
        first, _ = self.annotate(self.base, self.base.gap(4), P)
        second, _ = self.annotate(first, first.gap(4), Q)
        number = self.seal(second)
        with self.workshop.connect() as conn:
            before = read_sealed_edition(conn, number)
        changed, _ = self.replace(second)
        update, _ = self.annotate(changed, changed.gap(4), '刚加的一笔')
        self.assertEqual(update.note_text, [P, Q, '刚加的一笔'])
        with self.workshop.connect() as conn:
            after = read_sealed_edition(conn, number)
        self.assertEqual(after, before)
        self.assertEqual([sentence.text for sentence in after.payload.sentences], ORIGINAL)
        self.assertEqual([note.origin.text for note in after.payload.placed], [P, Q])
        self.assertEqual([note.origin.proof_id for note in after.payload.placed], [self.base.proof, first.proof])

    def test_v8_print_payload(self):
        page, _ = self.annotate(self.base, self.base.gap(4), P)
        number = self.seal(page)
        path = f'/editions/{number}'
        first_print = self.browser.get(path + '/print')
        self.assertEqual(first_print.status, 200)
        self.assertEqual(first_print.text, ORIGINAL)
        self.assertEqual(first_print.note_text, [P])
        self.assertEqual(first_print.notes[0].attrs['data-origin'], str(self.base.proof))
        newer, _ = self.annotate(page, page.gap(4), Q)
        self.assertEqual(newer.note_text, [P, Q])
        fetched = self.browser.get(path)
        self.assertEqual(fetched.text, first_print.text)
        self.assertEqual(fetched.notes, first_print.notes)
        self.assertEqual(self.browser.get(path + '/print').html, first_print.html)

    def test_v8_unknown_seal(self):
        self.assertEqual(self.browser.get('/editions/900000').status, 404)
        self.assertEqual(self.browser.get('/editions/900000/print').status, 404)

    def test_v8_acceptance_order(self):
        changed, replacement = self.replace()
        first, p = self.annotate(changed, changed.gap(2), P)
        restored = self.withdraw(first, replacement)
        later, q = self.annotate(restored, restored.gap(4), Q)
        placed = self.browser.post(later, f'relocate-{p}', choice=later.gap(4))
        self.assertEqual(placed.status, 200)
        self.assertEqual(placed.note_text, [P, Q])
        self.assertEqual([note.number for note in placed.notes], [p, q])
        self.assertEqual([note.attrs['data-sequence'] for note in placed.notes], ['1', '2'])
        self.assertEqual(self.browser.get(READING).notes, placed.notes)
        number = self.seal(placed)
        printed = self.browser.get(f'/editions/{number}/print')
        self.assertEqual(printed.note_text, [P, Q])
        self.assertEqual(printed.notes, placed.notes)
