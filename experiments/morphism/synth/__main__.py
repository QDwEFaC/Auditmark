"""Пишет 36 текстовых комплектов и манифесты. Операторы этот модуль не читают."""

from __future__ import annotations

import json
from pathlib import Path

from experiments.morphism.pdfwrite import convert_odt, write_odt
from experiments.morphism.synth.build import MUTATIONS, build

ROOT = Path(__file__).resolve().parents[3]
DEST = ROOT.parent / "32-mec" / "input" / "synthetic"
PROFILE = ROOT / "out" / "morphism" / "lo-profile-seq"


def main() -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    PROFILE.mkdir(parents=True, exist_ok=True)
    written = 0
    for index in range(1, len(MUTATIONS) + 1):
        package = build(index)
        folder = DEST / package["id"]
        folder.mkdir(parents=True, exist_ok=True)
        manifest = {
            "id": package["id"],
            "split": package["split"],
            "expect": package["expect"],
        }
        (folder / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        for name, pages in package["documents"].items():
            odt = folder / (Path(name).stem + ".odt")
            pdf = folder / name
            write_odt(odt, pages)
            convert_odt(odt, pdf, PROFILE)
            odt.unlink(missing_ok=True)
            written += 1
            print(written, pdf.name, package["id"])


if __name__ == "__main__":
    main()
