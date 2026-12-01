from dataclasses import dataclass

from draft.sentences import Sentence


@dataclass(frozen=True)
class Choice:
    kind: str
    left: int | None
    right: int | None
    label: str

    @property
    def token(self) -> str:
        if self.kind == 'sentence':
            return f's:{self.left}'
        return f'g:{self.left or 0}:{self.right or 0}'


def build_choices(sentences: tuple[Sentence, ...]) -> tuple[Choice, ...]:
    if not sentences:
        return ()
    labels = [f'第{index}句「{sentence.text}」' for index, sentence in enumerate(sentences, 1)]
    choices = [Choice('gap', None, sentences[0].id, f'节首 · {labels[0]}前')]
    for index, sentence in enumerate(sentences):
        choices.append(Choice('sentence', sentence.id, None, labels[index]))
        if index + 1 < len(sentences):
            next_sentence = sentences[index + 1]
            label = f'{labels[index]}与{labels[index + 1]}之间'
            choices.append(Choice('gap', sentence.id, next_sentence.id, label))
    choices.append(Choice('gap', sentences[-1].id, None, f'节末 · {labels[-1]}后'))
    return tuple(choices)


def resolve_offered_choice(choices: tuple[Choice, ...], token: str) -> Choice:
    for choice in choices:
        if choice.token == token:
            return choice
    raise ValueError('该位置不属于所见校样')
