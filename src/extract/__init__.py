"""Извлечение полей работы из пакета.

Пункт ТЗ: "Этап 1. Извлечение информации", целиком.
Номер и название задачи, категория, срок, трудоемкость, ставка, стоимость, итог, требование к результату, сведения о выполненной работе.
У строки одна цитата на весь WorkItem, а не отдельная цитата на каждое поле. task_number хранит идентификатор строки: номер задачи, заявки или договора.
Не решать, одна ли это работа в двух документах, и не проверять арифметику.
Сдача этих двух недель: текстовый формат тестов, таблицы калькуляции и постановки, один живой PDF. Остальные файлы комплекта в эти дни не входят.
Путь без модели сдается без видеокарты. Если страница разбирается только моделью, тест этого участка лежит в tests/models и не входит в обычный pytest.
Владелец: Ольга.

Вход: Package.
Выход: list[WorkItem]. У каждого элемента заполнены все поля типа, неизвестное значение равно None.
"""


from __future__ import annotations

import re
import httpx
import json
from pathlib import Path
from contracts import DocumentRole, Package, WorkItem

try:
    import pdfplumber
except ImportError:
    pdfplumber = None


def _to_number(raw: str | None) -> int | float | None:
    """'2 000' -> 2000 ; '12' -> 12."""
    if raw is None:
        return None
    s = str(raw).strip().replace("\xa0", " ").replace(" ", "").replace(",", ".")
    try:
        val = float(s)
        return int(val) if val.is_integer() else val
    except ValueError:
        return None


def _make_item(**kwargs) -> WorkItem:
    defaults = {
        "task_number": None, "title": None, "category": None, "deadline": None,
        "labor_hours": None, "hourly_rate": None, "cost": None,
        "result_requirements": None, "completed_work": None,
        "is_total": False, "confidence": 0.95
    }
    defaults.update(kwargs)
    return WorkItem(**defaults)


#1. Текстовая ветка
def _clean_text_title(text: str, role: str) -> str | None:
    """Убирает технические хвосты и лишние данные из названия."""
    if not text or not text.strip():
        return None
        
    # Обрезаем по ключевым словам
    for keyword in ["Трудоемкость:", "Ставка:", "Стоимость:", "Категория:", "Срок:", "Требование:"]:
        if keyword in text:
            text = text.split(keyword)[0]
    
    # Для расходов обрезаем по единицам измерения (месяц, шт, услуга) или цифрам
    if role == DocumentRole.EXPENSE:
        text = re.split(r"\s+(?:месяц|шт|услуга|руб|\d)", text)[0]
        
    return text.strip().rstrip(". ")

