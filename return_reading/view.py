"""附读发行相关页面的 HTML 渲染。"""

from html import escape

from draft.sections import NotFound
from edition.payload import decode_payload
from edition.printview import render_reading_text
from edition.readback import SealedEdition, read_sealed_edition
from proof.choices import build_choices
from proof.layout import document, receipt_paragraph
from return_reading.plan import Plan
from return_reading.store import Receipt, read_issue, read_receipt, list_receipts


def _edition(conn, number: int, cache: dict[int, SealedEdition]) -> SealedEdition:
    if number not in cache:
        cache[number] = read_sealed_edition(conn, number)
    return cache[number]


def _ordinals(edition: SealedEdition) -> dict[int, tuple[int, object]]:
    return {sentence.id: (index + 1, sentence) for index, sentence in enumerate(edition.payload.sentences)}


def _marker(edition: SealedEdition, sentence_id: int, *, block: bool = False) -> str:
    ordinal, sentence = _ordinals(edition)[sentence_id]
    tag = 'p' if block else 'span'
    classes = 'return-marker return-line' if block else 'return-marker'
    return (
        f'<{tag} class="{classes}" data-return="{sentence_id}" data-ordinal="{ordinal}">'
        f'第{ordinal}句「{escape(sentence.text)}」'
        f'<small>（独立句号 {sentence_id}）</small></{tag}>'
    )


def _identity(edition: SealedEdition) -> str:
    key = edition.payload.key
    return (
        f'{escape(key.manual)} / {escape(key.section)} · 印样号 {edition.number} · '
        f'{len(edition.payload.sentences)} 句 · 签存补注 {len(edition.payload.placed)} 条'
    )


def _nav_back(main_number: int, issue_number: int | None = None) -> str:
    parts = ['<nav class="screen">', '<a href="/">手册各节</a>']
    if issue_number is not None:
        parts.append(f'<a href="/return-readings/{issue_number}">发行页</a>')
        parts.append(f'<a href="/return-readings/{issue_number}/print">领件表打印</a>')
    parts.append(f'<a href="/editions/{main_number}">主印样 {main_number}</a>')
    parts.append(f'<a href="/editions/{main_number}/return-reading">附读编排页</a>')
    parts.append('</nav>')
    return ''.join(parts)


def _piece_chips(
    conn, plan: Plan, assignment, cache: dict[int, SealedEdition], *,
    links: bool, issue_number: int | None,
) -> str:
    paper = plan.paper_by_no(assignment.paper)
    _edition(conn, paper.aside, cache)
    paper_label = f'附纸 {paper.no}（附样 {paper.aside}）'
    if links and issue_number is not None:
        paper_html = (
            f'<a class="piece-chip" data-piece-kind="paper" data-piece-no="{paper.no}" '
            f'href="/return-readings/{issue_number}/papers/{paper.no}/print">{paper_label} · 打印件</a>'
        )
    else:
        paper_html = (
            f'<span class="piece-chip" data-piece-kind="paper" data-piece-no="{paper.no}">'
            f'{paper_label}</span>'
        )
    main_edition = _edition(conn, plan.main, cache)
    if paper.fixed is not None:
        paper_html += f'<span class="paper-fixed">本纸固定回位：{_marker(main_edition, paper.fixed)}</span>'
    else:
        paper_html += '<span class="paper-fixed">本纸无固定回位</span>'

    if assignment.slip is None:
        slip_html = '<span class="no-slip">仅领附纸，无回条</span>'
    else:
        slip = plan.slip_by_no(assignment.slip)
        ret_ordinal, ret_sentence = _ordinals(main_edition)[slip.ret]
        slip_label = f'回条 {slip.no}（回第{ret_ordinal}句「{ret_sentence.text}」）'
        if links and issue_number is not None:
            slip_html = (
                f'<a class="piece-chip" data-piece-kind="slip" data-piece-no="{slip.no}" '
                f'href="/return-readings/{issue_number}/slips/{slip.no}/print">{slip_label} · 打印件</a>'
            )
        else:
            slip_html = (
                f'<span class="piece-chip" data-piece-kind="slip" data-piece-no="{slip.no}">'
                f'{slip_label}</span>'
            )
    return f'<div class="pieces">{paper_html}{slip_html}</div>'


