"""Prepare a small, filtered SFT dataset from the downloaded public corpus."""

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "raw" / "anthropomatery_ver1.jsonl"
OUTPUT = ROOT / "data" / "processed"
SEED = 42

# Keep only records that actually discuss human factors / posture / seated
# workplace comfort. The source rows and their answers are preserved verbatim.
RELEVANT = (
    "ergonomic", "ergonomics", "human factors", "posture", "sitting",
    "seated", "workstation", "work station", "comfort", "musculoskeletal",
    "neck pain", "back pain", "occupational", "body dimensions",
)


def main():
    records = []
    seen = set()
    with SOURCE.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            question = str(row.get("question", "")).strip()
            answer = str(row.get("answer", "")).strip()
            context = str(row.get("context", "")).strip()
            searchable = f"{question} {context}".casefold()
            key = question.casefold()
            if not question or not answer or not any(term in searchable for term in RELEVANT):
                continue
            if key in seen:
                continue
            seen.add(key)
            records.append({
                "prompt": (
                    "Answer the question using the supplied source context. "
                    "If the source does not support wellness or ergonomic advice, "
                    "state only what it says and do not make medical claims.\n\n"
                    f"Context: {context}\n\nQuestion: {question}"
                ),
                "completion": answer,
            })

    if len(records) < 2:
        raise RuntimeError(f"Only {len(records)} relevant source records; cannot split train/validation.")
    random.Random(SEED).shuffle(records)
    valid_count = max(1, round(len(records) * 0.1))
    validation = records[:valid_count]
    train = records[valid_count:]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train.jsonl", train), ("validation.jsonl", validation)):
        with (OUTPUT / name).open("w", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    manifest = {
        "dataset": "JatinkInnovision/Anthropometry_Ergonomics",
        "source_file": "data/raw/anthropomatery_ver1.jsonl",
        "source_url": "https://huggingface.co/datasets/JatinkInnovision/Anthropometry_Ergonomics",
        "license": "Apache-2.0 (upstream dataset card)",
        "selection": "Rows matching the explicit relevance terms in prepare_dataset.py; original answers retained verbatim.",
        "seed": SEED,
        "train_rows": len(train),
        "validation_rows": len(validation),
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Prepared {len(train)} training and {len(validation)} validation rows from the downloaded public dataset.")


if __name__ == "__main__":
    main()