def _extract_from_text(text: str, doc_id: str, role: str, page_num: int) -> list[WorkItem]:
    items = []
    lines = text.splitlines()
    
    current_task = None
    
    for line in lines:
        clean_line = line.strip()
        if not clean_line:
            continue
            
        # Поиск задач
        match = re.match(r"^(?:Заявка\s+[\w\-\.]+\s+)?(?:Задача\s+)?(\d+(?:\.\d+)*)\.?\s*(.*)", clean_line, re.IGNORECASE)
        
        if match:
            task_num = match.group(1)
            rest = match.group(2)
            
            # Расходы
            if role == DocumentRole.EXPENSE:
                nums = re.findall(r"\d+(?:\s\d+)*(?:[.,]\d+)?", rest)
                cost = _to_number(nums[-1]) if nums else None
                title = _clean_text_title(rest, role)
                
                current_task = _make_item(
                    item_id=f"{doc_id}-p{page_num}-row-{len(items)}",
                    document_id=doc_id, page=page_num, quote=clean_line,
                    task_number=task_num, title=title, cost=cost
                )
                items.append(current_task)
                continue
            
            # Калькуляция
            if role == DocumentRole.CALCULATION:
                nums = re.findall(r"\d+(?:\s\d+)*(?:[.,]\d+)?", rest)
                if len(nums) >= 3:
                    labor, rate, cost = nums[-3], nums[-2], nums[-1]
                    title = _clean_text_title(rest, role)
                    current_task = _make_item(
                        item_id=f"{doc_id}-p{page_num}-row-{len(items)}",
                        document_id=doc_id, page=page_num, quote=clean_line,
                        task_number=task_num, title=title,
                        labor_hours=_to_number(labor), 
                        hourly_rate=_to_number(rate), 
                        cost=_to_number(cost)
                    )
                    items.append(current_task)
                continue
                
            # Постановка, очет, заявка
            if role in (DocumentRole.SPECIFICATION, DocumentRole.REPORT, DocumentRole.APPLICATION):
                # Категория
                category = None
                if "категория:" in rest.lower():
                    cat_match = re.search(r"категория:\s*([^.;]+)", rest, re.IGNORECASE)
                    if cat_match: category = cat_match.group(1).strip().rstrip(".")
                
                # Срок (ищем "Срок:" и "в течение ... дней")
                deadline = None
                if "срок:" in rest.lower():
                    dl_match = re.search(r"срок:\s*(\d{2}\.\d{2}\.\d{4}|\d{2}\.\d{2}\.\d{2}|[^\n;]+)", rest, re.IGNORECASE)
                    if dl_match: deadline = dl_match.group(1).strip().rstrip(".")
                elif "в течение" in rest.lower():
                    dl_match = re.search(r"в течение\s+([^\n;]+)", rest, re.IGNORECASE)
                    if dl_match: deadline = dl_match.group(1).strip().rstrip(".")
                
                # Требование
                req = None
                if "требование:" in rest.lower():
                    req_match = re.search(r"требование:\s*([^\n;]+)", rest, re.IGNORECASE)
                    if req_match: req = req_match.group(1).strip().rstrip(".")
                elif "должна содержать" in rest.lower():
                    req_match = re.search(r"(должна содержать[^\n;]+)", rest, re.IGNORECASE)
                    if req_match: req = req_match.group(1).strip().rstrip(".")

                title = _clean_text_title(rest, role)
                
                # Логика для отчетов (title и completed_work)
                completed = None
                if role == DocumentRole.REPORT:
                    if "исполнитель" in rest.lower() or "вывод:" in rest.lower():
                        completed = title
                        title = None
                    # Если текст длинный (описание) или начинается с глагола действия
                    elif title and (len(title) > 60 or any(title.lower().startswith(w) for w in ["подготовлен", "разработан", "создан", "настроен", "выполнен", "проведен"])):
                        completed = title
                        # Если это длинное описание, то title должен быть None
                        if len(title) > 60:
                            title = None
                        else:
                            title = completed
                    else:
                        if "вывод:" in rest.lower():
                            comp_match = re.search(r"вывод:\s*(.*)", rest, re.IGNORECASE)
                            if comp_match: completed = comp_match.group(1).strip().rstrip(".")

                # Ищем часы в отчете
                labor_hours = None
                if role == DocumentRole.REPORT:
                    hours_match = re.search(r"трудоемкость:\s*(\d+(?:[.,]\d+)?)", rest, re.IGNORECASE)
                    if hours_match: labor_hours = _to_number(hours_match.group(1))

                current_task = _make_item(
                    item_id=f"{doc_id}-p{page_num}-row-{len(items)}",
                    document_id=doc_id, page=page_num, quote=clean_line,
                    task_number=task_num, title=title, completed_work=completed,
                    category=category, deadline=deadline, result_requirements=req,
                    labor_hours=labor_hours
                )
                items.append(current_task)
                continue
                
        # Выводы (для отчетов)
        if role == DocumentRole.REPORT and current_task and "вывод:" in clean_line.lower():
            comp_match = re.search(r"вывод:\s*(.*)", clean_line, re.IGNORECASE)
            if comp_match:
                existing = current_task["completed_work"] or ""
                current_task["completed_work"] = (existing + " " + comp_match.group(1).strip().rstrip(".")).strip()
            current_task["quote"] += "\n" + clean_line 
            continue

        # Итоги
        if role in (DocumentRole.CALCULATION, DocumentRole.EXPENSE) and ("итого" in clean_line.lower() or "всего" in clean_line.lower()):
            nums = re.findall(r"\d+(?:\s\d+)*(?:[.,]\d+)?", clean_line)
            if nums:
                items.append(_make_item(
                    item_id=f"{doc_id}-p{page_num}-total-{len(items)}",
                    document_id=doc_id, page=page_num, quote=clean_line,
                    cost=_to_number(nums[-1]), is_total=True
                ))
                
    return items

