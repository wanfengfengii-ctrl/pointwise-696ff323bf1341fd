"""单层附读发行（RETURN-READING）端到端与规则回归。"""

import json
from pathlib import Path
import threading
import unittest

from proof.pages import WorkshopHTTPServer
from return_reading.plan import Route, solve_plan
from return_reading.store import count_issues, list_receipts, read_issue
from return_reading.token import decode_preview, encode_preview
from tests.http_fixture import Browser, QuietHandler, WorkshopCase

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = json.loads((ROOT / 'samples' / 'return_reading.json').read_text(encoding='utf-8'))


class ReturnReadingSetup(WorkshopCase):
    def create_return_sample(self):
        """按 samples/return_reading.json 经原网页建节、补注、签样，返回真实印样号与句编号。"""
        editions = {}
        for source in SAMPLE['sections']:
            section = source['section']
            page = self.browser.post(
                self.browser.get('/'), 'intake', manual=SAMPLE['manual'], section=section,
                text='\n'.join(source['sentences']),
            )
            self.assertEqual(page.status, 201, page.html)
            note = source.get('note')
            if note is not None:
                page = self.browser.post(page, 'annotate', choice=page.sentence(note['position']), text=note['text'])
                self.assertEqual(page.status, 201, page.html)
                self.assertEqual(page.receipt[0], 'placed')
            sealed = self.browser.post(page, 'seal')
            self.assertEqual(sealed.status, 201, sealed.html)
            self.assertEqual(sealed.receipt[0], 'sealed')
            number = sealed.receipt[1]
            printed = self.browser.get(f'/editions/{number}/print')
            self.assertEqual(printed.status, 200)
            ids = [entry.number for entry in printed.sentences]
            self.assertEqual(len(set(ids)), len(source['sentences']))
            editions[section] = {'number': number, 'ids': ids, 'text': printed.text, 'notes': printed.note_text}
        return editions

    def route_form(self, case, editions, *, papers=None, slips=None, routes=None):
        main = editions[case['main']]['ids']
        if routes is None:
            routes = [
                f"{main[entry - 1]} {editions[aside]['number']} {main[target - 1]}"
                for entry, aside, target in case['routes']
            ]
        return {
            'papers': str(case['papers'] if papers is None else papers),
            'slips': str(case['slips'] if slips is None else slips),
            'routes': '\n'.join(routes),
        }

    def preview(self, editions, case_index=0, **overrides):
        case = SAMPLE['cases'][case_index]
        main_number = editions[case['main']]['number']
        form = self.route_form(case, editions, **overrides)
        return self.browser.send(f'/editions/{main_number}/return-reading/preview', form)

    def issue(self, editions, case_index=0, **overrides):
        preview = self.preview(editions, case_index, **overrides)
        self.assertEqual(preview.status, 200, preview.html)
        token = preview.forms['issue'].hidden['preview']
        case = SAMPLE['cases'][case_index]
        main_number = editions[case['main']]['number']
        issued = self.browser.send(f'/editions/{main_number}/return-reading/issue', {'preview': token})
        self.assertEqual(issued.status, 201, issued.html)
        self.assertEqual(issued.receipt[0], 'issued')
        return issued.receipt[1], preview


class EntryPageTests(ReturnReadingSetup):
    def test_entry_link_and_form(self):
        editions = self.create_return_sample()
        main_number = editions['main']['number']
        collection = self.browser.get(f'/editions/{main_number}')
        self.assertEqual(collection.status, 200)
        self.assertIn(f'/editions/{main_number}/return-reading', collection.html)
        page = self.browser.get(f'/editions/{main_number}/return-reading')
        self.assertEqual(page.status, 200)
        self.assertIn('id="return-preview"', page.html)
        self.assertIn('name="papers"', page.html)
        self.assertIn('name="slips"', page.html)
        self.assertIn('name="routes"', page.html)
        for sentence_id in editions['main']['ids']:
            self.assertIn(f'data-sentence="{sentence_id}"', page.html)
        self.assertIn(f'附样印样号 {editions["aside-a"]["number"]}', page.html)
        self.assertIn(f'附样印样号 {editions["aside-b"]["number"]}', page.html)

    def test_unknown_main_404(self):
        self.assertEqual(self.browser.get('/editions/900000/return-reading').status, 404)


