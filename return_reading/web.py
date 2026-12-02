"""附读发行的 HTTP 办理函数（由 proof.pages 路由调用）。

所有函数返回 ``(status, html)``；业务错误沿用 ``draft.sections`` 的
``NotFound`` / ``Conflict`` 与 ``ValueError``，由统一处理器映射为 404/409/400。
"""

import sqlite3

from draft.sections import Conflict, NotFound
from edition.readback import read_sealed_edition
from return_reading.plan import (
    Route,
    parse_id,
    parse_quota,
    parse_routes_text,
    solve_plan,
)
from return_reading.store import Receipt, create_issue, create_receipt, read_issue
from return_reading.token import decode_preview, encode_preview
from return_reading import view


def _validate_asides(conn: sqlite3.Connection, main, routes: tuple[Route, ...]) -> None:
    """附样必须是存在的已签印样且与主印样同册；未知印样 404，异册 409。"""
    manual = main.payload.key.manual
    for route in routes:
        aside = read_sealed_edition(conn, route.aside)
        if aside.payload.key.manual != manual:
            raise Conflict(
                f'附样印样 {route.aside} 属于册「{aside.payload.key.manual}」，'
                f'与主印样 {main.number} 所在册「{manual}」不同册，不能作为本轮附读样。'
            )


def render_return_entry_page(conn: sqlite3.Connection, main_number: int) -> str:
    return view.render_entry_page(conn, main_number)


def preview_return_reading(
    conn: sqlite3.Connection, main_number: int, form: dict[str, str],
) -> tuple[int, str]:
    main = read_sealed_edition(conn, main_number)
    paper_quota = parse_quota(form['papers'], '当班附纸额度')
    slip_quota = parse_quota(form['slips'], '当班回条额度')
    main_ids = frozenset(sentence.id for sentence in main.payload.sentences)
    routes = parse_routes_text(form['routes'], main_number, main_ids)
    _validate_asides(conn, main, routes)
    plan = solve_plan(main_number, paper_quota, slip_quota, routes)
    token = encode_preview(main_number, paper_quota, slip_quota, routes)
    return 200, view.render_preview_page(conn, main_number, plan, token)


def confirm_issue(conn: sqlite3.Connection, token: str) -> tuple[int, str]:
    data = decode_preview(token)
    main_number = data['m']
    paper_quota = data['p']
    slip_quota = data['s']
    main = read_sealed_edition(conn, main_number)
    main_ids = frozenset(sentence.id for sentence in main.payload.sentences)

    routes: list[Route] = []
    seen_entries: set[int] = set()
    for row_index, (entry, aside, ret) in enumerate(data['r'], 1):
        if entry not in main_ids or ret not in main_ids:
            raise ValueError(f'预览确认值中的句次不属于主印样 {main_number}')
        if entry in seen_entries:
            raise ValueError(f'预览确认值中的入口句编号 {entry} 重复')
        seen_entries.add(entry)
        routes.append(Route(row=row_index, entry=entry, aside=aside, ret=ret))
    routes_tuple = tuple(routes)
    _validate_asides(conn, main, routes_tuple)

    # 重新求解：确认值只绑定所见请求，落号安排以当前确定性求解为准，
    # 与预览页展示的规范安排一致；若额度/数据已无法兑现则 409 且不落件。
    plan = solve_plan(main_number, paper_quota, slip_quota, routes_tuple)
    issue_number = create_issue(conn, plan)
    return 201, view.render_issued_page(conn, issue_number, plan)


def submit_return(
    conn: sqlite3.Connection, issue_number: int, form: dict[str, str],
) -> tuple[int, str]:
    issue = read_issue(conn, issue_number)
    plan = issue.plan

    entry = parse_id(form['entry'], '入口句编号')
    paper_no = parse_id(form['paper'], '附纸号')
    slip_raw = form['slip'].strip()
    slip_no = None if slip_raw == '' else parse_id(slip_raw, '回条号')
    actual = parse_id(form['actual'], '实回句编号')

    main = read_sealed_edition(conn, plan.main)
    main_ids = frozenset(sentence.id for sentence in main.payload.sentences)
    if entry not in main_ids or actual not in main_ids:
        raise ValueError('入口或实回句编号不属于本发行的主印样')

    assignment = plan.assignment_for_entry(entry)
    if assignment is None:
        raise Conflict(f'入口句编号 {entry} 不在发行 {issue_number} 的原领件表中，不能核回')

    paper = plan.paper_by_no(paper_no)
    if paper is None:
        raise Conflict(f'所报附纸号 {paper_no} 不属于发行 {issue_number} 的实发附纸')
    if paper_no != assignment.paper:
        raise Conflict(
            f'纸件组合不符：入口 {entry} 原领附纸为 {assignment.paper}，'
            f'申报附纸 {paper_no} 属于纸件串用。'
        )

    if assignment.slip is None:
        if slip_no is not None:
            raise Conflict(f'组合不符：入口 {entry} 原领件只有附纸 {assignment.paper}，未发回条，不能多报回条')
    else:
        if slip_no is None:
            raise Conflict(f'组合不符：入口 {entry} 原领件含回条 {assignment.slip}，申报时漏填回条号')
        slip = plan.slip_by_no(slip_no)
        if slip is None or slip_no != assignment.slip:
            raise Conflict(
                f'组合不符：入口 {entry} 原领回条为 {assignment.slip}，'
                f'申报回条 {slip_no if slip_no is not None else "（空）"} 与原领件不一致。'
            )

    if actual != assignment.ret:
        raise Conflict(
            f'回位不符：入口 {entry} 的原定回位是主样句 {assignment.ret}，'
            f'实报句 {actual} 可能回到了另一处同文句；按原句次核对后再报。'
        )

    snapshot = {
        'issue': issue_number,
        'entry': entry,
        'paper': paper_no,
        'slip': slip_no,
        'actual': actual,
        'aside': assignment.aside,
        'planned_return': assignment.ret,
    }
    receipt_number = create_receipt(
        conn, issue_number, entry=entry, paper=paper_no, slip=slip_no,
        actual=actual, snapshot=snapshot,
    )
    receipt = Receipt(
        number=receipt_number, issue_id=issue_number, entry=entry,
        paper=paper_no, slip=slip_no, actual=actual, snapshot=snapshot,
    )
    return 201, view.render_returned_page(receipt, issue_number)


def get_return_reading_page(conn: sqlite3.Connection, parts: list[str]) -> tuple[int, str]:
    if parts[0] == 'return-readings':
        if len(parts) == 2:
            issue_number = parse_id(parts[1], '发行号')
            return 200, view.render_issue_page(conn, issue_number)
        if len(parts) == 3 and parts[2] == 'print':
            issue_number = parse_id(parts[1], '发行号')
            return 200, view.render_issue_print(conn, issue_number)
        if (
            len(parts) == 5
            and parts[2] in ('papers', 'slips')
            and parts[4] == 'print'
        ):
            issue_number = parse_id(parts[1], '发行号')
            piece_no = parse_id(parts[3], '件号')
            return 200, view.render_piece_print(conn, issue_number, parts[2], piece_no)
    if parts[0] == 'return-receipts' and len(parts) == 2:
        receipt_number = parse_id(parts[1], '回执号')
        return 200, view.render_receipt_page(conn, receipt_number)
    raise NotFound('找不到该附读办理页面')
