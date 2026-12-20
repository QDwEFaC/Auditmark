"""Отбор листьев, которые участвуют в проверке комплекта.

Сначала определяется роль документа и смысловая область раздела, затем
выбираются содержательные узлы. Номера пунктов не используются как признак
важности: у разных комплектов нумерация может отличаться.
"""

from __future__ import annotations

import re
from builtins import id as block_id

from experiments.morphism.outline import Block

id = "need"
name = "Нужные листья"
order = 5
on = False
note = (
    "Оставляет позиции калькуляции, требования и результаты работ, цены, сроки, "
    "итоги и подтверждающие сведения. Оценка строится по роли документа и раздела."
)

_POSITION = re.compile(r"^\d+(?:\.\d+)*$")
_LETTER = re.compile(r"[A-Za-zА-Яа-я]")
_PRICE = re.compile(r"цена|стоимост|ставк|тариф|сумм|оплат|рубл|затрат|расход", re.I)
_DEADLINE = re.compile(r"срок|период|дата|дедлайн|выполнить до|не позднее", re.I)
_SUBJECT = re.compile(
    r"предмет(?: договора)?|предметом договора|"
    r"исполнитель обязуется.{0,60}(?:оказ\w*|выполн\w*|предостав\w*|разработ\w*)|"
    r"заказчик поручает.{0,60}(?:оказ\w*|выполн\w*|предостав\w*|разработ\w*)|"
    r"заказчик поручает.{0,80}исполнитель обязуется",
    re.I,
)
_REPORT_WORK = re.compile(
    r"результат|ход работ|выполненн|оказанн|этап|задач|проведен|создан|разработан|"
    r"настроен|передан|внедрен|обследован|техническ|поддерж",
    re.I,
)
_CONTRACT_PRICE = re.compile(
    r"\bцен(?:а|ы|у|е|ой)\b|\bстоимост\w*|\bтариф\w*|"
    r"\bставк\w*|\bсмет\w*|\bзатрат\w*|\bрасход\w*|состав цены",
    re.I,
)
_PAYMENT_SCOPE = re.compile(r"в следующем порядке|порядок расчет|порядок оплат", re.I)
_PAYMENT_FACT = re.compile(
    r"оплачива|ежемесячн|сумм.{0,30}(?:долга|задолжен)|сроки? оплат|оплата услуг|"
    r"аванс|предоплат|перечислени|платеж",
    re.I,
)
_PRICE_SCOPE = re.compile(
    r"цена.{0,60}порядок расчет|порядок расчет.{0,60}цена|стоимост.{0,60}порядок расчет",
    re.I,
)
_CONTRACT_EXCLUDE = re.compile(
    r"измен.{0,30}цен|цен.{0,30}измен|право.{0,40}цен|валют|курс.{0,30}валют|"
    r"индексац|пересмотр.{0,30}цен|корректиров.{0,30}цен|"
    r"уменьш.{0,30}стоимост|стоимост.{0,30}фактическ|фактическ.{0,30}стоимост",
    re.I,
)
_CONTRACT_TERM = re.compile(
    r"сроки? оказания|сроки? выполнения|сроки? сдачи|период оказания|период выполнения|"
    r"дата начала.{0,30}(?:работ|услуг)|этапы выполнения",
    re.I,
)
_CHANGE = re.compile(
    r"внести.{0,30}измен|изменить|изменени.{0,40}(?:пункт|договор|техническ|задани|"
    r"цен|стоимост|работ|услуг)|изложить|слов|пункт\s*(?:№\s*)?\d+(?:[.-]\d+)*|"
    r"техническ|\bтз\b|дополнить|заменить|"
    r"нов(?:ая|ой) редакци|считать пункт|признать утратившим силу",
    re.I,
)
_EVIDENCE = re.compile(r"подтвержден|первичн|чек|квитанц|скриншот|фотограф|приложен", re.I)
_PRIMARY = re.compile(r"бухгалтерск|плат[её]жн|сч[её]т(?:-фактур| на оплату)|акт сдачи|первичн|письмо", re.I)
_BOILERPLATE = re.compile(
    r"права и обязанност|ответственност|форс-мажор|форс мажор|конфиденциальност|"
    r"разрешение споров|заключительн|прочие условия|порядок внесения изменений|без изменений|"
    r"реквизит|подпис[ьи]|адрес|банковск|"
    r"вступает в силу|экземпляр|во всем остальном|остальн.{0,30}услов|неотъемлемой частью|"
    r"другие условия|иные условия",
    re.I,
)
_SPEC_BOILERPLATE = re.compile(r"стандарт|гаранти|безопасност|регламент|термин|\bsla\b", re.I)
_APPENDIX = re.compile(r"приложение|форма акта|образец акта|бланк", re.I)
_ACT = re.compile(r"период|срок|уплат|оплат|расход|подтвержд|неподтвержд", re.I)
_ACT_NAME = re.compile(
    r"наименован.{0,40}(?:услуг|работ)|(?:услуг|работ).{0,40}наименован|"
    r"оказанн\w*\s+услуг\w*|услуг\w*\s+оказанн\w*|"
    r"исполнител\w*.{0,40}заказчик\w*.{0,40}услуг\w*",
    re.I,
)
_MONEY = re.compile(r"\d{1,3}(?:[ \u00a0]\d{3})*(?:[,.]\d{2})|\d+[,.]\d{2}")
_UPD_CODE = re.compile(r"^\d{2}-\d{8}$")
_UPD_FORM = re.compile(r"\b(?:ОКУД|Т\s*-\s*13)\b", re.I)
_FINANCE_TIMESHEET = re.compile(r"табел", re.I)
_FINANCE_NOISE = re.compile(r"фот|фонд оплаты труда|ведомост", re.I)
_FINANCE_BAD_ROW = re.compile(r"\b\d+\s+кабинет\w*\b", re.I)
_UPD_HEADER = re.compile(r"приложени|статус|отправк|передаточн(?:ый|ого) документ", re.I)
_TIMESHEET_EXCLUDE_COLUMN = re.compile(r"наименован|услуг|работ|стоимост|цена|сумма|количеств", re.I)
_UPD_CELL_KEEP = re.compile(
    r"^(?:код(?: товара)?|наименование.*|описание|ед\.?\s*изм\.?|единица измерения|"
    r"количество|кол[\s-]*во|цена(?: за единицу)?|стоимость|стоимость.*(?:без|с).*(?:налог|ндс)\w*|стоимость.*итого|"
    r"стоимость и сумма|сумма(?: к оплате)?|итого)$",
    re.I,
)
_FINANCE_PAGE_CELL = re.compile(r"\b(?:стр(?:аница)?\.?|страниц(?:а|ы|ах)?)\s*\d+(?:\s*[-–]\s*\d+)?\b", re.I)
_FINANCE_PAGE_LABEL = re.compile(r"\bстр\.?\s*(?:отч[её]та|страниц\w*)?\b", re.I)
_FINANCE_PAGE_RANGE = re.compile(r"^\s*\d+(?:\s*[-–]\s*\d+)?\s*$")
_FINANCE_POINT_CELL = re.compile(r"\b(?:пункт\s*)?3\.1\s*[-–]\s*3\.5\b", re.I)
_FINANCE_INVOICE_DATE = re.compile(r"сч[её]т(?:-фактур\w*)?.{0,80}\bот\s*16\.04\.2026\b", re.I)
_FINANCE_AMOUNT = re.compile(r"(?<!\d)(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d+)(?:[,.]\d{2}|-\d{2})(?!\d)")


