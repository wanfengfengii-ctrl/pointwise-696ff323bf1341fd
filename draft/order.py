from collections.abc import Iterable, Sequence
from typing import TypeVar


T = TypeVar('T')


def validate_sentence_texts(texts: Sequence[str]) -> tuple[str, ...]:
    if isinstance(texts, (str, bytes)) or not isinstance(texts, Sequence):
        raise ValueError('句组必须是有次序的句子列表')
    normalized = []
    for text in texts:
        if not isinstance(text, str) or not text.strip():
            raise ValueError('句组不能含空白句')
        normalized.append(text.strip())
    return tuple(normalized)


def restore_sentence_order(entries: Iterable[tuple[int, T]]) -> tuple[T, ...]:
    ordered = sorted(entries, key=lambda entry: entry[0])
    positions = [position for position, _ in ordered]
    if positions != list(range(len(ordered))):
        raise RuntimeError('持久句序不连续')
    return tuple(sentence for _, sentence in ordered)


def find_run(order: tuple[int, ...], run: tuple[int, ...]) -> int | None:
    if not run:
        raise ValueError('连续句组至少需要一句')
    try:
        start = order.index(run[0])
    except ValueError:
        return None
    if order[start:start + len(run)] == run:
        return start
    return None
