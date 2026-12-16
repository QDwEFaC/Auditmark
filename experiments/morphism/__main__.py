"""Прогон кограницы. Учебные комплекты, затем один раз отложенные и перенос."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from experiments.morphism.gold import EXPECT
from experiments.morphism.operators import coboundaries
from experiments.morphism.read import OUT, load, load_all
from experiments.morphism.score import clean, score_one

SYNTH = Path(__file__).resolve().parents[2].parent / "32-mec" / "input" / "synthetic"


def _synthetic(split: str) -> list[tuple[dict, dict]]:
    found = []
    for manifest_path in sorted(SYNTH.glob("*/manifest.json")):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest["split"] != split:
            continue
        spec = {
            "id": manifest["id"],
            "root": str(manifest_path.parent),
            "contract": "Договор.pdf",
        }
        if (manifest_path.parent / "Дополнительное соглашение.pdf").exists():
            spec["addendum"] = "Дополнительное соглашение.pdf"
        found.append((spec, manifest))
    return found


def _run_split(split: str) -> list[dict]:
    rows = []
    for spec, manifest in _synthetic(split):
        bundle = load(spec)
        findings, edges = coboundaries(bundle)
        scored = score_one(bundle.id, findings, bundle.text(), manifest["expect"])
        scored["edges"] = len(edges)
        rows.append(scored)
        print(
            bundle.id,
            "findings", len(findings),
            "missed", scored["missed"],
            "unexpected", [item.get("key") for item in scored["unexpected"]],
        )
    return rows


def _transfer() -> list[dict]:
    rows = []
    for bundle in load_all():
        findings, edges = coboundaries(bundle)
        scored = score_one(bundle.id, findings, bundle.text(), EXPECT[bundle.id])
        scored["edges"] = len(edges)
        rows.append(scored)
    return rows


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "train"
    OUT.mkdir(parents=True, exist_ok=True)
    if mode == "train":
        rows = _run_split("train")
        print("ok" if clean(rows) else "gaps")
        return
    if mode == "holdout":
        rows = _run_split("holdout")
        payload = {"ok": clean(rows), "packages": rows}
        (OUT / "holdout.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print("holdout", "ok" if payload["ok"] else "gaps")
        return
    if mode == "transfer":
        rows = _transfer()
        payload = {"ok": clean(rows), "packages": rows}
        (OUT / "transfer.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print("transfer", "ok" if payload["ok"] else "gaps")
        return
    raise SystemExit(f"неизвестный режим {mode}")


if __name__ == "__main__":
    main()
