from html import escape

STYLE = '''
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
table.collection { border-collapse: collapse; width: 100%; margin: .75rem 0; }
table.collection th, table.collection td { border: 1px solid #d1ded4; padding: .45rem .6rem; text-align: start; vertical-align: top; }
table.collection th { background: #eef4ee; }
.piece-chip { display: inline-block; margin: .1rem .25rem .1rem 0; padding: .1rem .5rem; border: 1px solid #9dbfae; border-radius: 999px; background: #f2f8f3; white-space: nowrap; }
.marker { font-weight: 600; }
.marker .same-text { color: #8a5a12; }
.usage { font-size: 1.05rem; }
.usage .ok { color: #225746; font-weight: 700; }
@media print { :root { background: #fff; } main { border: 0; padding: 0; } .screen { display: none; } li { break-inside: avoid; } table.collection tr { break-inside: avoid; } }
'''


def document(title: str, content: str) -> str:
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{escape(title)}</title><style>{STYLE}</style></head>'
        f'<body><main>{content}</main></body></html>'
    )


def receipt_paragraph(result: str, number: int, label: str) -> str:
    return f'<p id="receipt" data-result="{escape(result)}" data-number="{number}">{label}</p>'