class SampleMatrixTests(ReturnReadingSetup):
    def test_all_sample_cases(self):
        editions = self.create_return_sample()
        issue_numbers = []
        for index, case in enumerate(SAMPLE['cases']):
            preview = self.preview(editions, index)
            if case['issuable']:
                self.assertEqual(preview.status, 200, f'{case["name"]}: {preview.html}')
                token = preview.forms['issue'].hidden['preview']
                main_number = editions[case['main']]['number']
                issued = self.browser.send(
                    f'/editions/{main_number}/return-reading/issue', {'preview': token})
                self.assertEqual(issued.status, 201, f'{case["name"]}: {issued.html}')
                self.assertEqual(issued.receipt[0], 'issued')
                issue_numbers.append(issued.receipt[1])
                with self.workshop.connect() as conn:
                    plan = read_issue(conn, issued.receipt[1]).plan
                self.assertLessEqual(plan.paper_usage, case['papers'])
                self.assertLessEqual(plan.slip_usage, case['slips'])
                page = self.browser.get(f'/return-readings/{issued.receipt[1]}')
                self.assertEqual(page.status, 200)
                self.assertIn('id="return-report"', page.html)
            else:
                self.assertEqual(preview.status, 409, f'{case["name"]} 应无解')
                self.assertIn('没有可行安排', preview.html)
        with self.workshop.connect() as conn:
            self.assertEqual(count_issues(conn), 4)
        self.assertEqual(issue_numbers, [1, 2, 3, 4])

    def test_unsolvable_creates_nothing_and_direct_issue_token_still_revalidates(self):
        editions = self.create_return_sample()
        preview = self.preview(editions, 2)  # 一纸零条
        self.assertEqual(preview.status, 409)
        with self.workshop.connect() as conn:
            self.assertEqual(count_issues(conn), 0)
        # 额度为 0 张附纸也必然无解
        main = editions['main']
        routes = '\n'.join([
            f"{main['ids'][0]} {editions['aside-a']['number']} {main['ids'][1]}",
            f"{main['ids'][2]} {editions['aside-a']['number']} {main['ids'][3]}",
        ])
        zero_paper = self.browser.send(
            f"/editions/{main['number']}/return-reading/preview",
            {'papers': '0', 'slips': '1', 'routes': routes})
        self.assertEqual(zero_paper.status, 409)
        with self.workshop.connect() as conn:
            self.assertEqual(count_issues(conn), 0)


class PlanRuleTests(unittest.TestCase):
    def test_canonical_sample_arrangements(self):
        # 一纸一条：纸固定第 2 句，条回第 4 句，第二入口共纸加条
        plan = solve_plan(1, 1, 1, (
            Route(1, 8, 3, 9), Route(2, 10, 3, 11)))
        self.assertEqual([(p.no, p.aside, p.fixed) for p in plan.papers], [(1, 3, 9)])
        self.assertEqual([(s.no, s.ret) for s in plan.slips], [(1, 11)])
        self.assertEqual(
            [(a.row, a.paper, a.slip) for a in plan.assignments],
            [(1, 1, None), (2, 1, 1)])
        # 两纸零条：同附样两个不同固定回位，各一张纸
        plan = solve_plan(1, 2, 0, (
            Route(1, 8, 3, 9), Route(2, 10, 3, 11)))
        self.assertEqual([p.fixed for p in plan.papers], [9, 11])
        self.assertEqual([a.paper for a in plan.assignments], [1, 2])
        # 一纸零条但两入口同回第 4 句：一纸固定即可
        plan = solve_plan(1, 1, 0, (
            Route(1, 8, 3, 11), Route(2, 10, 3, 11)))
        self.assertEqual(len(plan.papers), 1)
        self.assertEqual(plan.papers[0].fixed, 11)
        self.assertEqual([a.paper for a in plan.assignments], [1, 1])
        # 长案两纸一条：同条跨两稿分配到同一回位
        plan = solve_plan(2, 2, 1, (
            Route(1, 12, 3, 13), Route(2, 14, 3, 15),
            Route(3, 16, 4, 15), Route(4, 18, 4, 17)))
        self.assertEqual((plan.paper_usage, plan.slip_usage), (2, 1))
        shared = [a for a in plan.assignments if a.slip == 1]
        self.assertEqual(sorted(a.aside for a in shared), [3, 4])
        self.assertEqual(sorted(a.paper for a in shared), [1, 2])

    def test_search_is_complete_for_tight_quota(self):
        # 三个回位、两种附样；P=2 S=1 只能用一条覆盖共享回位 r2
        routes = (
            Route(1, 1, 10, 100), Route(2, 2, 10, 200),
            Route(3, 3, 20, 200), Route(4, 4, 20, 300),
        )
        plan = solve_plan(1, 2, 1, routes)
        self.assertLessEqual(plan.paper_usage, 2)
        self.assertLessEqual(plan.slip_usage, 1)
        self.assertEqual(plan.slips[0].ret, 200)
        # P 少于附样种数直接无解
        with self.assertRaises(Exception):
            solve_plan(1, 1, 5, routes)


