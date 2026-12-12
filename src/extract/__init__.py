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
def _extract_from_text(text: str, doc_id: str, role: str, page_num: int) -> list[WorkItem]:
    items = []
    lines = text.splitlines()
    
    for line in lines:
        clean_line = line.strip()
        if not clean_line:
            continue
            
        # Итоги (Калькуляция, Расходы)
        if role in (DocumentRole.CALCULATION, DocumentRole.EXPENSE) and ("итого" in clean_line.lower() or "всего" in clean_line.lower()):
            nums = re.findall(r"\d+(?:\s\d+)*(?:[.,]\d+)?", clean_line)
            if nums:
                items.append(_make_item(
                    item_id=f"{doc_id}-p{page_num}-total-{len(items)}",
                    document_id=doc_id, page=page_num, quote=clean_line,
                    cost=_to_number(nums[-1]), is_total=True
                ))
            continue

        # Работы (Калькуляция, Расходы)
        if role in (DocumentRole.CALCULATION, DocumentRole.EXPENSE):
            match = re.match(r"^(?:Задача\s+)?(\d+(?:\.\d+)?)\.?\s*(.*)", clean_line, re.IGNORECASE)
            if match:
                task_num, rest = match.group(1), match.group(2)
                nums = re.findall(r"\d+(?:\s\d+)*(?:[.,]\d+)?", rest)
                if len(nums) >= 3:
                    # Название - всё, что стоит до первого числа
                    title_match = re.match(r"([^\d]+)", rest)
                    items.append(_make_item(
                        item_id=f"{doc_id}-p{page_num}-row-{len(items)}",
                        document_id=doc_id, page=page_num, quote=clean_line,
                        task_number=task_num, 
                        title=title_match.group(1).strip() if title_match else None,
                        labor_hours=_to_number(nums[0]), 
                        hourly_rate=_to_number(nums[1]), 
                        cost=_to_number(nums[2])
                    ))
                continue

        # Работы (Постановка, Отчет)
        if role in (DocumentRole.SPECIFICATION, DocumentRole.REPORT):
            match = re.match(r"^\s*Задача\s+(\d+(?:\.\d+)*)\.?\s*(.*)", clean_line, re.IGNORECASE)
            if match:
                task_num = match.group(1)
                rest = match.group(2)
                
                category = None
                if "категория:" in rest.lower():
                    cat_match = re.search(r"категория:\s*([^.;]+)", rest, re.IGNORECASE)
                    if cat_match: category = cat_match.group(1).strip()
                deadline = None
                if "срок:" in rest.lower():
                    dl_match = re.search(r"срок:\s*([^.;]+)", rest, re.IGNORECASE)
                    if dl_match: deadline = dl_match.group(1).strip()
                req = None
                if "требование:" in rest.lower():
                    req_match = re.search(r"требование:\s*([^.;]+)", rest, re.IGNORECASE)
                    if req_match: req = req_match.group(1).strip()

                title = rest.strip()
                completed = rest.strip() if role == DocumentRole.REPORT else None

                items.append(_make_item(
                    item_id=f"{doc_id}-p{page_num}-row-{len(items)}",
                    document_id=doc_id, page=page_num, quote=clean_line,
                    task_number=task_num, title=title, completed_work=completed,
                    category=category, deadline=deadline, result_requirements=req
                ))
    return items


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
                items.extend(_extract_from_text(text, doc_id, role, page["page"]))
                
        # Парсим PDF, если это PDF (независимо от того, был ли текст)
        path = Path(doc["path"])
        if path.suffix.lower() == ".pdf":
            items.extend(_extract_from_pdf(path, doc_id, role))
                
    return items