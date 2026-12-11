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
from pathlib import Path
from contracts import DocumentRole, Package, WorkItem

try:
    import pdfplumber
except ImportError:
    pdfplumber = None


# Нормализация чисел
def _to_number(raw: str | None) -> int | float | None:
    """'24 000' -> 24000 ; '12' -> 12."""
    if raw is None:
        return None
    s = str(raw).strip().replace("\xa0", " ").replace(" ", "").replace(",", ".")
    try:
        val = float(s)
        return int(val) if val.is_integer() else val
    except ValueError:
        return None


def _make_item(**kwargs) -> WorkItem:
    """Собирает WorkItem со всеми обязательными ключами (None для неизвестных)."""
    defaults = {
        "task_number": None, "title": None, "category": None, "deadline": None,
        "labor_hours": None, "hourly_rate": None, "cost": None,
        "result_requirements": None, "completed_work": None,
        "is_total": False, "confidence": 0.95
    }
    defaults.update(kwargs)
    return WorkItem(
        item_id=defaults["item_id"],
        document_id=defaults["document_id"],
        page=defaults["page"],
        quote=defaults["quote"],
        task_number=defaults["task_number"],
        title=defaults["title"],
        category=defaults["category"],
        deadline=defaults["deadline"],
        labor_hours=defaults["labor_hours"],
        hourly_rate=defaults["hourly_rate"],
        cost=defaults["cost"],
        result_requirements=defaults["result_requirements"],
        completed_work=defaults["completed_work"],
        is_total=defaults["is_total"],
        confidence=defaults["confidence"],
    )


#1. Текстовая ветка (для тестов и текстовых файлов)
def _extract_from_text(text: str, doc_id: str, role: str, page_num: int) -> list[WorkItem]:
    items = []
    lines = text.splitlines()
    
    if role == DocumentRole.CALCULATION:
        for line in lines:
            if "итого" in line.lower() or "всего" in line.lower():
                nums = re.findall(r"\d+(?:\s\d+)*(?:[.,]\d+)?", line)
                if nums:
                    items.append(_make_item(
                        item_id=f"{doc_id}-p{page_num}-total-{len(items)}",
                        document_id=doc_id, page=page_num, quote=line.strip(),
                        cost=_to_number(nums[-1]), is_total=True
                    ))
                continue
                
            # Ищем "Задача 1." или "Задача 1:"
            match = re.match(r"^\s*Задача\s+(\d+(?:\.\d+)?)\.?\s*(.*)", line, re.IGNORECASE)
            if match:
                task_num = match.group(1)
                rest = match.group(2)
                
                # Вытаскиваем числа по ключевым словам
                hours_match = re.search(r"(?:Трудоемкость|Часы)[:\s]*(\d+(?:[.,]\d+)?)", rest, re.IGNORECASE)
                rate_match = re.search(r"Ставка[:\s]*(\d+(?:[.,]\d+)?)", rest, re.IGNORECASE)
                cost_match = re.search(r"Стоимость[:\s]*(\d+(?:[.,]\d+)?)", rest, re.IGNORECASE)
                
                # Название — это часть до слова "Трудоемкость"
                title_match = re.match(r"([^\.]+)\.", rest)
                title = title_match.group(1).strip() if title_match else None
                
                items.append(_make_item(
                    item_id=f"{doc_id}-p{page_num}-row-{len(items)}",
                    document_id=doc_id, page=page_num, quote=line.strip(),
                    task_number=task_num, title=title,
                    labor_hours=_to_number(hours_match.group(1)) if hours_match else None,
                    hourly_rate=_to_number(rate_match.group(1)) if rate_match else None,
                    cost=_to_number(cost_match.group(1)) if cost_match else None
                ))
                
    elif role == DocumentRole.SPECIFICATION:
        for line in lines:
            # Ищем "Задача 3.2." или "Задача 5.4."
            match = re.match(r"^\s*Задача\s+(\d+(?:\.\d+)*)\.?\s*(.*)", line, re.IGNORECASE)
            if match:
                items.append(_make_item(
                    item_id=f"{doc_id}-p{page_num}-row-{len(items)}",
                    document_id=doc_id, page=page_num, quote=line.strip(),
                    task_number=match.group(1), title=match.group(2).strip()
                ))
    return items


