"""Rejeu CPU hors réseau du checkpoint figé ; sorties sans texte, sans entraînement."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import time
from pathlib import Path

LABELS = ("AFFIRMATION", "OPINION", "AUTRE")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--expected", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Sortie existante : refus d'écraser.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    import torch
    from peft import PeftConfig, PeftModel
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.set_num_threads(4)
    rows = [
        json.loads(line)
        for line in args.dataset.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    ids = json.loads(args.split.read_text(encoding="utf-8-sig"))["test_ids"]
    by_id = {r["id"]: r for r in rows}
    if len(by_id) != len(rows) or len(set(ids)) != len(ids):
        raise SystemExit("IDs dupliqués : arrêt.")
    with args.expected.open(encoding="utf-8-sig", newline="") as f:
        expected_rows = list(csv.DictReader(f))
    expected = {r["id"]: r["label_predit"] for r in expected_rows}
    if len(expected) != len(expected_rows) or set(expected) != set(ids):
        raise SystemExit("IDs des prédictions historiques non conformes au split.")
    cfg = PeftConfig.from_pretrained(str(args.checkpoint), local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(str(args.checkpoint), local_files_only=True)
    torch.manual_seed(42)
    model = AutoModelForSequenceClassification.from_pretrained(
        cfg.base_model_name_or_path,
        num_labels=3,
        local_files_only=True,
        id2label=dict(enumerate(LABELS)),
        label2id={v: i for i, v in enumerate(LABELS)},
    )
    model = PeftModel.from_pretrained(model, str(args.checkpoint), local_files_only=True).eval()
    output = []
    started = time.perf_counter()
    for offset in range(0, len(ids), 8):
        batch_ids = ids[offset : offset + 8]
        encoded = tokenizer(
            [by_id[i]["text"] for i in batch_ids],
            padding=True,
            truncation=True,
            max_length=256,
            return_tensors="pt",
        )
        with torch.inference_mode():
            probs = torch.softmax(model(**encoded).logits, dim=-1).tolist()
        for item_id, values in zip(batch_ids, probs, strict=True):
            label = LABELS[max(range(3), key=values.__getitem__)]
            if label != expected[item_id]:
                raise SystemExit(
                    "Argmax différent d'une prédiction historique : arrêt sans export."
                )
            output.append({"id": item_id, **dict(zip(LABELS, values, strict=True))})
        print(f"Progression : {len(output)}/{len(ids)}", flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["id", *LABELS])
        writer.writeheader()
        writer.writerows(output)
    manifest = {
        "operation": "rejeu descriptif CPU hors réseau, sans entraînement",
        "n": len(output),
        "historical_argmax_identical": True,
        "seconds": time.perf_counter() - started,
        "checkpoint_adapter_sha256": hashlib.sha256(
            (args.checkpoint / "adapter_model.safetensors").read_bytes()
        ).hexdigest(),
        "input_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (args.dataset, args.split, args.expected)
        },
        "output_sha256": hashlib.sha256(args.output.read_bytes()).hexdigest(),
        "torch": torch.__version__,
        "device": "cpu",
        "max_length": 256,
        "text_mode": "raw",
    }
    args.output.with_suffix(".manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(json.dumps({"n": len(output), "argmax_identical": True, "seconds": manifest["seconds"]}))


if __name__ == "__main__":
    main()