# Запасной путь с LLM
def _extract_with_model(text: str, doc_id: str, page_num: int) -> list[WorkItem]:
    """Запасной путь: извлекает работы через локальную LLM (Qwen3 через Ollama)."""
    if not text.strip():
        return []
    
    # Усиленный промпт с примером
    prompt = f"""Ты — аудитор. Твоя задача — извлечь данные о работах из текста.
Верни ТОЛЬКО JSON-массив. Не пиши никаких объяснений, только JSON.
Каждый объект должен содержать строго эти поля:
- "task_number": строка (номер задачи) или null
- "title": строка (название работы) или null
- "labor_hours": число (часы) или null
- "hourly_rate": число (ставка) или null
- "cost": число (стоимость) или null
- "is_total": true/false

Пример:
Текст: "Задача 5. Разработка сайта. Трудоемкость: 10 часов. Ставка: 1500. Стоимость: 15000."
Ответ: [{{"task_number": "5", "title": "Разработка сайта", "labor_hours": 10, "hourly_rate": 1500, "cost": 15000, "is_total": false}}]

Теперь извлеки данные из этого текста:
{text}
"""
    
    try:
        response = httpx.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "qwen3:1.7b",
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "options": {
                    "temperature": 0.0,
                    "num_predict": 1000
                }
            },
            timeout=120.0,
        )
        response.raise_for_status()
        result = response.json()
        
        raw_json = result.get("response", "[]")
        data = json.loads(raw_json)
        
        if isinstance(data, dict):
            data = [data]
            
        items = []
        for idx, obj in enumerate(data):
            items.append(_make_item(
                item_id=f"{doc_id}-p{page_num}-model-{idx}",
                document_id=doc_id,
                page=page_num,
                quote=text[:500], 
                task_number=obj.get("task_number"),
                title=obj.get("title"),
                labor_hours=_to_number(obj.get("labor_hours")),
                hourly_rate=_to_number(obj.get("hourly_rate")),
                cost=_to_number(obj.get("cost")),
                is_total=obj.get("is_total", False),
                confidence=0.8, 
            ))
        return items
    except Exception as e:
        print(f"Ошибка LLM: {e}")
        return []


