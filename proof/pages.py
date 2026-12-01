import argparse
from contextlib import closing
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

from draft.intake import import_section
from draft.sample import initialize_sample
from draft.sections import Conflict, NotFound, SectionKey, list_sections
from edition.printview import render_origin, render_print_view, render_reading_text
from edition.readback import read_sealed_edition
from edition.seal import seal_proof
from proof.compose import ProofView, open_current_proof, open_historical_proof
from proof.forms import (
    parse_editorial_form, render_annotation_form, render_control_form, render_intake_form,
    render_relocation_form, render_replace_form,
)
from review.intake import submit_annotation
from review.relocate import relocate_annotation
from revision.commit import connect_database, initialize_database
from revision.replace import replace_sentences
from revision.withdraw import withdraw_replacement


_STYLE = '''
:root { color-scheme: light; font-family: system-ui, sans-serif; color: #172f2c; background: #f4f5ee; }
body { max-width: 56rem; margin: 2rem auto; padding: 0 1rem; line-height: 1.65; }
main { background: #fff; border: 1px solid #ccd9cd; border-radius: .75rem; padding: clamp(1rem, 4vw, 2.5rem); }
a { color: #225746; text-underline-offset: .18em; }
h1, h2 { line-height: 1.25; }
nav a { margin-inline-end: 1rem; }
form { margin: .75rem 0; padding: .75rem; border: 1px solid #d1ded4; border-radius: .4rem; }
label { display: block; margin: .4rem 0; }
input, select, textarea, button { font: inherit; box-sizing: border-box; }
input, select, textarea { display: block; width: 100%; max-width: 100%; padding: .3rem; }
button { cursor: pointer; background: #235848; color: #fff; border: 0; border-radius: .25rem; padding: .4rem .9rem; }
.reading { list-style: none; padding: 0; }
.reading > li { border-block-end: 1px solid #e1e8dd; padding: .45rem 0; }
.line-number { color: #346153; margin-inline-end: .7rem; }
p.sentence { display: inline; font-size: 1.15rem; white-space: pre-wrap; overflow-wrap: anywhere; }
.origin { display: block; font-size: .88rem; color: #34524a; overflow-wrap: anywhere; }
.gap-label { margin: 0; color: #34524a; }
.annotations { margin-block: .25rem; }
.annotations span:first-child, [data-pending] { white-space: pre-wrap; overflow-wrap: anywhere; }
#receipt { padding: .5rem .75rem; background: #e4f2e6; border-inline-start: .25rem solid #346153; }
@media print { :root { background: #fff; } main { border: 0; padding: 0; } .screen { display: none; } li { break-inside: avoid; } }
'''


def _document(title: str, content: str) -> str:
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{escape(title)}</title><style>{_STYLE}</style></head>'
        f'<body><main>{content}</main></body></html>'
    )


def _receipt(result: str, number: int, label: str) -> str:
    return f'<p id="receipt" data-result="{escape(result)}" data-number="{number}">{label}</p>'


def _revision_list(view: ProofView) -> str:
    if not view.replacements:
        return ''
    path = view.context.key.path
    items = []
    for record in view.replacements:
        links = (
            f'<a href="/proofs/{record.before_proof}">换句前</a> '
            f'<a href="/proofs/{record.after_proof}">换句后</a>'
        )
        if record.withdrawn:
            action = f'已撤回 · <a href="/proofs/{record.withdrawal_after}">撤回结果</a>'
        else:
            action = render_control_form(
                f'withdraw-{record.id}', path + '/withdraw', {'replacement': record.id}, '撤回换句'
            )
        items.append(f'<li>换句 {record.id} · {links} {action}</li>')
    return '<section><h2>换句记录</h2><ul>' + ''.join(items) + '</ul></section>'


def _render_proof(view: ProofView, receipt: str = '') -> str:
    proof = view.context
    title = '当前校样' if view.current else '历史校样'
    nav = '<nav><a href="/">手册各节</a>'
    if not view.current:
        nav += f'<a href="{proof.key.path}">当前校样</a>'
    nav += '</nav>'
    heading = (
        f'<h1 id="proof" data-proof="{proof.number}">{title} {proof.number}</h1>'
        f'<p>{escape(proof.key.manual)} / {escape(proof.key.section)} · '
        f'<a href="/proofs/{proof.number}">本版校样链接</a></p>'
    )
    reading = render_reading_text(proof.sentences, proof.choices, proof.placed)
    pending = []
    for origin in proof.pending:
        text = (
            f'<span data-pending="{origin.id}" data-origin="{origin.proof_id}" '
            f'data-choice="{escape(origin.original.token)}" data-sequence="{origin.sequence}">'
            f'{escape(origin.text)}</span>{render_origin(origin)}'
        )
        if view.current:
            text += render_relocation_form(proof, origin.id)
        pending.append(f'<li>{text}</li>')
    pending_list = '<ul>' + ''.join(pending) + '</ul>' if pending else '<p>无待定位原单。</p>'
    controls = render_annotation_form(proof)
    if view.current:
        controls += render_replace_form(proof)
        controls += _revision_list(view)
        controls += render_control_form('seal', proof.key.path + '/seal', {'proof': proof.number}, '签存领读印样')
    return _document(
        title, nav + heading + receipt + reading + '<section id="unplaced"><h2>待定位</h2>' +
        pending_list + '</section>' + controls,
    )


def _render_home(conn: sqlite3.Connection) -> str:
    links = ''.join(
        f'<li><a href="{key.path}">{escape(key.manual)} / {escape(key.section)}</a></li>'
        for key in list_sections(conn)
    )
    sections = '<ul>' + links + '</ul>' if links else '<p>还没有登记的章节。</p>'
    return _document('易读手册校样台', '<h1>易读手册校样台</h1>' + sections + '<h2>导入分节初稿</h2>' + render_intake_form())