class PrintAndReturnTests(ReturnReadingSetup):
    def setUp(self):
        super().setUp()
        self.editions = self.create_return_sample()
        self.issue_number, self.preview_page = self.issue(self.editions, 0)
        self.main_ids = self.editions['main']['ids']

    def test_piece_prints_carry_actual_content_and_markers(self):
        issue = self.issue_number
        paper = self.browser.get(f'/return-readings/{issue}/papers/1/print')
        self.assertEqual(paper.status, 200)
        self.assertEqual(paper.text, self.editions['aside-a']['text'])
        self.assertEqual(paper.note_text, self.editions['aside-a']['notes'])
        self.assertIn(f'data-return="{self.main_ids[1]}"', paper.html)
        self.assertIn('第2句「继续读」', paper.html)
        slip = self.browser.get(f'/return-readings/{issue}/slips/1/print')
        self.assertEqual(slip.status, 200)
        self.assertIn(f'data-return="{self.main_ids[3]}"', slip.html)
        self.assertIn('第4句「继续读」', slip.html)
        table = self.browser.get(f'/return-readings/{issue}/print')
        self.assertEqual(table.status, 200)
        self.assertIn('id="collection-table"', table.html)

    def test_unknown_lookup_numbers_404(self):
        self.assertEqual(self.browser.get('/return-readings/900000').status, 404)
        self.assertEqual(self.browser.get('/return-readings/900000/print').status, 404)
        self.assertEqual(self.browser.get(f'/return-readings/{self.issue_number}/papers/99/print').status, 404)
        self.assertEqual(self.browser.get(f'/return-readings/{self.issue_number}/slips/99/print').status, 404)
        self.assertEqual(self.browser.get('/return-receipts/900000').status, 404)

    def test_return_rejection_then_success_and_receipt(self):
        path = f'/return-readings/{self.issue_number}/returns'
        entry = self.main_ids[2]      # 第二处停一停（第 3 句）
        correct_return = self.main_ids[3]  # 第 4 句
        same_text_other = self.main_ids[1]  # 第 2 句，同为「继续读」

        # 漏填回条号（该入口原领条 1）
        denied = self.browser.send(path, {'entry': str(entry), 'paper': '1', 'slip': '',
                                          'actual': str(correct_return)})
        self.assertEqual(denied.status, 409)
        self.assertIn('漏填回条号', denied.html)
        # 正确纸件报到另一处同文句
        denied = self.browser.send(path, {'entry': str(entry), 'paper': '1', 'slip': '1',
                                          'actual': str(same_text_other)})
        self.assertEqual(denied.status, 409)
        self.assertIn('回位不符', denied.html)
        # 多报回条（第一入口原领件无条）
        denied = self.browser.send(path, {'entry': str(self.main_ids[0]), 'paper': '1', 'slip': '1',
                                          'actual': str(self.main_ids[1])})
        self.assertEqual(denied.status, 409)
        self.assertIn('多报回条', denied.html)
        # 不属于本发行的入口句
        denied = self.browser.send(path, {'entry': str(self.main_ids[1]), 'paper': '1', 'slip': '',
                                          'actual': str(self.main_ids[1])})
        self.assertEqual(denied.status, 409)
        self.assertIn('原领件表', denied.html)
        with self.workshop.connect() as conn:
            self.assertEqual(list_receipts(conn, self.issue_number), ())

        # 正确申报有条入口
        ok = self.browser.send(path, {'entry': str(entry), 'paper': '1', 'slip': '1',
                                      'actual': str(correct_return)})
        self.assertEqual(ok.status, 201, ok.html)
        self.assertEqual(ok.receipt[0], 'returned')
        receipt_number = ok.receipt[1]
        receipt_page = self.browser.get(f'/return-receipts/{receipt_number}')
        self.assertEqual(receipt_page.status, 200)
        self.assertIn('data-matched="true"', receipt_page.html)
        self.assertIn(f'data-return="{entry}"', receipt_page.html)
        self.assertIn(f'data-return="{correct_return}"', receipt_page.html)
        self.assertIn('<span data-aside>3</span>', receipt_page.html)

        # 只领附纸的入口，slip 留空
        ok2 = self.browser.send(path, {'entry': str(self.main_ids[0]), 'paper': '1', 'slip': '',
                                       'actual': str(self.main_ids[1])})
        self.assertEqual(ok2.status, 201, ok2.html)
        self.assertEqual(ok2.receipt[0], 'returned')
        paper_receipt = self.browser.get(f'/return-receipts/{ok2.receipt[1]}')
        self.assertIn('；无回条', paper_receipt.html)
        with self.workshop.connect() as conn:
            receipts = list_receipts(conn, self.issue_number)
            self.assertEqual([r.number for r in receipts], [receipt_number, ok2.receipt[1]])
            self.assertEqual(receipts[0].snapshot['aside'], 3)

    def test_paper_swap_on_two_paper_issue(self):
        issue_two, _ = self.issue(self.editions, 1)  # 两纸零条
        path = f'/return-readings/{issue_two}/returns'
        # 第一入口原领纸 1，报成纸 2
        denied = self.browser.send(path, {
            'entry': str(self.main_ids[0]), 'paper': '2', 'slip': '',
            'actual': str(self.main_ids[1])})
        self.assertEqual(denied.status, 409)
        self.assertIn('纸件串用', denied.html)
        with self.workshop.connect() as conn:
            self.assertEqual(list_receipts(conn, issue_two), ())

    def test_field_and_reference_errors(self):
        preview_path = f"/editions/{self.editions['main']['number']}/return-reading/preview"
        base = {'papers': '1', 'slips': '1',
                'routes': f"{self.main_ids[0]} {self.editions['aside-a']['number']} {self.main_ids[1]}"}
        # 非法额度
        bad = self.browser.send(preview_path, {**base, 'papers': '-1'})
        self.assertEqual(bad.status, 400)
        bad = self.browser.send(preview_path, {**base, 'slips': 'x'})
        self.assertEqual(bad.status, 400)
        # 行格式错误 / 空路由
        bad = self.browser.send(preview_path, {**base, 'routes': '1 2'})
        self.assertEqual(bad.status, 400)
        bad = self.browser.send(preview_path, {**base, 'routes': '   \n  '})
        self.assertEqual(bad.status, 400)
        # 重复入口
        dup = '\n'.join([
            f"{self.main_ids[0]} {self.editions['aside-a']['number']} {self.main_ids[1]}",
            f"{self.main_ids[0]} {self.editions['aside-a']['number']} {self.main_ids[3]}",
        ])
        bad = self.browser.send(preview_path, {**base, 'routes': dup})
        self.assertEqual(bad.status, 400)
        self.assertIn('重复', bad.html)
        # 句次不属于主样（用附样句子 id）
        foreign = f"{self.editions['aside-a']['ids'][0]} {self.editions['aside-a']['number']} {self.main_ids[1]}"
        bad = self.browser.send(preview_path, {**base, 'routes': foreign})
        self.assertEqual(bad.status, 400)
        # 未知附样印样 -> 404
        unknown_aside = f"{self.main_ids[0]} 900000 {self.main_ids[1]}"
        missing = self.browser.send(preview_path, {**base, 'routes': unknown_aside})
        self.assertEqual(missing.status, 404)
        # 核回报错：非数字编号 / 缺字段
        returns_path = f'/return-readings/{self.issue_number}/returns'
        bad = self.browser.send(returns_path, {'entry': 'abc', 'paper': '1', 'slip': '',
                                               'actual': str(self.main_ids[1])})
        self.assertEqual(bad.status, 400)
        bad = self.browser.send(returns_path, {'entry': str(self.main_ids[0]), 'paper': '1',
                                               'actual': str(self.main_ids[1])})
        self.assertEqual(bad.status, 400)

    def test_cross_manual_aside_conflict(self):
        other = self.browser.post(
            self.browser.get('/'), 'intake', manual='other-book', section='side',
            text='另一册的附读稿。\n第二句。')
        self.assertEqual(other.status, 201, other.html)
        sealed = self.browser.post(other, 'seal')
        self.assertEqual(sealed.status, 201, sealed.html)
        other_number = sealed.receipt[1]
        route = f"{self.main_ids[0]} {other_number} {self.main_ids[1]}"
        denied = self.browser.send(
            f"/editions/{self.editions['main']['number']}/return-reading/preview",
            {'papers': '1', 'slips': '0', 'routes': route})
        self.assertEqual(denied.status, 409)
        self.assertIn('不同册', denied.html)

    def test_confirmation_token_tamper(self):
        issue_path = f"/editions/{self.editions['main']['number']}/return-reading/issue"
        garbage = self.browser.send(issue_path, {'preview': 'not-a-token'})
        self.assertEqual(garbage.status, 400)
        preview = self.preview(self.editions, 0)
        token = preview.forms['issue'].hidden['preview']
        body, signature = token.split('.')
        tampered = f'{body}.{"0" * len(signature)}'
        denied = self.browser.send(issue_path, {'preview': tampered})
        self.assertEqual(denied.status, 409)
        # 合法 token 可正常解码并重新校验
        data = decode_preview(token)
        self.assertEqual(data['m'], self.editions['main']['number'])
        self.assertEqual(len(data['r']), 2)
        self.assertEqual(encode_preview(data['m'], data['p'], data['s'],
                                        [Route(i + 1, *row) for i, row in enumerate(data['r'])]), token)


