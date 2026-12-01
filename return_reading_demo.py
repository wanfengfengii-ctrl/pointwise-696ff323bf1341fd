import json
from pathlib import Path

from tests.http_fixture import Workshop


SAMPLE = Path(__file__).resolve().parent / "samples" / "return_reading.json"


def require_equal(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label}: {actual!r} != {expected!r}")


def create_editions(browser, sample):
    editions = {}
    for source in sample["sections"]:
        section = source["section"]
        page = browser.post(
            browser.get("/"), "intake", manual=sample["manual"], section=section,
            text="\n".join(source["sentences"]),
        )
        require_equal(f"{section} 导入", page.status, 201)
        note = source.get("note")
        if note is not None:
            page = browser.post(page, "annotate", choice=page.sentence(note["position"]), text=note["text"])
            require_equal(f"{section} 补注", page.status, 201)
            require_equal(f"{section} 落稿", page.receipt[0], "placed")
        sealed = browser.post(page, "seal")
        require_equal(f"{section} 签样", sealed.status, 201)
        action, number = sealed.receipt
        require_equal(f"{section} 签样回执", action, "sealed")
        printed = browser.get(f"/editions/{number}/print")
        require_equal(f"{section} 领取", printed.status, 200)
        require_equal(f"{section} 正文", printed.text, source["sentences"])
        require_equal(f"{section} 补注读回", printed.note_text, [note["text"]] if note else [])
        identities = [entry.number for entry in printed.sentences]
        require_equal(f"{section} 独立句次", len(set(identities)), len(source["sentences"]))
        editions[section] = {
            "number": number, "sentence_ids": identities, "text": printed.text, "notes": printed.note_text,
        }
    return editions


def preview_inputs(sample, editions):
    for case in sample["cases"]:
        main = editions[case["main"]]
        sentence_ids = main["sentence_ids"]
        routes = [
            f"{sentence_ids[entry - 1]} {editions[aside]['number']} {sentence_ids[target - 1]}"
            for entry, aside, target in case["routes"]
        ]
        yield {
            "case": case["name"],
            "path": f"/editions/{main['number']}/return-reading/preview",
            "form": {"papers": case["papers"], "slips": case["slips"], "routes": "\n".join(routes)},
            "expected_issuable": case["issuable"],
        }


def main():
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    with Workshop() as workshop:
        editions = create_editions(workshop.browser(), sample)
        print(json.dumps({
            "普通印样实读": editions,
            "附读预览输入": list(preview_inputs(sample, editions)),
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