def render_collection_table(
    conn, plan: Plan, *, links: bool, issue_number: int | None = None,
) -> str:
    cache: dict[int, SealedEdition] = {}
    main_edition = _edition(conn, plan.main, cache)
    rows = []
    for assignment in plan.assignments:
        entry_ordinal, entry_sentence = _ordinals(main_edition)[assignment.entry]
        aside_edition = _edition(conn, assignment.aside, cache)
        rows.append(
            '<tr '
            f'data-row="{assignment.row}" data-entry="{assignment.entry}" '
            f'data-assign-paper="{assignment.paper}" data-assign-slip="{assignment.slip or ""}">'
            '<td class="entry-cell">'
            f'<span class="line-number" aria-hidden="true">{entry_ordinal}</span>'
            f'<span class="marker" data-entry-sentence="{assignment.entry}" data-ordinal="{entry_ordinal}">'
            f'第{entry_ordinal}句「{escape(entry_sentence.text)}」'
            f'<small>（句编号 {assignment.entry}）</small></span></td>'
            '<td class="aside-cell">'
            f'<a href="/editions/{assignment.aside}">附样印样 {assignment.aside}</a>'
            f'<div class="origin">{_identity(aside_edition)}</div></td>'
            '<td class="return-cell">'
            f'{_marker(main_edition, assignment.ret)}</td>'
            '<td class="pieces-cell">'
            f'{_piece_chips(conn, plan, assignment, cache, links=links, issue_number=issue_number)}'
            '</td></tr>'
        )
    return (
        '<table class="collection" id="collection-table"><thead><tr>'
        '<th>入口（主样句次）</th><th>同册附样</th><th>回位（主样句次）</th><th>该入口实发组合</th>'
        '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table>'
    )


def render_piece_list(conn, plan: Plan, issue_number: int) -> str:
    """发行页/签出页上的分件打印链接清单。"""
    cache: dict[int, SealedEdition] = {}
    main_edition = _edition(conn, plan.main, cache)
    items = []
    for paper in plan.papers:
        aside = _edition(conn, paper.aside, cache)
        fixed = _marker(main_edition, paper.fixed) if paper.fixed is not None else '无固定回位'
        items.append(
            '<li data-piece-kind="paper" data-piece-no="{no}">'
            '<a href="/return-readings/{issue}/papers/{no}/print">打印附纸 {no}</a>'
            '：一份完整附样 <a href="/editions/{aside}">附样 {aside}（{identity}）</a>'
            '；固定回位：{fixed}</li>'.format(
                issue=issue_number, no=paper.no, aside=paper.aside,
                identity=escape(f'{aside.payload.key.manual}/{aside.payload.key.section}'), fixed=fixed,
            )
        )
    for slip in plan.slips:
        items.append(
            '<li data-piece-kind="slip" data-piece-no="{no}">'
            '<a href="/return-readings/{issue}/slips/{no}/print">打印回条 {no}</a>'
            '：唯一回位 {marker}</li>'.format(
                issue=issue_number, no=slip.no, marker=_marker(main_edition, slip.ret),
            )
        )
    return '<section class="piece-list"><h2>分件打印</h2><ul>' + ''.join(items) + '</ul></section>'