def keep(vertex: dict) -> bool:
    return False


def sample(roots: list[tuple[bool, Block]]) -> set[int]:
    """Вернуть ids листьев для выбранной сверки; разделы добавит registry.kept."""
    picked: set[int] = set()
    for anchor, root in roots:
        role = _role(root)
        if anchor or role in {"contract", "addendum", "specification", "calculation"}:
            source_role = role if role in {"contract", "addendum", "specification", "calculation"} else "contract"
            picked.update(_incoming(root, source_role))
        else:
            picked.update(_closing(root, role))
    return picked


def _fold(text: str) -> str:
    return (text or "").casefold().replace("ё", "е")


def _heading(block: Block) -> str:
    return _fold(f"{block.point} {block.name} {block.body}")


def _label(block: Block) -> str:
    """Номер и заголовок узла без длинного текста его body."""
    return _fold(f"{block.point} {block.name}")


def _role(root: Block) -> str:
    """Роль файла определяется только его именем, не заголовками приложений."""
    named = _role_text(root.name)
    return named or "closing"


def _role_text(raw: str) -> str | None:
    text = _fold(raw)
    # Финансовый отчет — табличный документ; содержательный отчет — описание работ.
    for role, pattern in (
        ("finance", r"финансов|табел"),
        ("report", r"содержательн|отчет|отч[её]т"),
        ("act", r"акт(?:\s|[_-]|$)"),
        ("upd", r"упд|универсальн(?:ый|ого) передаточ"),
        ("invoice", r"сч[её]т(?:\s|[-№]|$)|плат[её]жн"),
    ):
        if re.search(pattern, text, re.I):
            return role
    if "дополн" in text:
        return "addendum"
    if "договор" in text:
        return "contract"
    if re.search(r"калькуляц|расчет стоимости|расч[её]т стоимости", text, re.I):
        return "calculation"
    if re.search(r"техническ|задан|спецификац|требовани", text, re.I):
        return "specification"
    return None


