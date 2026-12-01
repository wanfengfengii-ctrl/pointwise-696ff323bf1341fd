import json

from tests.http_fixture import CHANGED, ORIGINAL, P, Q, READING, REPLACEMENT, Workshop


def require_equal(label, actual, expected):
    if actual != expected:
        raise AssertionError(f'{label}: expected {expected!r}, received {actual!r}')


def main():
    with Workshop() as workshop:
        editor = workshop.browser()
        first_reviewer = workshop.browser()
        second_reviewer = workshop.browser()
        page = editor.get(READING)
        require_equal('初稿', page.text, ORIGINAL)
        changed = editor.post(
            page, 'replace', start=page.sentence(2), end=page.sentence(3), text='\n'.join(REPLACEMENT),
        )
        require_equal('换句响应', changed.status, 201)
        require_equal('换句正文', changed.text, CHANGED)
        replacement = changed.receipt[1]
        left = first_reviewer.get(READING)
        right = second_reviewer.get(READING)
        first = first_reviewer.post(left, 'annotate', choice=left.gap(2), text=P)
        second = second_reviewer.post(right, 'annotate', choice=right.gap(4), text=Q)
        require_equal('两笔正式落稿', (first.receipt[0], second.receipt[0]), ('placed', 'placed'))
        require_equal('撤回前补注', second.note_text, [P, Q])
        sealed = editor.post(second, 'seal')
        require_equal('签样响应', sealed.status, 201)
        require_equal('签样回执', sealed.receipt[0], 'sealed')
        edition = sealed.receipt[1]
        print_path = f'/editions/{edition}/print'
        before = editor.get(print_path)
        restored = editor.post(second, f'withdraw-{replacement}')
        require_equal('撤回响应', restored.status, 200)
        require_equal('节末补注位置', restored.notes[0].attrs['data-target'], restored.gap(4))
        require_equal('待定位原选择', restored.pending[0].attrs['data-choice'], left.gap(2))
        actual = {
            '正文': restored.text,
            '补注': restored.note_text,
            '待定位': [{'内容': entry.text, '所见校样': int(entry.attrs['data-origin'])} for entry in restored.pending],
        }
        expected = {'正文': ORIGINAL, '补注': [Q], '待定位': [{'内容': P, '所见校样': left.proof}]}
        require_equal('V3 撤回后的校样', actual, expected)
        readback = editor.get(print_path)
        require_equal('同号取件', readback.html, before.html)
        downstream_actual = {
            '正文': readback.text,
            '补注': readback.note_text,
            '出处': [int(entry.attrs['data-origin']) for entry in readback.notes],
        }
        downstream_expected = {'正文': CHANGED, '补注': [P, Q], '出处': [left.proof, right.proof]}
        require_equal('V3 固定印样', downstream_actual, downstream_expected)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'V3',
            'input': {'初稿': ORIGINAL, '换入': REPLACEMENT, '原位置': ['X/Y间', 'D后'], '补注': [P, Q]},
            'expected': expected,
            'actual': actual,
            'downstream_expected': downstream_expected,
            'downstream_actual': downstream_actual,
            'code_paths': ['proof/pages.py', 'revision/withdraw.py', 'review/placement.py', 'edition/readback.py'],
            'oracle': '按 A、B、C、D 手算。X/Y 消失，D 和节尾仍相邻，早签的 A、X、Y、D 印样仍有两笔意见。',
        }, ensure_ascii=False))


if __name__ == '__main__':
    main()
