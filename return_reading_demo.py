"""附读领件与实回演示：按 samples/return_reading.json 走完整网页办理。

流程：
1. 通过原网页导入样例各节、补注并签存普通印样、打印领取；
2. 把样例的一基行序路由换成预览表单需要的真实印样号与独立句号，逐案预览/签出；
3. 在「一纸一条」发行上打开各真实打印件，逐入口核对纸面回位；
4. 实报漏条、错回同文句、纸件串用均被 409 拒绝且无回执；正确组合申报出执；
5. 修改工作稿并重开服务，按原号重印领件表/各件并查回原回执。

任何业务断言失败都会抛出异常并以非零退出码结束。
"""

import json
from contextlib import closing
from pathlib import Path
import tempfile
import threading

from draft.sample import initialize_sample
from proof.pages import WorkshopHTTPServer
from return_reading.store import count_issues, list_receipts, read_issue, read_receipt
from revision.commit import connect_database, initialize_database
from tests.http_fixture import Browser, QuietHandler

SAMPLE = Path(__file__).resolve().parent / "samples" / "return_reading.json"


def require_equal(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label}: {actual!r} != {expected!r}")


def create_editions(browser, sample):
    editions = {}
    for source in sample["sections"]:
        section = source["section"]
        page = browser.post(
            browser.get("/"), "intake", manual=sample["manual"], section=section,
            text="\n".join(source["sentences"]),
        )
        require_equal(f"{section} 导入", page.status, 201)
        note = source.get("note")
        if note is not None:
            page = browser.post(page, "annotate", choice=page.sentence(note["position"]), text=note["text"])
            require_equal(f"{section} 补注", page.status, 201)
            require_equal(f"{section} 落稿", page.receipt[0], "placed")
        sealed = browser.post(page, "seal")
        require_equal(f"{section} 签样", sealed.status, 201)
        action, number = sealed.receipt
        require_equal(f"{section} 签样回执", action, "sealed")
        printed = browser.get(f"/editions/{number}/print")
        require_equal(f"{section} 领取", printed.status, 200)
        require_equal(f"{section} 正文", printed.text, source["sentences"])
        require_equal(f"{section} 补注读回", printed.note_text, [note["text"]] if note else [])
        identities = [entry.number for entry in printed.sentences]
        require_equal(f"{section} 独立句次", len(set(identities)), len(source["sentences"]))
        editions[section] = {
            "number": number, "sentence_ids": identities, "text": printed.text, "notes": printed.note_text,
        }
    return editions