#2. Табличная ветка (для PDF)
def _extract_from_pdf(pdf_path: Path, doc_id: str, role: str) -> list[WorkItem]:
    items = []
    if not pdfplumber or not pdf_path.exists():
        return items
        
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page_idx, page in enumerate(pdf.pages, start=1):
            tables = page.extract_tables() or []
            
            for table in tables:
                if not table or len(table) < 2:
                    continue                
         
                # Ищем в таблице строку, где есть слова, похожие на названия колонок
                header_idx = -1
                col_qty = col_price = col_cost = col_title = -1
                
                for i, row in enumerate(table):
                    row_str = " ".join(str(c).lower() for c in row if c)
                    # Если в строке есть хотя бы 2 ключевых слова — это шапка
                    keywords = ["кол-во", "количество", "цена", "стоимость", "тариф", "сумма", "наименование", "объем"]
                    if sum(1 for kw in keywords if kw in row_str) >= 2:
                        header_idx = i
                        for j, cell in enumerate(row):
                            if not cell: continue
                            c = str(cell).lower().replace("\n", " ")
                            # Ищем колонку с количеством (часами)
                            if "кол-во" in c or "количество" in c or "объем" in c: col_qty = j
                            # Ищем колонку с ценой (ставкой)
                            elif "цена" in c or "тариф" in c or "ставка" in c: col_price = j
                            # Ищем колонку со стоимостью (суммой)
                            elif "стоимость" in c or "сумма" in c: col_cost = j
                            # Ищем колонку с названием
                            elif "наименование" in c or "услуг" in c or "работ" in c: col_title = j
                        break
                
                if header_idx == -1:
                    continue
                
                # Парсинг строк
                for row in table[header_idx + 1:]:
                    if not row or all(not c for c in row): continue
                    
                    clean_row = [str(c).replace("\n", " ").strip() if c else "" for c in row]
                    quote = " | ".join(clean_row)
                    
                    # Пропускаем подзаголовки (типа "1а", "1б" или пустые строки)
                    if "1а" in quote or "1б" in quote: continue
                    
                    # Итог
                    if any("итого" in c.lower() for c in clean_row):
                        # Ищем самую большую цифру в строке - это итоговая сумма
                        nums = [_to_number(c) for c in clean_row if _to_number(c) is not None]
                        if nums:
                            items.append(_make_item(
                                item_id=f"{doc_id}-p{page_idx}-total-{len(items)}",
                                document_id=doc_id, page=page_idx, quote=quote,
                                cost=max(nums), is_total=True
                            ))
                        continue
                    
                    # Берем данные только из тех колонок, которые мы нашли в шапке
                    qty = _to_number(clean_row[col_qty]) if col_qty != -1 and col_qty < len(clean_row) else None
                    price = _to_number(clean_row[col_price]) if col_price != -1 and col_price < len(clean_row) else None
                    cost = _to_number(clean_row[col_cost]) if col_cost != -1 and col_cost < len(clean_row) else None
                    title = clean_row[col_title] if col_title != -1 and col_title < len(clean_row) and clean_row[col_title] else None
                    
                    # Номер задачи - это первая колонка (обычно она всегда первая)
                    task_num = clean_row[0] if clean_row[0] else None
                    
                    # Если нашли хоть какие-то числа - добавляем
                    if qty is not None or price is not None or cost is not None:
                        items.append(_make_item(
                            item_id=f"{doc_id}-p{page_idx}-row-{len(items)}",
                            document_id=doc_id, page=page_idx, quote=quote,
                            task_number=task_num, title=title,
                            labor_hours=qty, hourly_rate=price, cost=cost
                        ))
                        
    return items


# Основная функция
def extract(package: Package) -> list[WorkItem]:
    items: list[WorkItem] = []
    
    for doc in package["documents"]:
        role = doc["role"]
        doc_id = doc["document_id"]
        
        text_processed = False
        for page in doc["pages"]:
            page_num = page["page"]
            text = page.get("text") or ""
            if text.strip():
                text_processed = True
                items.extend(_extract_from_text(text, doc_id, role, page_num))
                
        if not text_processed:
            path = Path(doc["path"])
            if path.suffix.lower() == ".pdf":
                pdf_items = _extract_from_pdf(path, doc_id, role)
                items.extend(pdf_items)
                
    return items