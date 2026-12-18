import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.morphism.plugins import e5_bge


def leaf(item_id, text, side):
    return {
        "id": item_id,
        "side": side,
        "text": text,
        "title": text,
        "body": "",
        "page": 1,
        "kind": "clause",
        "doc": f"{side}.pdf",
    }


def test_plugin_contract(monkeypatch):
    monkeypatch.setattr(
        e5_bge,
        "_e5_score",
        lambda left, right: 0.95,
    )
    monkeypatch.setattr(
        e5_bge,
        "_bge_score",
        lambda left, right: (_ for _ in ()).throw(
            AssertionError("BGE не должен вызываться")
        ),
    )

    result = e5_bge.links(
        [
            leaf(
                "left-1",
                "Подготовить карту коммуникаций",
                "left",
            )
        ],
        [
            leaf(
                "right-1",
                "Карта коммуникаций подготовлена",
                "right",
            )
        ],
    )

    assert result == [
        {
            "source": "left-1",
            "target": "right-1",
            "strength": 0.95,
        }
    ]


def test_bge_is_used_for_uncertain_e5_pair(monkeypatch):
    calls = []

    monkeypatch.setattr(
        e5_bge,
        "_e5_score",
        lambda left, right: 0.70,
    )

    def fake_bge(left, right):
        calls.append((left, right))
        return 0.91

    monkeypatch.setattr(e5_bge, "_bge_score", fake_bge)

    result = e5_bge.links(
        [
            leaf(
                "left-1",
                "Техническая поддержка кабинета",
                "left",
            )
        ],
        [
            leaf(
                "right-1",
                "Консультация на выставке",
                "right",
            )
        ],
    )

    assert len(calls) == 1
    assert result == [
        {
            "source": "left-1",
            "target": "right-1",
            "strength": 0.91,
        }
    ]


def test_strength_has_morpheus_shape(monkeypatch):
    monkeypatch.setattr(
        e5_bge,
        "_e5_score",
        lambda left, right: 0.80,
    )
    monkeypatch.setattr(
        e5_bge,
        "_bge_score",
        lambda left, right: 0.60,
    )

    result = e5_bge.links(
        [
            leaf(
                "left-1",
                "Провести вебинар",
                "left",
            )
        ],
        [
            leaf(
                "right-1",
                "Вебинар отменён",
                "right",
            )
        ],
    )

    assert len(result) == 1
    assert set(result[0]) == {
        "source",
        "target",
        "strength",
    }
    assert 0 <= result[0]["strength"] <= 1


def test_empty_sides_return_no_links():
    assert e5_bge.links([], []) == []