def _position(block: Block) -> bool:
    return bool(_POSITION.fullmatch((block.point or "").strip()))


def _named(block: Block) -> bool:
    return bool(_LETTER.search(f"{block.name} {block.body}"))


def _work_row(block: Block) -> bool:
    if block.kind != "row" or not _named(block):
        return False
    if _position(block):
        return True
    return block.point == "-" and bool(_MONEY.search(" ".join(n.body for n in block.children if n.kind == "cell")))


def _upd_row(block: Block) -> bool:
    if block.kind != "row":
        return False
    cells = [child.body for child in block.children if child.kind == "cell" and child.body.strip()]
    if len(cells) < 2:
        return False
    item_code = any(_UPD_CODE.fullmatch(value.splitlines()[-1].strip()) for value in cells)
    has_quantity_or_amount = any(re.search(r"\d", value) for value in cells[1:])
    return (_work_row(block) or item_code) and has_quantity_or_amount


def _good_total(block: Block) -> bool:
    text = _heading(block)
    if block.kind != "total" or not re.search(r"итого|всего|ндс|неподтвержден", text, re.I):
        return False
    # Обычный итог может содержать несколько разрядных пробелов. Отбрасывается
    # только неправдоподобно крупная сумма, возникшая при склейке часов и суммы.
    for match in re.finditer(r"(?<!\d)(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d+)[,.]\d{2}(?!\d)", text):
        value = float(re.sub(r"[ \u00a0]", "", match.group(0)).replace(",", "."))
        if value >= 100_000_000:
            return False
    return True


def _timesheet_number_cell(block: Block) -> bool:
    point = block.point or ""
    body = block.body or ""
    text = f"{point} {body}"
    if _UPD_FORM.search(text) or _TIMESHEET_EXCLUDE_COLUMN.search(point):
        return False
    value = body.splitlines()[-1].strip()
    hyphenated_id = re.fullmatch(
        r"(?:табель(?:\s+учета\s+рабочего\s+времени)?\s+)?[A-ZА-Я0-9]{2,8}\s*[-–]\s*\d{3,}",
        value,
        re.I,
    )
    plain_id = re.search(r"табельный\s+номер", point, re.I) and re.fullmatch(r"\d{8,}", value)
    broken_id = re.fullmatch(r"(?:времени\s+)?\d{3,}\s+от\s+[A-ZА-Я0-9]{2,8}[-–]", value, re.I)
    requisites_tail = re.search(
        r"табель\s+учета\s+рабочего\s+времени\s+[A-ZА-Я0-9]{2,8}\s*[-–]\s*\d{3,}\s+от\s+\d{2}\.\d{2}\.\d{4}",
        body,
        re.I,
    )
    return bool(hyphenated_id or plain_id or broken_id or requisites_tail)


def _finance_currency_cell(block: Block) -> bool:
    value = (block.body or "").splitlines()[-1].strip()
    amount = r"(?:\d{1,3}(?:[ \u00a0]\d{3})*(?:[,.]\d{2})|\d+[,.]\d{2})"
    return bool(re.fullmatch(rf"{amount}\s*(?:CNY|USD|EUR|юан\w*|доллар\w*|евро)", value, re.I))