def render_piece_summary(conn, plan: Plan) -> str:
    """预览页上的纸件安排清单（此时还没有发行号，不提供打印链接）。"""
    cache: dict[int, SealedEdition] = {}
    main_edition = _edition(conn, plan.main, cache)
    items = []
    for paper in plan.papers:
        aside = _edition(conn, paper.aside, cache)
        fixed = _marker(main_edition, paper.fixed) if paper.fixed is not None else '无固定回位'
        items.append(
            '<li data-piece-kind="paper" data-piece-no="{no}">附纸 {no}：完整印出附样 '
            '<a href="/editions/{aside}">{aside}（{identity}）</a>，固定回位：{fixed}</li>'.format(
                no=paper.no, aside=paper.aside,
                identity=escape(f'{aside.payload.key.manual}/{aside.payload.key.section}'), fixed=fixed,
            )
        )
    for slip in plan.slips:
        items.append(
            '<li data-piece-kind="slip" data-piece-no="{no}">回条 {no}：唯一回位 {marker}</li>'.format(
                no=slip.no, marker=_marker(main_edition, slip.ret),
            )
        )
    return '<section class="piece-list"><h2>纸件安排</h2><ul>' + ''.join(items) + '</ul></section>'


def _usage_summary(plan: Plan) -> str:
    return (
        '<p class="usage" id="usage" data-paper-usage="{pu}" data-paper-quota="{pq}" '
        'data-slip-usage="{su}" data-slip-quota="{sq}">'
        f'本轮实发用量：附纸 <span class="ok" data-usage="papers">{plan.paper_usage}</span> 张'
        f'（当班额度 {plan.paper_quota} 张）；回条 <span class="ok" data-usage="slips">{plan.slip_usage}</span> 条'
        f'（当班额度 {plan.slip_quota} 条）。两种用量均不超过当班额度。</p>'
    ).format(pu=plan.paper_usage, pq=plan.paper_quota, su=plan.slip_usage, sq=plan.slip_quota)


def render_entry_page(conn, main_number: int) -> str:
    main = read_sealed_edition(conn, main_number)
    ordinals = _ordinals(main)
    sentence_items = ''.join(
        '<li>'
        f'<span class="line-number" aria-hidden="true">{ordinal}</span>'
        f'<p class="sentence" data-sentence="{sentence.id}">{escape(sentence.text)}</p>'
        f'<small class="sentence-id">独立句号 {sentence.id}</small></li>'
        for sentence in main.payload.sentences
        for ordinal, _ in [ordinals[sentence.id]]
    )
    asides: list[SealedEdition] = []
    for row in conn.execute('SELECT id, payload FROM editions ORDER BY id').fetchall():
        payload = decode_payload(row['payload'])
        if payload.key.manual == main.payload.key.manual:
            asides.append(SealedEdition(row['id'], payload))
    aside_items = ''.join(
        '<li>'
        f'<strong>附样印样号 {edition.number}</strong> · {_identity(edition)} '
        f'· <a href="/editions/{edition.number}">领取页</a> '
        f'· <a href="/editions/{edition.number}/print">打印样</a>'
        '</li>'
        for edition in asides
    )
    first_entry = main.payload.sentences[0].id if main.payload.sentences else 0
    first_aside = asides[0].number if asides else 0
    first_return = main.payload.sentences[1].id if len(main.payload.sentences) > 1 else first_entry
    example = f'{first_entry} {first_aside} {first_return}'
    form = (
        '<form id="return-preview" method="post" '
        f'action="/editions/{main_number}/return-reading/preview">'
        '<div class="quota-row">'
        '<label>当班附纸额度（张，非负整数）<input type="number" name="papers" min="0" step="1" inputmode="numeric" required></label>'
        '<label>当班回条额度（条，非负整数）<input type="number" name="slips" min="0" step="1" inputmode="numeric" required></label>'
        '</div>'
        '<label>路由：每个入口一行，每行依次为「入口独立句号 附样号 回位独立句号」，以空白分隔。'
        '<textarea name="routes" rows="6" required placeholder="例如：&#10;'
        f'{escape(example)}&#10;{escape(example)}"></textarea></label>'
        '<button type="submit">预览各入口领件及总用量</button>'
        '</form>'
    )
    aside_section = (
        '<section><h2>同册已签附样</h2>'
        + (f'<ul id="same-manual-asides">{aside_items}</ul>' if aside_items else
           '<p>同册还没有已签附样；请先在对应分节完成补注与签样。</p>')
        + '</section>'
    )
    content = ''.join([
        '<nav class="screen"><a href="/">手册各节</a>',
        f'<a href="/editions/{main_number}">返回主印样领取页</a></nav>',
        f'<h1 id="return-entry" data-main="{main_number}">单层附读发行编排 · 主印样 {main_number}</h1>',
        f'<p>{_identity(main)}</p>',
        '<section><h2>主印样可辨句次</h2>',
        '<p>路由中的「独立句号」取下列句末编号（与打印件 <code>data-sentence</code> 一致）；'
        '同文句（如两处「停一停」）按第几次出现的句次区分。</p>',
        f'<ol class="reading" id="main-sentence-list">{sentence_items}</ol></section>',
        aside_section,
        '<section><h2>录入当班额度与各入口路由</h2>' + form + '</section>',
    ])
    return document('附读发行编排', content)


