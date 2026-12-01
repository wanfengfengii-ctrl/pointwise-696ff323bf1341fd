from contextlib import ExitStack, closing
from dataclasses import dataclass, field
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from draft.sample import initialize_sample
from proof.pages import WorkshopHTTPServer, WorkshopRequestHandler
from revision.commit import connect_database, initialize_database


READING = '/sections/workshop/reading'
ORIGINAL = ['请先坐好', '打开手册', '找到这一页', '我们一起读']
REPLACEMENT = ['请看第一页', '用手指找到标题']
CHANGED = [ORIGINAL[0], *REPLACEMENT, ORIGINAL[-1]]
P = '这里停一下'
Q = '可再读一遍'


@dataclass
class BrowserForm:
    action: str
    hidden: dict[str, str] = field(default_factory=dict)
    options: dict[str, list[tuple[str, str]]] = field(default_factory=dict)


@dataclass(frozen=True)
class Entry:
    text: str
    attrs: dict[str, str]

    @property
    def number(self):
        for attribute in ('data-sentence', 'data-annotation', 'data-pending'):
            if attribute in self.attrs:
                return int(self.attrs[attribute])
        raise ValueError('该页面条目没有编号')


class Page(HTMLParser):
    def __init__(self, status, html):
        super().__init__(convert_charrefs=True)
        self.status = status
        self.html = html
        self.forms = {}
        self.sentences = []
        self.notes = []
        self.pending = []
        self.proof = None
        self.receipt = None
        self._form = None
        self._select = None
        self._capture = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == 'form' and 'id' in data:
            self._form = BrowserForm(data['action'])
            self.forms[data['id']] = self._form
        elif tag == 'input' and self._form is not None and data.get('type') == 'hidden':
            self._form.hidden[data['name']] = data['value']
        elif tag == 'select' and self._form is not None:
            self._select = data['name']
            self._form.options[self._select] = []
        elif tag == 'option' and self._select is not None:
            self._capture = (tag, self._form.options[self._select], data, [])
        elif tag == 'h1' and data.get('id') == 'proof':
            self.proof = int(data['data-proof'])
        elif tag == 'p' and data.get('id') == 'receipt':
            self.receipt = (data['data-result'], int(data['data-number']))
        elif tag == 'p' and 'data-sentence' in data:
            self._capture = (tag, self.sentences, data, [])
        elif tag == 'span' and 'data-annotation' in data:
            self._capture = (tag, self.notes, data, [])
        elif tag == 'span' and 'data-pending' in data:
            self._capture = (tag, self.pending, data, [])

    def handle_data(self, data):
        if self._capture is not None:
            self._capture[3].append(data)

    def handle_endtag(self, tag):
        if self._capture is not None and self._capture[0] == tag:
            _, output, attrs, text = self._capture
            if tag == 'option':
                output.append((attrs['value'], ''.join(text)))
            else:
                output.append(Entry(''.join(text), attrs))
            self._capture = None
        if tag == 'select':
            self._select = None
        elif tag == 'form':
            self._form = None

    @property
    def text(self):
        return [entry.text for entry in self.sentences]

    @property
    def note_text(self):
        return [entry.text for entry in self.notes]

    @property
    def pending_text(self):
        return [entry.text for entry in self.pending]

    def gap(self, after):
        return self.forms['annotate'].options['choice'][2 * after][0]

    def sentence(self, position):
        return self.forms['annotate'].options['choice'][2 * position - 1][0]


class Browser:
    def __init__(self, root):
        self.root = root
        self.opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def _open(self, request):
        try:
            response = self.opener.open(request, timeout=5)
        except HTTPError as error:
            response = error
        with closing(response):
            return Page(response.status, response.read().decode('utf-8'))

    def get(self, path):
        return self._open(Request(self.root + path))

    def send(self, path, fields):
        data = urlencode(fields).encode('ascii')
        return self._open(Request(
            self.root + path, data=data, headers={'Content-Type': 'application/x-www-form-urlencoded'}
        ))

    def post(self, page, form_id, **values):
        form = page.forms[form_id]
        return self.send(form.action, {**form.hidden, **values})


class QuietHandler(WorkshopRequestHandler):
    def log_request(self, code='-', size='-'):
        pass


class Workshop:
    def __enter__(self):
        with ExitStack() as stack:
            directory = stack.enter_context(TemporaryDirectory(prefix='workshop-proof-'))
            self.database = Path(directory) / 'workshop.sqlite3'
            initialize_database(self.database)
            with self.connect() as conn:
                initialize_sample(conn)
            server = stack.enter_context(WorkshopHTTPServer(('127.0.0.1', 0), self.database, QuietHandler))
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
            thread.start()
            stack.callback(thread.join)
            stack.callback(server.shutdown)
            self.root = f'http://127.0.0.1:{server.server_port}'
            self._cleanup = stack.pop_all()
        return self

    def __exit__(self, *details):
        self._cleanup.close()

    def browser(self):
        return Browser(self.root)

    def connect(self):
        return closing(connect_database(self.database))


class WorkshopCase(unittest.TestCase):
    def setUp(self):
        self.workshop = self.enterContext(Workshop())
        self.browser = self.workshop.browser()
        self.base = self.browser.get(READING)
        self.assertEqual(self.base.status, 200)

    def replace(self, page=None, *, start=2, end=3, text='\n'.join(REPLACEMENT)):
        page = self.base if page is None else page
        result = self.browser.post(page, 'replace', start=page.sentence(start), end=page.sentence(end), text=text)
        self.assertEqual(result.status, 201, result.html)
        self.assertEqual(result.receipt[0], 'replaced')
        return result, result.receipt[1]

    def withdraw(self, page, number):
        result = self.browser.post(page, f'withdraw-{number}')
        self.assertEqual(result.status, 200, result.html)
        self.assertEqual(result.receipt, ('withdrawn', number))
        return result

    def annotate(self, page, choice, text, *, state='placed', browser=None):
        browser = self.browser if browser is None else browser
        result = browser.post(page, 'annotate', choice=choice, text=text)
        self.assertEqual(result.status, 201, result.html)
        self.assertEqual(result.receipt[0], state)
        return result, result.receipt[1]

    def seal(self, page):
        result = self.browser.post(page, 'seal')
        self.assertEqual(result.status, 201, result.html)
        self.assertEqual(result.receipt[0], 'sealed')
        return result.receipt[1]