class ReopenPersistenceTests(ReturnReadingSetup):
    def test_reopen_same_database_reprints_and_receipts(self):
        editions = self.create_return_sample()
        issue, _ = self.issue(editions, 0)
        main_ids = editions['main']['ids']
        path = f'/return-readings/{issue}/returns'
        ok = self.browser.send(path, {
            'entry': str(main_ids[2]), 'paper': '1', 'slip': '1', 'actual': str(main_ids[3])})
        self.assertEqual(ok.status, 201, ok.html)
        receipt = ok.receipt[1]
        targets = [
            f'/return-readings/{issue}',
            f'/return-readings/{issue}/print',
            f'/return-readings/{issue}/papers/1/print',
            f'/return-readings/{issue}/slips/1/print',
            f'/return-receipts/{receipt}',
            f'/editions/{editions["main"]["number"]}/print',
        ]
        before = {target: self.browser.get(target).html for target in targets}

        # 模拟重开服务：同一数据库启动第二个服务实例。
        server = WorkshopHTTPServer(('127.0.0.1', 0), self.workshop.database, QuietHandler)
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        thread.start()

        def stop_second_server():
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        self.addCleanup(stop_second_server)
        reopened = Browser(f'http://127.0.0.1:{server.server_port}')
        for target, html in before.items():
            page = reopened.get(target)
            self.assertEqual(page.status, 200, target)
            self.assertEqual(page.html, html, f'重开后 {target} 内容变化')
        with self.workshop.connect() as conn:
            stored = read_issue(conn, issue)
            self.assertEqual(stored.plan.assignments[1].slip, 1)
            receipts = list_receipts(conn, issue)
            self.assertEqual([r.number for r in receipts], [receipt])


if __name__ == '__main__':
    unittest.main()