def render_preview_page(conn, main_number: int, plan: Plan, token: str) -> str:
    confirm_form = (
        '<form id="issue" method="post" '
        f'action="/editions/{main_number}/return-reading/issue">'
        f'<input type="hidden" name="preview" value="{escape(token)}">'
        '<button type="submit">确认所见安排，签出发行号</button>'
        '</form>'
    )
    content = ''.join([
        _nav_back(main_number),
        f'<h1 id="return-preview-page" data-main="{main_number}">附读预览 · 主印样 {main_number}</h1>',
        f'<p>{_identity(read_sealed_edition(conn, main_number))}</p>',
        _usage_summary(plan),
        '<section><h2>各入口领件</h2>'
        + render_collection_table(conn, plan, links=False) + '</section>',
        render_piece_summary(conn, plan),
        '<section class="confirm"><h2>确认签出</h2>'
        '<p>请核对上表每个入口的附样、回位与纸/条组合；确认后领取发行号，'
        '系统按本预览安排落号并冻结，无解时不会产生任何发行件。</p>'
        + confirm_form
        + f'<p class="screen"><a href="/editions/{main_number}/return-reading">返回修改路由或额度</a></p>'
        + '</section>',
    ])
    return document('附读预览', content)


def render_issued_page(conn, issue_number: int, plan: Plan) -> str:
    label = (
        f'发行号 <strong data-issue-number="{issue_number}">{issue_number}</strong> 已签出。'
        f'<a href="/return-readings/{issue_number}">打开领取与实报页</a>'
        f' · <a href="/return-readings/{issue_number}/print">打印原领件表</a>'
    )
    content = (
        receipt_paragraph('issued', issue_number, label)
        + f'<h1 id="issued" data-issue="{issue_number}">附读发行 {issue_number}</h1>'
        + _usage_summary(plan)
        + '<section><h2>原领件表（签出内容）</h2>'
        + render_collection_table(conn, plan, links=True, issue_number=issue_number)
        + '</section>'
        + render_piece_list(conn, plan, issue_number)
    )
    return document(f'附读发行 {issue_number} 已签出', content)


