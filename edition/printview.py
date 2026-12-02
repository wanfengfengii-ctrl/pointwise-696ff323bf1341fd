from collections import defaultdict
from html import escape

from draft.sentences import Sentence
from edition.readback import SealedEdition
from proof.choices import Choice, build_choices
from review.origins import AnnotationOrigin
from review.placement import PlacedAnnotation


def render_origin(origin: AnnotationOrigin) -> str:
    return (
        f'<span class="origin">原单 {origin.id} · '
        f'<a href="/proofs/{origin.proof_id}">校样 {origin.proof_id}</a> · '
        f'{escape(origin.original.label)}</span>'
    )


def render_reading_text(
    sentences: tuple[Sentence, ...], choices: tuple[Choice, ...], placed: tuple[PlacedAnnotation, ...]
) -> str:
    if not sentences:
        return '<p id="empty-section">本节为空。</p>'
    texts = {sentence.id: sentence.text for sentence in sentences}
    groups = defaultdict(list)
    for annotation in placed:
        groups[annotation.target.token].append(annotation)
    items = []
    sentence_number = 0
    for choice in choices:
        token = escape(choice.token)
        if choice.kind == 'sentence':
            sentence_number += 1
            content = (
                f'<span class="line-number" aria-hidden="true">{sentence_number}</span>'
                f'<p class="sentence" data-sentence="{choice.left}">{escape(texts[choice.left])}</p>'
            )
        elif groups[choice.token]:
            content = f'<p class="gap-label">{escape(choice.label)}</p>'
        else:
            continue
        notes = []
        for entry in groups[choice.token]:
            origin = entry.origin
            notes.append(
                f'<li><span data-annotation="{origin.id}" data-target="{token}" '
                f'data-origin="{origin.proof_id}" data-sequence="{origin.sequence}" '
                f'data-location="{entry.location_proof}">{escape(origin.text)}</span>'
                f'{render_origin(origin)}</li>'
            )
        if notes:
            content += '<ul class="annotations">' + ''.join(notes) + '</ul>'
        items.append(f'<li data-position="{token}" class="{choice.kind}">{content}</li>')
    return '<ol class="reading" id="proof-body">' + ''.join(items) + '</ol>'


def render_print_view(edition: SealedEdition, *, print_page: bool = False) -> str:
    payload = edition.payload
    content = render_reading_text(payload.sentences, build_choices(payload.sentences), payload.placed)
    root = f'/editions/{edition.number}'
    return_link = f'<a href="{root}">返回签样</a>' if print_page else f'<a href="{root}/print">打开打印页</a>'
    return_reading_link = f'<a href="{root}/return-reading">单层附读发行</a>'
    entry_section = ''
    if not print_page:
        entry_section = (
            '<section class="return-entry"><h2>附读发行</h2>'
            '<p>两处「停一停」可各领同册已签附样，并按本印样的独立句次指定回位；'
            '附纸与回条按当班额度安排，签出后按发行号重印领件表与各件。</p>'
            f'<p><a class="button-link" href="{root}/return-reading">进入附读编排页</a></p></section>'
        )
    return (
        f'<nav class="screen"><a href="{payload.key.path}">当前校样</a> {return_link} {return_reading_link}</nav>'
        f'<h1 id="edition" data-number="{edition.number}">领读印样 {edition.number}</h1>'
        f'<p>{escape(payload.key.manual)} / {escape(payload.key.section)} · '
        f'<a href="/proofs/{payload.proof_id}">签存校样 {payload.proof_id}</a></p>{content}{entry_section}'
    )
