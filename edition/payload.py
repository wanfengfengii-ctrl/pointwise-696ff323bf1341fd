from dataclasses import asdict, dataclass
import json

from draft.sections import SectionKey
from draft.sentences import Sentence
from proof.contexts import ProofContext
from review.placement import PlacedAnnotation


@dataclass(frozen=True)
class SealedPayload:
    proof_id: int
    key: SectionKey
    sentences: tuple[Sentence, ...]
    placed: tuple[PlacedAnnotation, ...]


def capture_payload(proof: ProofContext) -> SealedPayload:
    return SealedPayload(proof.number, proof.key, proof.sentences, proof.placed)


def encode_payload(payload: SealedPayload) -> str:
    return json.dumps(asdict(payload), ensure_ascii=False)


def decode_payload(data: str) -> SealedPayload:
    payload = json.loads(data)
    return SealedPayload(
        payload['proof_id'], SectionKey(**payload['key']),
        tuple(Sentence(**value) for value in payload['sentences']),
        tuple(PlacedAnnotation.from_data(value) for value in payload['placed']),
    )