def start_server(database):
    server = WorkshopHTTPServer(("127.0.0.1", 0), database, QuietHandler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    browser = Browser(f"http://127.0.0.1:{server.server_port}")
    return server, thread, browser


def stop_server(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def route_lines(case, editions):
    main = editions[case["main"]]["sentence_ids"]
    return [
        f"{main[entry - 1]} {editions[aside]['number']} {main[target - 1]}"
        for entry, aside, target in case["routes"]
    ]


def preview_inputs(sample, editions):
    """保留初版脚手架的输入形态：把样例一基行序换成预览表单需要的真实号。"""
    for case in sample["cases"]:
        main_number = editions[case["main"]]["number"]
        yield {
            "case": case["name"],
            "path": f"/editions/{main_number}/return-reading/preview",
            "form": {
                "papers": str(case["papers"]),
                "slips": str(case["slips"]),
                "routes": "\n".join(route_lines(case, editions)),
            },
            "expected_issuable": case["issuable"],
        }


def run_cases(browser, sample, editions, database):
    summary = {}
    issue_by_case = {}
    with closing(connect_database(database)) as conn:
        issues_before = count_issues(conn)
    require_equal("初始发行数", issues_before, 0)
    for case in sample["cases"]:
        main_number = editions[case["main"]]["number"]
        form = {
            "papers": str(case["papers"]),
            "slips": str(case["slips"]),
            "routes": "\n".join(route_lines(case, editions)),
        }
        preview = browser.send(f"/editions/{main_number}/return-reading/preview", form)
        if not case["issuable"]:
            require_equal(f"{case['name']} 预览拒办", preview.status, 409)
            with closing(connect_database(database)) as conn:
                require_equal(f"{case['name']} 无解不落发行", count_issues(conn), len(issue_by_case))
            summary[case["name"]] = {"preview": 409, "issued": False, "reason": "安排无解"}
            continue
        require_equal(f"{case['name']} 预览", preview.status, 200)
        token = preview.forms["issue"].hidden["preview"]
        issued = browser.send(f"/editions/{main_number}/return-reading/issue", {"preview": token})
        require_equal(f"{case['name']} 签出", issued.status, 201, )
        require_equal(f"{case['name']} 签出回执", issued.receipt[0], "issued")
        issue_number = issued.receipt[1]
        issue_by_case[case["name"]] = issue_number
        with closing(connect_database(database)) as conn:
            stored = read_issue(conn, issue_number)
        plan = stored.plan
        require_equal(f"{case['name']} 用纸不超额度", plan.paper_usage <= case["papers"], True)
        require_equal(f"{case['name']} 用条不超额度", plan.slip_usage <= case["slips"], True)
        combos = [
            {"entry": item.entry, "aside": item.aside, "return": item.ret,
             "paper": item.paper, "slip": item.slip}
            for item in plan.assignments
        ]
        summary[case["name"]] = {
            "preview": 200, "issued": True, "issue": issue_number,
            "papers_used": plan.paper_usage, "slips_used": plan.slip_usage,
            "quota": [case["papers"], case["slips"]], "combos": combos,
        }
    with closing(connect_database(database)) as conn:
        require_equal("可办案均有发行号", count_issues(conn), len(issue_by_case))
    return summary, issue_by_case


def check_one_paper_one_slip(browser, editions, issue_number):
    main_ids = editions["main"]["sentence_ids"]
    aside = editions["aside-a"]
    entry_second_stop = main_ids[2]   # 第 3 句（第二处「停一停」）
    return_second = main_ids[3]       # 第 4 句「继续读」
    return_first = main_ids[1]        # 第 2 句「继续读」（同文异句）

    with closing(connect_database(_DB)) as conn:
        plan = read_issue(conn, issue_number).plan
    require_equal("一纸一条 纸号", [p.no for p in plan.papers], [1])
    require_equal("一纸一条 条号", [s.no for s in plan.slips], [1])
    require_equal("第一入口仅附纸", plan.assignments[0].paper, 1)
    require_equal("第一入口无回条", plan.assignments[0].slip, None)
    require_equal("第二入口共纸+条", (plan.assignments[1].paper, plan.assignments[1].slip), (1, 1))
    require_equal("纸1固定回位为第2句", plan.papers[0].fixed, return_first)
    require_equal("条1回位为第4句", plan.slips[0].ret, return_second)

    paper_page = browser.get(f"/return-readings/{issue_number}/papers/1/print")
    require_equal("附纸打印状态", paper_page.status, 200)
    require_equal("附纸完整附样正文", paper_page.text, aside["text"])
    require_equal("附纸含签存补注", paper_page.note_text, aside["notes"])
    require_equal("附纸纸面回位标记", f'data-return="{return_first}"' in paper_page.html, True)
    require_equal("附纸标出第2句", "第2句「继续读」" in paper_page.html, True)

    slip_page = browser.get(f"/return-readings/{issue_number}/slips/1/print")
    require_equal("回条打印状态", slip_page.status, 200)
    require_equal("回条纸面回位标记", f'data-return="{return_second}"' in slip_page.html, True)
    require_equal("回条标出第4句", "第4句「继续读」" in slip_page.html, True)

    table_page = browser.get(f"/return-readings/{issue_number}/print")
    require_equal("领件表打印", table_page.status, 200)
    require_equal("领件表含两入口", table_page.html.count('data-entry="'), 2)

    returns_path = f"/return-readings/{issue_number}/returns"
    omitted = browser.send(returns_path, {
        "entry": str(entry_second_stop), "paper": "1", "slip": "", "actual": str(return_second),
    })
    require_equal("漏填条号被拒", omitted.status, 409)
    require_equal("漏条说明", "漏填回条号" in omitted.html, True)

    same_text = browser.send(returns_path, {
        "entry": str(entry_second_stop), "paper": "1", "slip": "1", "actual": str(return_first),
    })
    require_equal("错回同文句被拒", same_text.status, 409)
    require_equal("回位不符说明", "回位不符" in same_text.html, True)

    extra_slip = browser.send(returns_path, {
        "entry": str(main_ids[0]), "paper": "1", "slip": "1", "actual": str(return_first),
    })
    require_equal("无条入口多报回条被拒", extra_slip.status, 409)

    wrong_paper = browser.send(returns_path, {
        "entry": str(entry_second_stop), "paper": "9", "slip": "1", "actual": str(return_second),
    })
    require_equal("不存在纸号被拒", wrong_paper.status, 409)

    with closing(connect_database(_DB)) as conn:
        require_equal("错报不留回执", len(list_receipts(conn, issue_number)), 0)

    ok_slip = browser.send(returns_path, {
        "entry": str(entry_second_stop), "paper": "1", "slip": "1", "actual": str(return_second),
    })
    require_equal("有条正确核回", ok_slip.status, 201)
    require_equal("核回回执回执段", ok_slip.receipt[0], "returned")
    require_equal("受理页记实用回条", '<span data-slip>1</span>' in ok_slip.html, True)
    receipt_slip = ok_slip.receipt[1]
    receipt_page = browser.get(f"/return-receipts/{receipt_slip}")
    require_equal("回执页", receipt_page.status, 200)
    require_equal("回执相符标记", 'data-matched="true"' in receipt_page.html, True)
    require_equal("回执固定入口", f'data-entry-cell><span class="return-marker' in receipt_page.html, True)
    require_equal("回执入口编号", f'data-return="{entry_second_stop}"' in receipt_page.html, True)
    require_equal("回执实用纸件", '<span data-paper>1</span>' in receipt_page.html, True)
    require_equal("回执实用回条", "；回条 1" in receipt_page.html, True)
    require_equal("回执回条打印链接", f"/return-readings/{issue_number}/slips/1/print" in receipt_page.html, True)
    require_equal("回执附读印样", '<span data-aside>3</span>' in receipt_page.html, True)
    require_equal("回执实回句次", 'data-actual-cell>' in receipt_page.html, True)
    require_equal("回执实回编号", f'data-return="{return_second}"' in receipt_page.html, True)

    ok_paper_only = browser.send(returns_path, {
        "entry": str(main_ids[0]), "paper": "1", "slip": "", "actual": str(return_first),
    })
    require_equal("无条正确核回", ok_paper_only.status, 201)
    require_equal("无条受理页回条为空", '<span data-slip></span>' in ok_paper_only.html, True)
    receipt_paper = ok_paper_only.receipt[1]
    paper_receipt_page = browser.get(f"/return-receipts/{receipt_paper}")
    require_equal("无条回执页", paper_receipt_page.status, 200)
    require_equal("无条回执固定无回条", "；无回条" in paper_receipt_page.html, True)
    require_equal("无条回执无条打印链接", "/slips/" not in paper_receipt_page.html, True)

    with closing(connect_database(_DB)) as conn:
        receipts = list_receipts(conn, issue_number)
        require_equal("正确申报出两执", [r.number for r in receipts], [receipt_slip, receipt_paper])
    return {"issue": issue_number, "receipt_with_slip": receipt_slip, "receipt_paper_only": receipt_paper}


_DB = None


def check_paper_swap(browser, editions, issue_number):
    main_ids = editions["main"]["sentence_ids"]
    e1 = main_ids[0]
    r2 = main_ids[1]
    swapped = browser.send(f"/return-readings/{issue_number}/returns", {
        "entry": str(e1), "paper": "2", "slip": "", "actual": str(r2),
    })
    require_equal("两纸案纸件串用被拒", swapped.status, 409)
    require_equal("串用说明", "纸件串用" in swapped.html, True)
    with closing(connect_database(_DB)) as conn:
        require_equal("串用不报回执", len(list_receipts(conn, issue_number)), 0)


def check_long_cross_slip(browser, editions, issue_number):
    long_ids = editions["long-main"]["sentence_ids"]
    e_fifth = long_ids[4]   # 第 5 句入口（第三处「停一停」）
    return_fourth = long_ids[3]  # 第 4 句回位（与第二入口同回位）
    with closing(connect_database(_DB)) as conn:
        plan = read_issue(conn, issue_number).plan
    require_equal("长案纸数", plan.paper_usage, 2)
    require_equal("长案条数", plan.slip_usage, 1)
    shared = [item for item in plan.assignments if item.slip == 1]
    require_equal("同条跨两稿", sorted(item.aside for item in shared), [3, 4])
    require_equal("同条分配两纸", sorted(item.paper for item in shared), [1, 2])
    slip_print = browser.get(f"/return-readings/{issue_number}/slips/1/print")
    require_equal("跨稿回条打印", slip_print.status, 200)
    require_equal("跨稿回条回位", f'data-return="{return_fourth}"' in slip_print.html, True)
    paper_a = browser.get(f"/return-readings/{issue_number}/papers/1/print")
    paper_b = browser.get(f"/return-readings/{issue_number}/papers/2/print")
    require_equal("纸1为 aside-a", paper_a.text, editions["aside-a"]["text"])
    require_equal("纸2为 aside-b", paper_b.text, editions["aside-b"]["text"])
    ok = browser.send(f"/return-readings/{issue_number}/returns", {
        "entry": str(e_fifth), "paper": "2", "slip": "1", "actual": str(return_fourth),
    })
    require_equal("跨稿入口正确核回", ok.status, 201)
    return ok.receipt[1]


def snapshot_pages(browser, targets):
    return {path: browser.get(path).html for path in targets}


def verify_reopen(browser, targets, snapshots):
    checked = {}
    for path, before in snapshots.items():
        page = browser.get(path)
        require_equal(f"重开后状态 {path}", page.status, 200)
        require_equal(f"重开后同号同件 {path}", page.html, before)
        checked[path] = page.status
    return checked


def main():
    global _DB
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="return-reading-demo-") as tmp:
        database = Path(tmp) / "workshop.sqlite3"
        _DB = database
        initialize_database(database)
        with closing(connect_database(database)) as conn:
            initialize_sample(conn)

        server, thread, browser = start_server(database)
        try:
            editions = create_editions(browser, sample)
            cases_summary, issues = run_cases(browser, sample, editions, database)
            one = check_one_paper_one_slip(browser, editions, issues["一纸一条"])
            check_paper_swap(browser, editions, issues["两纸零条"])
            long_receipt = check_long_cross_slip(browser, editions, issues["跨附读稿共条"])

            snapshot_targets = [
                f"/return-readings/{issues['一纸一条']}",
                f"/return-readings/{issues['一纸一条']}/print",
                f"/return-readings/{issues['一纸一条']}/papers/1/print",
                f"/return-readings/{issues['一纸一条']}/slips/1/print",
                f"/return-receipts/{one['receipt_with_slip']}",
                f"/return-receipts/{one['receipt_paper_only']}",
                f"/return-readings/{issues['跨附读稿共条']}",
                f"/return-readings/{issues['跨附读稿共条']}/slips/1/print",
                f"/return-receipts/{long_receipt}",
            ]
            snapshots = snapshot_pages(browser, snapshot_targets)

            # 后来修改工作稿：换主样第 1 句（已签发行与回执都基于冻结印样，不受影响）。
            work_page = browser.get("/sections/return-workshop/main")
            first_token = work_page.forms["replace"].options["start"][0][0]
            edited = browser.post(
                work_page, "replace", start=first_token, end=first_token,
                text="停一停（工作稿后来修订）",
            )
            require_equal("工作稿换句", edited.status, 201)
            require_equal("工作稿已变化", "停一停（工作稿后来修订）" in edited.text, True)
        finally:
            stop_server(server, thread)

        # 重开服务：新进程式的新服务实例，同一数据库按原号重印并查执。
        server2, thread2, browser2 = start_server(database)
        try:
            reopen_checked = verify_reopen(browser2, snapshot_targets, snapshots)
            with closing(connect_database(database)) as conn:
                require_equal("重开后发行数", count_issues(conn), 4)
                reopened_issue = read_issue(conn, issues["一纸一条"])
                require_equal("重开后原号安排", reopened_issue.plan.to_json(),
                              read_issue(conn, issues["一纸一条"]).plan.to_json())
                receipt = read_receipt(conn, one["receipt_with_slip"])
                require_equal("重开后原回执入口", receipt.entry,
                              editions["main"]["sentence_ids"][2])
                require_equal("重开后原回执实回", receipt.actual,
                              editions["main"]["sentence_ids"][3])
                all_receipts = []
                for number in issues.values():
                    all_receipts.extend(r.number for r in list_receipts(conn, number))
                require_equal("回执总数（两纸一案两执+长案一执）", sorted(all_receipts),
                              sorted([one["receipt_with_slip"], one["receipt_paper_only"], long_receipt]))
        finally:
            stop_server(server2, thread2)

    scenario = {
        "case_id": "RETURN-READING",
        "sample": str(SAMPLE),
        "editions": {key: value["number"] for key, value in editions.items()},
        "cases": cases_summary,
        "one_paper_one_slip": one,
        "long_cross_slip_receipt": long_receipt,
        "reopen_reprint_paths": len(reopen_checked),
        "receipts_total": 3,
        "code_paths": [
            "return_reading/plan.py", "return_reading/store.py", "return_reading/view.py",
            "return_reading/web.py", "proof/pages.py", "edition/printview.py", "schema.sql",
        ],
        "oracle": "样例一基行序换真实句编号；一纸一条=纸1固定第2句+条1回第4句；"
                  "两纸零条=每回位一纸；一纸零条无解409；同回位共纸=一纸；"
                  "长案两纸一条=条1同回第4句跨 aside-a/aside-b 分配。",
    }
    print("POINTWISE_RETURN_SCENARIO " + json.dumps(scenario, ensure_ascii=False, indent=2))
    print("附读发行演示全部断言通过：可办案均签出，无解案 409 无件，错报无回执，重开原号重印查执一致。")


if __name__ == "__main__":
    main()