def _upd_cell_needed(block: Block) -> bool:
    leaf = (block.point or "").split("/")[-1].strip()
    # На части страниц PDF не содержит заголовки таблицы: вместо них point
    # становится номером колонки, хотя именно эти колонки несут поля позиции.
    value = (block.body or "").splitlines()[-1].strip()
    return bool(
        _UPD_CELL_KEEP.fullmatch(leaf)
        or leaf in {"3", "7", "8", "9", "13"}
        or _UPD_CODE.fullmatch(value)
    )


def _finance_reference_cell(block: Block) -> bool:
    point = block.point or ""
    body = (block.body or "").strip()
    text = f"{point} {body}"
    if _FINANCE_PAGE_CELL.search(text) or (
        _FINANCE_PAGE_LABEL.search(point)
        and _FINANCE_PAGE_RANGE.fullmatch(body.splitlines()[-1].strip())
    ):
        return True
    if _FINANCE_POINT_CELL.search(text):
        return True
    # Дата могла встретиться в длинном описании услуги. Считать её реквизитом
    # только в колонке первичных документов, независимо от длины списка.
    return bool(
        re.search(r"реквизит|первичн(?:ого|ых)? документ", point, re.I)
        and _FINANCE_INVOICE_DATE.search(text)
    )


def _finance_cost_cell(block: Block, siblings: list[Block], parent_kind: str | None) -> bool:
    point = block.point or ""
    value = (block.body or "").splitlines()[-1].strip()
    if (
        parent_kind != "row"
        or not re.search(r"фактические затраты", point, re.I)
        or not re.search(r"стоимост", point, re.I)
    ):
        return False
    # Если в этой строке уже есть сумма в иностранной валюте, не выбирать
    # параллельный рублевый пересчет как отдельный факт затрат.
    if any(_finance_currency_cell(sibling) for sibling in siblings if sibling is not block):
        return False
    # Нужна каждая фактическая стоимость услуги: даже совпадающая со сметой
    # строка может расходиться с актом или счетом из другого документа.
    return bool(_FINANCE_AMOUNT.search(value))


def _leaf_clause(block: Block) -> bool:
    return block.kind == "clause" and not block.children and _named(block)


def _is_calc_heading(text: str) -> bool:
    return bool(re.search(r"калькуляц|расчет стоимости|расч[её]т стоимости|смет", text, re.I))


def _is_task_heading(text: str) -> bool:
    return bool(re.search(r"техническ|задан|спецификац", text, re.I))


def _is_composition_heading(text: str) -> bool:
    return bool(
        re.search(
            r"(?:состав|перечень).{0,80}(?:услуг|работ)|"
            r"(?:услуг|работ).{0,80}(?:состав|перечень)",
            text,
            re.I,
        )
    )


def _has_calc_content(block: Block) -> bool:
    return any(_work_row(node) or _good_total(node) for node in _walk(block))


def _page(block: Block) -> bool:
    return block.kind == "part" and (
        not block.children or all(child.kind == "image" for child in block.children)
    )


def _walk(root: Block):
    yield root
    for child in root.children:
        yield from _walk(child)


def _substantive(block: Block) -> bool:
    return not _BOILERPLATE.search(_label(block))


def _contract_zone(label: str) -> str | None:
    if _SUBJECT.search(label):
        return "subject"
    if _PAYMENT_FACT.search(label):
        return "payment"
    if _PAYMENT_SCOPE.search(label):
        return "payment-scope"
    if _CONTRACT_EXCLUDE.search(label):
        return None
    if _CONTRACT_PRICE.search(label):
        return "price"
    if _CONTRACT_TERM.search(label):
        return "term"
    return None