def _render_report_form(plan: Plan, main: SealedEdition, issue_number: int) -> str:
    ordinals = _ordinals(main)
    entry_options = ''.join(
        f'<option value="{route.entry}">入口第{ordinals[route.entry][0]}句'
        f'「{escape(ordinals[route.entry][1].text)}」（编号 {route.entry}）</option>'
        for route in plan.routes
    )
    paper_options = ''.join(
        f'<option value="{paper.no}">附纸 {paper.no} · 完整附样 {paper.aside}'
        + (f' · 固定回位第{ordinals[paper.fixed][0]}句' if paper.fixed is not None else ' · 无固定回位')
        + '</option>'
        for paper in plan.papers
    )
    slip_options = '<option value="">无回条（只领附纸）</option>' + ''.join(
        f'<option value="{slip.no}">回条 {slip.no} · 回第{ordinals[slip.ret][0]}句'
        f'「{escape(ordinals[slip.ret][1].text)}」</option>'
        for slip in plan.slips
    )
    actual_options = ''.join(
        f'<option value="{sentence.id}">第{ordinal}句「{escape(sentence.text)}」（编号 {sentence.id}）</option>'
        for sentence in main.payload.sentences
        for ordinal, _ in [ordinals[sentence.id]]
    )
    return (
        '<form id="return-report" method="post" '
        f'action="/return-readings/{issue_number}/returns">'
        f'<label>发行号<input value="{issue_number}" disabled></label>'
        '<label>入口句次（原印样独立句号）<select name="entry" required>'
        + entry_options + '</select></label>'
        '<label>所用附纸号<select name="paper" required>' + paper_options + '</select></label>'
        '<label>所用回条号（未领回条请选第一项）<select name="slip">' + slip_options + '</select></label>'
        '<label>实回句次（实际回到的主样独立句号）<select name="actual" required>'
        + actual_options + '</select></label>'
        '<button type="submit">提交核回</button>'
        '</form>'
    )


def render_issue_page(conn, issue_number: int) -> str:
    issue = read_issue(conn, issue_number)
    plan = issue.plan
    main = read_sealed_edition(conn, plan.main)
    receipts = list_receipts(conn, issue_number)
    receipt_items = ''.join(
        '<li data-receipt="{rid}"><a href="/return-receipts/{rid}">核回回执 {rid}</a>'
        '：入口句 {entry} · 附纸 {paper}{slip_text} · 实回句 {actual}</li>'.format(
            rid=receipt.number, entry=receipt.entry, paper=receipt.paper,
            slip_text=f' · 回条 {receipt.slip}' if receipt.slip is not None else ' · 无回条',
            actual=receipt.actual,
        )
        for receipt in receipts
    )
    receipt_section = (
        '<section class="receipts"><h2>已记核回</h2>'
        + (f'<ul id="receipt-list">{receipt_items}</ul>' if receipt_items else '<p>尚无核回回执。</p>')
        + '</section>'
    )
    content = ''.join([
        _nav_back(plan.main, issue_number),
        f'<h1 id="return-issue" data-issue="{issue_number}">附读发行 {issue_number}</h1>',
        f'<p>主印样：<a href="/editions/{plan.main}">领读印样 {plan.main}</a> · {_identity(main)}</p>',
        _usage_summary(plan),
        '<section><h2>固定领件表</h2>'
        + render_collection_table(conn, plan, links=True, issue_number=issue_number) + '</section>',
        render_piece_list(conn, plan, issue_number),
        '<section class="report"><h2>带班员核回实报</h2>'
        '<p>按实际使用的纸件与回条申报；纸件组合或实回句次与本发行原领件不符将返回 409，且不记核回。</p>'
        + _render_report_form(plan, main, issue_number) + '</section>',
        receipt_section,
    ])
    return document(f'附读发行 {issue_number}', content)


def render_issue_print(conn, issue_number: int) -> str:
    issue = read_issue(conn, issue_number)
    plan = issue.plan
    main = read_sealed_edition(conn, plan.main)
    ordinals = _ordinals(main)
    legend = ''.join(
        '<li>'
        f'<span class="line-number">{ordinal}</span>'
        f'<span class="marker">第{ordinal}句「{escape(sentence.text)}」</span>'
        f'<small>（独立句号 {sentence.id}）</small></li>'
        for sentence in main.payload.sentences
        for ordinal, _ in [ordinals[sentence.id]]
    )
    nav = (
        '<nav class="screen">'
        f'<a href="/return-readings/{issue_number}">返回发行页</a>'
        f'<a href="/editions/{plan.main}">主印样领取页</a></nav>'
    )
    content = ''.join([
        nav,
        f'<h1 id="issue-print" data-issue="{issue_number}">附读原领件表 · 发行 {issue_number}</h1>',
        f'<p>主印样 {plan.main}：{_identity(main)}</p>',
        _usage_summary(plan),
        '<section><h2>主印样可辨回位标记</h2><ol class="reading" id="return-legend">'
        + legend + '</ol></section>',
        '<section><h2>各入口实发件</h2>'
        + render_collection_table(conn, plan, links=True, issue_number=issue_number) + '</section>',
    ])
    return document(f'领件表 发行 {issue_number}', content)


