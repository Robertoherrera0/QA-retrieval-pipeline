import json
import random
import sys
from pathlib import Path

SEED = 8001


def usable_answer(answers):
    for a in answers:
        a = a["answer"]
        if a["unanswerable"] or a["yes_no"] is not None:
            continue
        text = " ".join(a["extractive_spans"]) or a["free_form_answer"]
        if text.strip():
            return text.strip()
    return None


def main(source, target):
    papers = json.loads(Path(source).read_text())
    items = []
    for paper_id, paper in papers.items():
        paragraphs = [{"title": "Abstract", "text": paper["abstract"]}]
        for section in paper["full_text"]:
            for text in section["paragraphs"]:
                if text.strip():
                    paragraphs.append({"title": section["section_name"] or "Section", "text": text})
        for qa in paper["qas"]:
            answer = usable_answer(qa["answers"])
            if answer:
                items.append({"id": qa["question_id"], "question": qa["question"], "answer": answer,
                              "paragraphs": paragraphs, "gold_titles": []})
    random.Random(SEED).shuffle(items)
    with open(target, "w") as f:
        for item in items:
            f.write(json.dumps(item) + "\n")
    print(len(items), "questions from", len(papers), "papers")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