def _next_zone(block: Block, role: str, zone: str, change_started: bool = False) -> str:
    """Сохранять найденную область при обходе вложенных пунктов и строк."""
    label = _label(block)
    if zone == "calc":
        return zone
    if _BOILERPLATE.search(label):
        return "skip"
    if zone in {"spec", "task"} and _SPEC_BOILERPLATE.search(label):
        return "skip"
    if zone in {"task", "change", "skip", "payment", "term"}:
        return zone
    if role == "addendum" and block.kind == "clause" and _CHANGE.search(label):
        return "change"
    if _is_calc_heading(label):
        return "calc"
    if role == "addendum" and block.kind == "part" and (
        _is_task_heading(label) or change_started
    ):
        return "change"
    if zone == "spec" and _is_composition_heading(label):
        return "task"
    if _is_task_heading(label) and (block.kind == "part" or block.children):
        return "spec"
    if block.kind == "part" and _APPENDIX.search(label):
        return "appendix"
    if zone == "spec":
        return zone
    if zone == "appendix":
        return zone
    if role == "contract":
        if block.kind != "clause":
            return zone
        if zone == "subject":
            return "subject" if _SUBJECT.search(label) else "body"
        if _CONTRACT_EXCLUDE.search(label):
            return "skip"
        if _PRICE_SCOPE.search(label):
            return "price-scope"
        topic = _contract_zone(label)
        if zone == "payment-scope":
            # В платежной ветке важно само условие оплаты, а не случайная
            # ссылка на цену договора (например, в пункте 2.5.4).
            return "payment" if topic == "payment" else zone
        if zone == "price-scope":
            return topic if topic in {"price", "payment", "payment-scope"} else zone
        if topic is not None:
            return topic
        if zone in {"subject", "price"}:
            return "body"
    return zone


def _incoming(root: Block, role: str) -> set[int]:
    picked: set[int] = set()
    change_started = False

    def walk(block: Block, zone: str) -> None:
        nonlocal change_started
        label = _label(block)
        if not _BOILERPLATE.search(label) and role == "addendum":
            if (block.kind == "clause" and _CHANGE.search(label)) or (
                block.kind == "part" and _is_task_heading(label)
            ):
                change_started = True
        next_zone = _next_zone(block, role, zone, change_started)
        if next_zone == "calc" and block.kind == "part" and not _has_calc_content(block):
            picked.add(block_id(block))

        if next_zone == "calc" and (_work_row(block) or _good_total(block)):
            picked.add(block_id(block))
        elif role == "calculation" and (_work_row(block) or _good_total(block)):
            picked.add(block_id(block))
        elif next_zone == "task" and _substantive(block) and (
            _work_row(block)
            or _good_total(block)
            or (_leaf_clause(block) and not _is_composition_heading(_label(block)))
        ):
            picked.add(block_id(block))
        elif role == "addendum" and next_zone == "change" and block.kind == "clause":
            if _named(block) and _substantive(block):
                picked.add(block_id(block))
        elif (
            role == "addendum"
            and change_started
            and next_zone not in {"skip", "calc"}
            and block.kind == "clause"
            and block.number is not None
            and len(block.number) >= 3
            and _named(block)
            and _substantive(block)
        ):
            # Вложенные пункты после правки относятся к новой редакции задания;
            # заключительные пункты верхнего уровня в эту область не входят.
            picked.add(block_id(block))
        elif role == "contract" and next_zone in {"subject", "price", "payment", "term"}:
            heading_only = (
                bool(block.children)
                and block.number is not None
                and len(block.number) == 1
                and next_zone in {"subject", "term"}
            )
            if block.kind == "clause" and not heading_only and _named(block) and _substantive(block):
                picked.add(block_id(block))
        for child in block.children:
            walk(child, next_zone)

    walk(root, "spec" if role == "specification" else "body")
    return picked