#2. PDF ветка
def _extract_from_pdf(pdf_path: Path, doc_id: str, role: str) -> list[WorkItem]:
    if not pdfplumber or not pdf_path.exists() or role == DocumentRole.OTHER:
        return []
        
    items = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page_idx, page in enumerate(pdf.pages, start=1):
            tables = page.extract_tables() or []
            page_text = page.extract_text() or ""
            
            found_total_in_tables = False
            
            for table in tables:
                if not table or len(table) < 2:
                    continue
                
                # Поиск шапки таблицы
                header_idx = -1
                col_qty = col_price = col_cost = col_title = -1
                
                for i, row in enumerate(table):
                    row_str = " ".join(str(c).lower() for c in row if c)
                    if any(kw in row_str for kw in ["кол-во", "количество", "объем", "цена", "тариф", "стоимость"]):
                        header_idx = i
                        for j, cell in enumerate(row):
                            if not cell: continue
                            c = str(cell).lower().replace("\n", " ")
                            if "кол-во" in c or "количество" in c or "объем" in c: col_qty = j
                            elif "цена" in c or "тариф" in c or "ставка" in c: col_price = j
                            elif "стоимость" in c or "сумма" in c: col_cost = j
                            elif "наимен" in c or "услуг" in c or "работ" in c: col_title = j
                        break
                
                if header_idx == -1:
                    continue

                for row in table[header_idx + 1:]:
                    if not row or all(not c for c in row): continue
                    
                    clean_row = [str(c).replace("\n", " ").strip() if c else "" for c in row]
                    quote = " ".join(c for c in clean_row if c)                    
       
                    qty = _to_number(clean_row[col_qty]) if col_qty != -1 and col_qty < len(clean_row) else None
                    price = _to_number(clean_row[col_price]) if col_price != -1 and col_price < len(clean_row) else None
                    cost = _to_number(clean_row[col_cost]) if col_cost != -1 and col_cost < len(clean_row) else None
                    
                    if qty is None and len(clean_row) > 7:
                        qty = _to_number(clean_row[5])
                    if price is None and len(clean_row) > 7:
                        price = _to_number(clean_row[6])
                    if cost is None and len(clean_row) > 7:
                        cost = _to_number(clean_row[7])
                    
                    # --- ИТОГИ В ТАБЛИЦЕ ---
                    if any(word in quote.lower() for word in ["итого", "всего", "total"]):
                        final_cost = cost 
                        if final_cost is None:
                            nums = [_to_number(c) for c in clean_row if _to_number(c) is not None]
                            if nums:
                                final_cost = max(nums)
                                
                        if final_cost is not None:
                            items.append(_make_item(
                                item_id=f"{doc_id}-p{page_idx}-total-{len(items)}",
                                document_id=doc_id, page=page_idx, quote=quote,
                                cost=final_cost, is_total=True
                            ))
                            found_total_in_tables = True
                        continue
                    
                    # Обычные строки
                    title = clean_row[col_title] if col_title != -1 and col_title < len(clean_row) and clean_row[col_title] else None
                    task_num = clean_row[0] if clean_row[0] else None

                    if qty is not None or price is not None or cost is not None:
                        real_quote = quote
                        if page_text:
                            for line_text in page_text.splitlines():
                                if task_num and task_num in line_text and len(line_text) > len(quote):
                                    real_quote = line_text.strip()
                                    break

                        items.append(_make_item(
                            item_id=f"{doc_id}-p{page_idx}-row-{len(items)}",
                            document_id=doc_id, page=page_idx, quote=real_quote,
                            task_number=task_num, title=title,
                            labor_hours=qty, hourly_rate=price, cost=cost
                        ))

            # Итоги в тексте
            if not found_total_in_tables and page_text:
                for line_text in page_text.splitlines():
                    if any(word in line_text.lower() for word in ["итого", "всего"]):
                        nums = re.findall(r"\d+(?:\s\d+)*(?:[.,]\d+)?", line_text)
                        if nums:
                            num_vals = [_to_number(n) for n in nums if _to_number(n) is not None]
                            if num_vals:
                                final_cost = max(num_vals)
                                items.append(_make_item(
                                    item_id=f"{doc_id}-p{page_idx}-total-{len(items)}",
                                    document_id=doc_id, page=page_idx, quote=line_text.strip(),
                                    cost=final_cost, is_total=True
                                ))
                                break 
                        
    return items


#3. Основная функция
def extract(package: Package) -> list[WorkItem]:
    items: list[WorkItem] = []
    
    for doc in package["documents"]:
        role = doc["role"]
        doc_id = doc["document_id"]
        
        if role == DocumentRole.OTHER:
            continue

        # Парсим текст, если он есть
        for page in doc["pages"]:
            text = page.get("text") or ""
            if text.strip():
                page_items = _extract_from_text(text, doc_id, role, page["page"])
                
                # Если правила ничего не нашли пробуем модель
                if not page_items and role in (DocumentRole.CALCULATION, DocumentRole.REPORT):
                    page_items = _extract_with_model(text, doc_id, page["page"])
                
                items.extend(page_items)
                
        # Парсим PDF, если это PDF (независимо от того, был ли текст)
        path = Path(doc["path"])
        if path.suffix.lower() == ".pdf":
            items.extend(_extract_from_pdf(path, doc_id, role))
                
    return items