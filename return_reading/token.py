"""预览确认值：把所见预览对应的请求签名成不透明 token。

签出时只接受本服务预览页签发的确认值；token 自带来源请求（主样号、额度、路由），
签出端会重新连库校验并重新求解，保证“无法兑现所见预览”时返回 409 而不落件。
"""

import base64
import hashlib
import hmac
import json

from draft.sections import Conflict

_SECRET = b'pointwise-return-reading-confirmation-v1'
_VERSION = 1


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


def _b64decode(text: str) -> bytes:
    padding = '=' * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def encode_preview(main: int, paper_quota: int, slip_quota: int, routes) -> str:
    body_object = {
        'v': _VERSION,
        'm': main,
        'p': paper_quota,
        's': slip_quota,
        'r': [[route.entry, route.aside, route.ret] for route in routes],
    }
    body = _b64encode(json.dumps(body_object, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
    signature = hmac.new(_SECRET, body.encode('ascii'), hashlib.sha256).hexdigest()
    return f'{body}.{signature}'


def decode_preview(token: str) -> dict:
    """解码并验签；格式问题抛 ValueError（400），签名/内容不可兑现抛 Conflict（409）。"""
    if not isinstance(token, str) or len(token) > 8192:
        raise ValueError('预览确认值无效')
    parts = token.split('.')
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError('预览确认值格式无效，请回到预览页重新确认')
    body, signature = parts
    expected = hmac.new(_SECRET, body.encode('ascii'), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise Conflict('预览确认值已失效或被改动，无法兑现所见预览，请重新预览')
    try:
        data = json.loads(_b64decode(body).decode('utf-8'))
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError('预览确认值内容无法读取，请重新预览') from error
    if not isinstance(data, dict) or data.get('v') != _VERSION:
        raise ValueError('预览确认值版本不受支持，请重新预览')
    main = data.get('m')
    paper_quota = data.get('p')
    slip_quota = data.get('s')
    routes = data.get('r')
    if (
        not isinstance(main, int) or main <= 0
        or not isinstance(paper_quota, int) or paper_quota < 0
        or not isinstance(slip_quota, int) or slip_quota < 0
        or not isinstance(routes, list) or not routes
    ):
        raise ValueError('预览确认值缺少有效编排内容，请重新预览')
    for row in routes:
        if not (isinstance(row, list) and len(row) == 3
                and all(isinstance(value, int) and value > 0 for value in row)):
            raise ValueError('预览确认值中的路由格式无效，请重新预览')
    return data