def render_piece_print(conn, issue_number: int, kind: str, piece_no: int) -> str:
    issue = read_issue(conn, issue_number)
    plan = issue.plan
    main = read_sealed_edition(conn, plan.main)
    if kind == 'papers':
        paper = plan.paper_by_no(piece_no)
        if paper is None:
            raise NotFound(f'发行 {issue_number} 没有附纸 {piece_no}')
        aside = read_sealed_edition(conn, paper.aside)
        sample = render_reading_text(
            aside.payload.sentences, build_choices(aside.payload.sentences), aside.payload.placed,
        )
        if paper.fixed is not None:
            fixed_block = (
                '<section class="fixed-return"><h2>本纸固定回位</h2>'
                + _marker(main, paper.fixed, block=True)
                + '<p class="hint">领读员在附读处只凭本纸与随发回条即可回到该句；同文句以主样独立句次辨认。</p>'
                + '</section>'
            )
        else:
            fixed_block = (
                '<section class="fixed-return"><h2>本纸固定回位</h2>'
                '<p>本附纸不带固定回位；该入口的回位以所领回条为准。</p></section>'
            )
        used_by = [assignment.row for assignment in plan.assignments if assignment.paper == paper.no]
        allocation = f'<p class="screen">本纸号在发行 {issue_number} 中分配给路由行：{used_by}。</p>'
        content = ''.join([
            _nav_back(plan.main, issue_number),
            f'<h1 id="paper-print" data-issue="{issue_number}" data-piece-kind="paper" '
            f'data-piece-no="{piece_no}">附纸 {piece_no} · 发行 {issue_number}</h1>',
            f'<p>纸面附读印样：<a href="/editions/{paper.aside}">已签附样 {paper.aside}</a>'
            f' · {_identity(aside)}</p>',
            '<section class="paper-sample"><h2>完整附样（含签存补注）</h2>' + sample + '</section>',
            fixed_block,
            allocation,
        ])
        return document(f'附纸 {piece_no} · 发行 {issue_number}', content)

    slip = plan.slip_by_no(piece_no)
    if slip is None:
        raise NotFound(f'发行 {issue_number} 没有回条 {piece_no}')
    used_by = [
        f'入口句 {assignment.entry}（路由行 {assignment.row}，附样 {assignment.aside}，附纸 {assignment.paper}）'
        for assignment in plan.assignments if assignment.slip == slip.no
    ]
    allocation = (
        f'<p class="screen">本回条号在发行 {issue_number} 中跨入口分配给：'
        f'{"；".join(used_by)}。</p>'
    )
    content = ''.join([
        _nav_back(plan.main, issue_number),
        f'<h1 id="slip-print" data-issue="{issue_number}" data-piece-kind="slip" '
        f'data-piece-no="{piece_no}">回条 {piece_no} · 发行 {issue_number}</h1>',
        f'<p>主印样 {plan.main}：{_identity(main)}</p>',
        '<section class="slip-return"><h2>本条唯一回位</h2>'
        + _marker(main, slip.ret, block=True)
        + '<p class="hint">同轮同一回条号可在不同入口轮流使用；持条回到主印样上标注句次的原句。</p>'
        + '</section>',
        allocation,
    ])
    return document(f'回条 {piece_no} · 发行 {issue_number}', content)


