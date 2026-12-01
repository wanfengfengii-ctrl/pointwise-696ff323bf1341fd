from draft.sample import initialize_sample
from draft.sections import SectionKey, list_sections
from edition.readback import read_sealed_edition
from tests.http_fixture import CHANGED, ORIGINAL, P, READING, WorkshopCase


class ProofTests(WorkshopCase):
    def test_v1_duplicate_sentences(self):
        page = self.browser.post(
            self.browser.get('/'), 'intake', manual='workshop', section='repeat',
            text='请慢慢读\n请慢慢读\n读完举手',
        )
        self.assertEqual(page.status, 201)
        self.assertEqual(page.text, ['请慢慢读', '请慢慢读', '读完举手'])
        self.assertNotEqual(page.sentences[0].number, page.sentences[1].number)
        self.assertNotEqual(page.sentence(1), page.sentence(2))
        page, first = self.annotate(page, page.sentence(1), '第一处放慢')
        page, second = self.annotate(page, page.sentence(2), '第二处放慢')
        self.assertEqual([(note.number, note.attrs['data-target']) for note in page.notes], [
            (first, page.sentence(1)), (second, page.sentence(2)),
        ])
        self.assertEqual(page.note_text, ['第一处放慢', '第二处放慢'])

    def test_v1_invalid_intake(self):
        invalid = self.browser.post(
            self.browser.get('/'), 'intake', manual='new', section='bad', text='有效句\n  \n末句',
        )
        self.assertEqual(invalid.status, 400)
        self.assertEqual(self.browser.get('/sections/new/bad').status, 404)
        with self.workshop.connect() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM manuals WHERE slug = ?', ('new',)).fetchone()[0], 0)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM sentences').fetchone()[0], 7)

    def test_v1_init_idempotent(self):
        changed, _ = self.replace()
        with_note, number = self.annotate(changed, changed.gap(2), P)
        edition = self.seal(with_note)
        with self.workshop.connect() as conn:
            before = read_sealed_edition(conn, edition)
        with self.workshop.connect() as conn:
            self.assertEqual(initialize_sample(conn), ())
        with self.workshop.connect() as conn:
            self.assertEqual(list_sections(conn), (
                SectionKey('workshop', 'reading'), SectionKey('workshop', 'practice'), SectionKey('workshop', 'empty'),
            ))
            self.assertEqual(read_sealed_edition(conn, edition), before)
        current = self.browser.get(READING)
        self.assertEqual(current.proof, with_note.proof)
        self.assertEqual(current.text, CHANGED)
        self.assertEqual([entry.number for entry in current.sentences], [entry.number for entry in changed.sentences])
        self.assertEqual([(entry.number, entry.text) for entry in current.notes], [(number, P)])
        self.assertEqual(self.browser.get(f'/editions/{edition}').note_text, [P])

    def test_v2_replacement(self):
        changed, _ = self.replace()
        self.assertEqual(changed.text, CHANGED)
        self.assertEqual(changed.sentences[-1].number, self.base.sentences[-1].number)
        between = changed.forms['annotate'].options['choice'][4]
        self.assertEqual(between[1], '第2句「请看第一页」与第3句「用手指找到标题」之间')
        self.assertEqual(changed.forms['annotate'].options['choice'][-1][1], '节末 · 第4句「我们一起读」后')

    def test_v2_historical_snapshot(self):
        prior, _ = self.annotate(self.base, self.base.sentence(1), P)
        changed, _ = self.replace(prior)
        archived = self.browser.get(f'/proofs/{prior.proof}')
        self.assertEqual(archived.status, 200)
        self.assertEqual(archived.text, ORIGINAL)
        self.assertEqual(archived.note_text, [P])
        self.assertEqual(archived.forms['annotate'].options, prior.forms['annotate'].options)
        self.assertEqual(archived.forms['annotate'].hidden, {'proof': str(prior.proof)})
        self.assertNotEqual(archived.gap(2), changed.gap(2))
        self.assertEqual(self.browser.get('/proofs/900000').status, 404)

    def test_v2_invalid_selection(self):
        reversed_range = self.browser.post(
            self.base, 'replace', start=self.base.sentence(3), end=self.base.sentence(2), text='无效',
        )
        self.assertEqual(reversed_range.status, 400)
        self.assertEqual(self.browser.get(READING).text, ORIGINAL)
        changed, first = self.replace()
        rejected = self.browser.post(
            self.base, 'replace', start=self.base.sentence(1), end=self.base.sentence(4), text='无效',
        )
        self.assertEqual(rejected.status, 409)
        current = self.browser.get(READING)
        self.assertEqual(current.proof, changed.proof)
        self.assertEqual(current.text, CHANGED)
        self.assertEqual([name for name in current.forms if name.startswith('withdraw-')], [f'withdraw-{first}'])
        with self.workshop.connect() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM replacements').fetchone()[0], 1)