def _number(text: str) -> int:
    if not text.isascii() or not text.isdecimal() or len(text) > 19:
        raise ValueError('编号须为有效正整数')
    value = int(text)
    if not 0 < value <= 2**63 - 1:
        raise ValueError('编号须为有效正整数')
    return value


_FIELDS = {
    'replace': ('proof', 'start', 'end', 'text'),
    'annotate': ('proof', 'choice', 'text'),
    'withdraw': ('replacement',),
    'relocate': ('proof', 'annotation', 'choice'),
    'seal': ('proof',),
}


class WorkshopRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._handle(self._get)

    def do_POST(self):
        self._handle(self._post)

    def _handle(self, dispatch):
        try:
            path = urlsplit(self.path).path
            parts = path.strip('/').split('/') if path.strip('/') else []
            with closing(connect_database(self.server.database)) as conn:
                status, result = dispatch(conn, parts)
        except NotFound as error:
            status, result = 404, self._error_page(str(error))
        except Conflict as error:
            status, result = 409, self._error_page(str(error))
        except ValueError as error:
            status, result = 400, self._error_page(str(error))
        except sqlite3.Error as error:
            self.log_error('database request failed: %s', error.__class__.__name__)
            status, result = 500, self._error_page('数据库未能办理该请求，请重试。')
        body = result.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _error_page(self, message):
        return _document('办理失败', f'<h1>办理失败</h1><p>{escape(message)}</p><a href="/">返回手册各节</a>')

    def _get(self, conn, parts):
        if not parts:
            return 200, _render_home(conn)
        if len(parts) == 3 and parts[0] == 'sections':
            return 200, _render_proof(open_current_proof(conn, SectionKey(*parts[1:])))
        if len(parts) == 2 and parts[0] == 'proofs':
            return 200, _render_proof(open_historical_proof(conn, _number(parts[1])))
        if parts[0] == 'editions' and (len(parts) == 2 or len(parts) == 3 and parts[2] == 'print'):
            edition = read_sealed_edition(conn, _number(parts[1]))
            return 200, _document('领读印样', render_print_view(edition, print_page=len(parts) == 3))
        raise NotFound('找不到该页面')

    def _read_form(self, fields):
        if self.headers.get_content_type() != 'application/x-www-form-urlencoded':
            raise ValueError('请提交网页表单')
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 < length <= 256 * 1024:
            raise ValueError('表单大小无效')
        return parse_editorial_form(self.rfile.read(length), fields)

    def _post(self, conn, parts):
        if parts == ['sections']:
            data = self._read_form(('manual', 'section', 'text'))
            key = SectionKey(data['manual'], data['section'])
            section = import_section(conn, key, data['text'].splitlines())
            receipt = _receipt('imported', section.id, '初稿节已建立。')
            return 201, _render_proof(open_current_proof(conn, key), receipt)
        if len(parts) != 4 or parts[0] != 'sections' or parts[3] not in _FIELDS:
            raise NotFound('找不到该操作')
        key = SectionKey(*parts[1:3])
        action = parts[3]
        data = self._read_form(_FIELDS[action])
        proof = _number(data['proof']) if 'proof' in data else None
        if action == 'replace':
            number = replace_sentences(conn, key, proof, data['start'], data['end'], data['text'].splitlines())
            status, receipt = 201, _receipt('replaced', number, f'换句 {number} 已办理。')
        elif action == 'annotate':
            accepted = submit_annotation(conn, key, proof, data['choice'], data['text'])
            state = '已落稿' if accepted.state == 'placed' else '待重新定位'
            number = accepted.origin.id
            status, receipt = 201, _receipt(accepted.state, number, f'原单 {number} {state}。')
        elif action == 'withdraw':
            number = withdraw_replacement(conn, key, _number(data['replacement']))
            status, receipt = 200, _receipt('withdrawn', number, f'换句 {number} 已撤回。')
        elif action == 'relocate':
            origin = relocate_annotation(conn, key, _number(data['annotation']), proof, data['choice'])
            status, receipt = 200, _receipt('relocated', origin.id, f'原单 {origin.id} 已在新位置落稿。')
        else:
            number = seal_proof(conn, key, proof)
            status = 201
            receipt = _receipt('sealed', number, f'已签存。<a href="/editions/{number}">领取印样 {number}</a>')
        return status, _render_proof(open_current_proof(conn, key), receipt)


class WorkshopHTTPServer(ThreadingHTTPServer):
    def __init__(self, address, database: str | Path, handler=WorkshopRequestHandler):
        self.database = database
        super().__init__(address, handler)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description='社区易读手册校样台')
    commands = parser.add_subparsers(dest='command', required=True)
    init = commands.add_parser('init', help='建立数据库并补齐样例节')
    init.add_argument('--db', type=Path, default=Path('workshop.sqlite3'))
    serve = commands.add_parser('serve', help='运行本机网页服务')
    serve.add_argument('--db', type=Path, default=Path('workshop.sqlite3'))
    serve.add_argument('--port', type=int, default=8000)
    args = parser.parse_args(argv)
    initialize_database(args.db)
    if args.command == 'init':
        with closing(connect_database(args.db)) as conn:
            created = initialize_sample(conn)
        print(f'已补齐 {len(created)} 个样例节')
        return
    with WorkshopHTTPServer(('127.0.0.1', args.port), args.db) as server:
        print(f'校样台 http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
