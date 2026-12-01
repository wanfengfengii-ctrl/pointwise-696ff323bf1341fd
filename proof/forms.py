from collections.abc import Collection, Mapping
from html import escape
from urllib.parse import parse_qs

from proof.choices import Choice
from proof.contexts import ProofContext


def _hidden(name: str, value: int) -> str:
    return f'<input type="hidden" name="{escape(name)}" value="{value}">'


def _form(form_id: str, action: str, fields: str, label: str) -> str:
    return (
        f'<form id="{escape(form_id)}" method="post" action="{escape(action)}">'
        f'{fields}<button type="submit">{escape(label)}</button></form>'
    )


def _select(name: str, label: str, choices: tuple[Choice, ...]) -> str:
    options = ''.join(
        f'<option value="{escape(choice.token)}">{escape(choice.label)}</option>' for choice in choices
    )
    return f'<label>{escape(label)}<select name="{escape(name)}" required>{options}</select></label>'


def render_replace_form(proof: ProofContext) -> str:
    sentences = tuple(choice for choice in proof.choices if choice.kind == 'sentence')
    if not sentences:
        return ''
    fields = _hidden('proof', proof.number)
    fields += _select('start', '起句', sentences) + _select('end', '止句', sentences)
    fields += '<label>新句组，每行一句。留空则删除。<textarea name="text" rows="3"></textarea></label>'
    return _form('replace', proof.key.path + '/replace', fields, '办理换句')


def render_annotation_form(proof: ProofContext) -> str:
    if not proof.choices:
        return ''
    fields = _hidden('proof', proof.number) + _select('choice', '补注位置', proof.choices)
    fields += '<label>补注<textarea name="text" rows="2" required></textarea></label>'
    return _form('annotate', proof.key.path + '/annotate', fields, '提交补注')


def render_relocation_form(proof: ProofContext, annotation_id: int) -> str:
    if not proof.choices:
        return ''
    fields = _hidden('proof', proof.number) + _hidden('annotation', annotation_id)
    fields += _select('choice', '新位置', proof.choices)
    return _form(f'relocate-{annotation_id}', proof.key.path + '/relocate', fields, '重新定位')


def render_control_form(form_id: str, action: str, fields: Mapping[str, int], label: str) -> str:
    return _form(form_id, action, ''.join(_hidden(key, value) for key, value in fields.items()), label)


def render_intake_form() -> str:
    fields = (
        '<label>册号<input name="manual" required></label>'
        '<label>节号<input name="section" required></label>'
        '<label>初稿，每行一句<textarea name="text" rows="5"></textarea></label>'
    )
    return _form('intake', '/sections', fields, '建立初稿节')


def parse_editorial_form(body: bytes, required: Collection[str]) -> dict[str, str]:
    values = parse_qs(
        body.decode('utf-8'), keep_blank_values=True, strict_parsing=True,
        errors='strict', max_num_fields=16,
    )
    if set(values) != set(required) or any(len(entries) != 1 for entries in values.values()):
        raise ValueError('表单字段缺失、重复或无法识别')
    return {name: entries[0] for name, entries in values.items()}