def render_returned_page(receipt: Receipt, issue_number: int) -> str:
    label = (
        f'核回已记录：回执号 <strong data-receipt-number="{receipt.number}">{receipt.number}</strong>。'
        f'<a href="/return-receipts/{receipt.number}">查看核回执</a>'
        f' · <a href="/return-readings/{issue_number}">返回发行页</a>'
    )
    content = ''.join([
        receipt_paragraph('returned', receipt.number, label),
        f'<h1 data-receipt="{receipt.number}">核回回执 {receipt.number}</h1>',
        '<ul>',
        f'<li>发行号：<a href="/return-readings/{issue_number}" data-issue>{issue_number}</a></li>',
        f'<li>入口句编号：<span data-entry>{receipt.entry}</span></li>',
        f'<li>实用附纸号：<span data-paper>{receipt.paper}</span></li>',
        f'<li>实用回条号：<span data-slip>{receipt.slip if receipt.slip is not None else ""}</span>'
        f'{"（无回条）" if receipt.slip is None else ""}</li>',
        f'<li>实回句编号：<span data-actual>{receipt.actual}</span></li>',
        f'<li>附读印样号：<span data-aside>{receipt.snapshot.get("aside")}</span></li>',
        '</ul>',
        f'<p><a href="/return-receipts/{receipt.number}">打开回执固定页</a></p>',
    ])
    return document('核回已记录', content)


def render_receipt_page(conn, receipt_number: int) -> str:
    receipt = read_receipt(conn, receipt_number)
    issue = read_issue(conn, receipt.issue_id)
    plan = issue.plan
    main = read_sealed_edition(conn, plan.main)
    assignment = plan.assignment_for_entry(receipt.entry)
    aside_number = assignment.aside if assignment else receipt.snapshot.get('aside')
    aside = read_sealed_edition(conn, aside_number)
    matched = assignment is not None and receipt.actual == assignment.ret and (
        receipt.paper == assignment.paper and receipt.slip == assignment.slip
    )
    slip_text = '无回条' if receipt.slip is None else f'回条 {receipt.slip}'
    slip_link = (
        f' <a href="/return-readings/{receipt.issue_id}/slips/{receipt.slip}/print">回条打印件</a>'
        if receipt.slip is not None else ''
    )
    planned_row = (
        f'<tr><th>原定回位</th><td>{_marker(main, assignment.ret)}</td></tr>'
        if assignment else ''
    )
    content = ''.join([
        '<nav class="screen"><a href="/">手册各节</a>',
        f'<a href="/return-readings/{receipt.issue_id}">发行 {receipt.issue_id} 页</a></nav>',
        f'<h1 id="receipt-page" data-receipt="{receipt.number}">核回回执 {receipt.number}</h1>',
        f'<p class="receipt-status" data-matched="{str(matched).lower()}">'
        + ('纸件组合与实回句次均符合原领件安排。' if matched else '记录与原安排存在差异。') + '</p>',
        '<table class="collection" id="receipt-table"><tbody>',
        f'<tr><th>原发行</th><td><a href="/return-readings/{receipt.issue_id}" data-issue>'
        f'发行号 {receipt.issue_id}</a>（主印样 {plan.main}）</td></tr>',
        f'<tr><th>原入口</th><td data-entry-cell>{_marker(main, receipt.entry)}</td></tr>',
        f'<tr><th>实用纸件</th><td>'
        f'附纸 <span data-paper>{receipt.paper}</span> '
        f'<a href="/return-readings/{receipt.issue_id}/papers/{receipt.paper}/print">附纸打印件</a>'
        f'；{slip_text}{slip_link}</td></tr>',
        f'<tr><th>附读印样</th><td><span data-aside>{aside_number}</span> · {_identity(aside)} '
        f'· <a href="/editions/{aside_number}">附样领取页</a></td></tr>',
        f'<tr><th>实回句次</th><td data-actual-cell>{_marker(main, receipt.actual)}</td></tr>',
        planned_row,
        '</tbody></table>',
    ])
    return document(f'核回回执 {receipt.number}', content)
