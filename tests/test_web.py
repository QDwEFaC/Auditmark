"""Экран принимает комплект, пишет манифест и показывает ответ pipeline.run."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

import web.app as app_module
from web.app import app


def test_unknown_role_is_rejected_before_run(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "RUNS", tmp_path)
    called = False

    def fail_run(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("run не должен вызываться")

    monkeypatch.setattr(app_module, "run", fail_run)
    response = TestClient(app).post(
        "/api/runs",
        files=[("files", ("note.txt", b"text", "text/plain"))],
        data={"roles": '["not-a-role"]'},
    )

    assert response.status_code == 400
    assert "Неизвестная роль" in response.json()["detail"]
    assert called is False


def test_report_stub_keeps_findings_and_hides_downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "RUNS", tmp_path)

    def fake_run(source_dir, out_dir=None, calc_context=None):
        manifest = json.loads((source_dir / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["documents"][0]["role"] == "report"
        assert manifest["documents"][0]["path"] == "report.txt"
        assert (source_dir / "report.txt").read_text(encoding="utf-8") == "Задача 3.2"
        if out_dir is not None:
            raise NotImplementedError("report.json")
        return {
            "package": {"package_id": manifest["package_id"], "documents": []},
            "work_items": [],
            "alignments": [],
            "findings": [
                {
                    "finding_id": "calc-1",
                    "type": "cost_not_hours_times_rate",
                    "severity": "high",
                    "confidence": 0.95,
                    "summary": "Стоимость не сходится.",
                    "manual_review": False,
                    "recommendation": None,
                    "expected": "24000",
                    "actual": "30000",
                    "evidence": [
                        {"document_id": "calculation", "page": 1, "quote": "Стоимость: 30000 руб."}
                    ],
                }
            ],
        }

    monkeypatch.setattr(app_module, "run", fake_run)
    client = TestClient(app)
    response = client.post(
        "/api/runs",
        files=[("files", ("report.txt", "Задача 3.2".encode(), "text/plain"))],
        data={"roles": '["report"]'},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["downloads_ready"] is False
    assert body["result"]["findings"][0]["actual"] == "30000"
    run_id = body["run_id"]
    saved = json.loads((tmp_path / run_id / "source" / "manifest.json").read_text(encoding="utf-8"))
    assert saved["package_id"] == run_id
    missing = client.get(f"/api/runs/{run_id}/findings.json")
    assert missing.status_code == 409
    assert client.get(f"/api/runs/{run_id}").json()["result"]["findings"][0]["finding_id"] == "calc-1"


def test_ready_report_files_are_downloadable(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "RUNS", tmp_path)

    def fake_run(source_dir, out_dir=None, calc_context=None):
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "findings.json").write_text("[]", encoding="utf-8")
        (out_dir / "findings.csv").write_text("type\n", encoding="utf-8")
        return {
            "package": {"package_id": "ready", "documents": []},
            "work_items": [],
            "alignments": [],
            "findings": [],
        }

    monkeypatch.setattr(app_module, "run", fake_run)
    client = TestClient(app)
    created = client.post(
        "/api/runs",
        files=[("files", ("calc.txt", "Итого".encode(), "text/plain"))],
        data={"roles": '["calculation"]'},
    )
    run_id = created.json()["run_id"]
    assert created.json()["downloads_ready"] is True
    assert client.get(f"/api/runs/{run_id}/findings.csv").text == "type\n"


def test_missing_stage_is_named(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "RUNS", tmp_path)

    def fake_run(*args, **kwargs):
        raise NotImplementedError("match")

    monkeypatch.setattr(app_module, "run", fake_run)
    response = TestClient(app).post(
        "/api/runs",
        files=[("files", ("spec.txt", "Задача 3.2".encode(), "text/plain"))],
        data={"roles": '["specification"]'},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Не готов этап match."


def test_second_run_is_rejected_while_the_first_holds_the_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "RUNS", tmp_path)
    app_module._lock.acquire()
    try:
        response = TestClient(app).post(
            "/api/runs",
            files=[("files", ("a.txt", b"a", "text/plain"))],
            data={"roles": '["other"]'},
        )
    finally:
        app_module._lock.release()

    assert response.status_code == 409
    assert response.json()["detail"] == "Проверка уже идет."
