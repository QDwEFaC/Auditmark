import json
import time
from pathlib import Path
from sentence_transformers import SentenceTransformer, util

# Путь к файлу с парами
PAIRS_FILE = Path("sch/examples/match_pairs.json")
OUTPUT_FILE = Path("tests/models/runs/2026-12-13-frida.json")
# Порог для same_work (если сходство выше — считаем, что это одна работа)
THRESHOLD = 0.75

def main():
    if not PAIRS_FILE.exists():
        print(f"Файл {PAIRS_FILE} не найден.")
        return

    print("Загружаем модель FRIDA на CPU")
    start_time = time.time()
    model = SentenceTransformer("ai-forever/FRIDA", device="cpu")
    load_time = time.time() - start_time
    print(f"Модель загружена за {load_time:.2f} сек.")

    data = json.loads(PAIRS_FILE.read_text(encoding="utf-8"))
    
    results = []
    passed = 0
    failed = 0
    
    print(f"\n{'Кейс':<30} | {'Ожидание':<12} | {'Сходство':<10} | {'Результат'}")
    print("-" * 75)

    for case in data:
        # Пропускаем кейсы, где нет пары (например, missing_in_report)
        if not case.get("left") or not case.get("right"):
            continue
            
        left_title = case["left"]["title"]
        right_title = case["right"]["title"]
        expected = case["expect_relation"]

        # FRIDA для сравнения смысла использует префикс "paraphrase: "
        emb1 = model.encode(f"paraphrase: {left_title}", normalize_embeddings=True)
        emb2 = model.encode(f"paraphrase: {right_title}", normalize_embeddings=True)
        
        sim = util.cos_sim(emb1, emb2).item()        

        # Если сходство выше порога, модель считает это same_work
        predicted = "same_work" if sim >= THRESHOLD else "uncertain"
        
        # Проверяем, совпало ли предсказание с ожиданием
        # (Для same_work и uncertain. Если ожидание другое, мы просто пропускаем)
        is_ok = (predicted == expected)
        
        if is_ok:
            passed += 1
            status = "OK"
        else:
            failed += 1
            status = "FAIL"
            
        print(f"{case['case_id']:<30} | {expected:<12} | {sim:.3f} | {status}")
        
        results.append({
            "case_id": case["case_id"],
            "expect_relation": expected,
            "relation": predicted,
            "score": round(sim, 3),
            "ok": is_ok
        })

    # Сохраняем результат в JSON
    output_data = {
        "date": "2026-12-13",
        "approach": "frida",
        "model": "ai-forever/FRIDA",
        "command": "uv run python experiments/match/frida.py",
        "threshold": THRESHOLD,
        "passed": passed,
        "failed": failed,
        "cases": results
    }
    
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(output_data, indent=2, ensure_ascii=False), encoding="utf-8")
    
    print(f"\nРезультаты сохранены в {OUTPUT_FILE}")
    print(f"Итого: {passed} passed, {failed} failed")

if __name__ == "__main__":
    main()