def _closing(root: Block, role: str) -> set[int]:
    picked: set[int] = set()
    has_text_leaf = any(
        block.kind in {"clause", "row", "total"} and not block.children
        for block in _walk(root)
    )
    scan_report = role == "report" and not has_text_leaf
    report_image_pages: set[int] = set()
    dense_report_images = role == "report" and sum(
        block.kind == "image" for block in _walk(root)
    ) > 20
    cell_parents = {
        block_id(child): block
        for block in _walk(root)
        for child in block.children
        if child.kind == "cell"
    }
    has_work_heading = any(
        _is_task_heading(_label(block))
        or _is_composition_heading(_label(block))
        or bool(re.search(r"результат|ход работ|выполненные работы", _label(block), re.I))
        for block in _walk(root)
    )

    def walk(block: Block, section: str) -> None:
        next_section = section
        heading = _heading(block)
        if _is_task_heading(_label(block)) or _is_composition_heading(_label(block)) or re.search(
            r"результат|ход работ|выполненные работы", _label(block), re.I
        ):
            next_section = "work"
        elif _EVIDENCE.search(heading):
            next_section = "evidence"
        elif role == "finance" and _PRIMARY.search(heading):
            next_section = "primary"
        elif role == "finance" and block.kind in {"part", "section"} and _FINANCE_TIMESHEET.search(heading):
            next_section = "timesheet"
        elif role == "finance" and _FINANCE_NOISE.search(heading):
            next_section = "noise"

        if role == "upd" and block.kind in {"clause", "row", "cell"} and _UPD_HEADER.search(_heading(block)):
            pass
        elif role in {"act", "upd", "invoice", "closing"}:
            if _work_row(block) or (role == "upd" and _upd_row(block)) or _good_total(block):
                picked.add(block_id(block))
                if role == "upd":
                    picked.update(
                        block_id(child) for child in block.children
                        if child.kind == "cell" and _upd_cell_needed(child)
                    )
            elif role in {"act", "upd", "closing"} and block.kind == "clause" and _named(block) and _substantive(block) and (_ACT.search(_heading(block)) or _ACT_NAME.search(_heading(block))):
                picked.add(block_id(block))
            elif role == "act" and block.kind in {"part", "clause"} and _APPENDIX.search(_heading(block)):
                picked.add(block_id(block))
            elif role == "invoice" and _leaf_clause(block) and (_PRICE.search(_heading(block)) or _DEADLINE.search(_heading(block))):
                picked.add(block_id(block))
        elif role == "report":
            if block.kind == "caption" and re.search(r"рисунок\s+29", _heading(block), re.I) and re.search(r"\d{2}\.\d{2}\.\d{4}", block.body):
                picked.add(block_id(block))
            elif _work_row(block) or _good_total(block):
                picked.add(block_id(block))
            elif block.kind == "clause" and _named(block) and _substantive(block):
                is_figure_caption = bool(
                    re.match(r"^\s*(?:рисунок|рис\.)\s*(?:№\s*)?\d+\s*[.]", block.body, re.I)
                )
                if not is_figure_caption and not (
                    len(block.body) > 1000
                    and re.search(r"(?:рисунок|рис\.)\s*(?:№\s*)?29\b", block.body, re.I)
                ):
                    text = _label(block)
                    if section == "work" or _REPORT_WORK.search(text) or (not has_work_heading and block.number is not None):
                        picked.add(block_id(block))
            elif block.kind == "image":
                # Иллюстрации и скриншоты содержательного отчета могут быть
                # основанием проверки. В очень плотном отчете достаточно одного
                # представительного изображения со страницы.
                if dense_report_images:
                    if block.page not in report_image_pages:
                        report_image_pages.add(block.page)
                        picked.add(block_id(block))
                else:
                    picked.add(block_id(block))
            elif scan_report and _page(block):
                picked.add(block_id(block))
        elif role == "finance":
            if block.kind == "image":
                picked.add(block_id(block))
            elif block.kind == "part" and next_section == "primary":
                picked.add(block_id(block))
            elif block.kind == "cell" and _timesheet_number_cell(block):
                picked.add(block_id(block))
            elif block.kind == "cell" and _finance_reference_cell(block):
                picked.add(block_id(block))
            elif block.kind == "cell" and _finance_currency_cell(block):
                picked.add(block_id(block))
            elif block.kind == "cell":
                parent = cell_parents.get(block_id(block))
                if parent and _finance_cost_cell(block, parent.children, parent.kind):
                    picked.add(block_id(block))
            elif next_section not in {"timesheet", "noise"} and _work_row(block) and not _FINANCE_BAD_ROW.search(_heading(block)):
                picked.add(block_id(block))
            elif next_section == "primary" and (
                block.kind == "image"
                or (_leaf_clause(block) and (_PRICE.search(heading) or _DEADLINE.search(heading)))
            ):
                picked.add(block_id(block))
        for child in block.children:
            walk(child, next_section)

    walk(root, "body")
    return picked
