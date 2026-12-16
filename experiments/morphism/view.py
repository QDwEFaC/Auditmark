"""Окно дерева одного PDF.

Пункты - строки, которые в документе начинаются с номера: "1.", "1.1.", "7.1.3".
Приложение начинает свою нумерацию.

Запуск:
    python -m experiments.morphism.view
"""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from experiments.morphism.outline import Block, outline_of
from experiments.morphism.read import INPUT


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Morpheus")
        self.geometry("1100x720")
        self.minsize(800, 480)
        self._details: dict[str, Block] = {}
        self._busy = False
        self._build()

    def _build(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        family = "DejaVu Sans"
        linespace = tkfont.Font(family=family, size=11).metrics("linespace")
        # Межстрочный интервал темы меньше буквы: без запаса верх глифа обрезается.
        rowheight = max(linespace + 16, 36)
        paper = "#f4f7f3"
        panel = "#e8f1e9"
        card = "#f8fbf8"
        ink = "#2c3a32"
        self.configure(background=paper)
        style.configure(".", font=(family, 11), background=paper, foreground=ink)
        style.configure("TFrame", background=paper)
        style.configure("TLabel", background=paper, foreground=ink)
        style.configure("Treeview", font=(family, 11), rowheight=rowheight, background=card, fieldbackground=card, foreground=ink)
        style.configure("Treeview.Heading", font=(family, 11), background=panel, foreground=ink)
        style.map("Treeview", background=[("selected", "#dcecde")], foreground=[("selected", ink)])
        style.configure("TButton", padding=(12, 6))

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        bar = ttk.Frame(self, padding=(12, 10, 12, 0))
        bar.grid(row=0, column=0, sticky="ew")
        style.configure("Brand.TLabel", background=paper, foreground="#5a9470", font=(family, 14, "bold"))
        ttk.Label(bar, text="Morpheus", style="Brand.TLabel").pack(side="left", padx=(0, 16))
        self.open_btn = ttk.Button(bar, text="Открыть PDF", command=self._choose)
        self.open_btn.pack(side="left")
        self.heading = ttk.Label(bar, text="Документ не выбран")
        self.heading.pack(side="left", padx=(16, 0))

        body = ttk.Frame(self, padding=(12, 10))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, minsize=280, weight=0)
        body.rowconfigure(0, weight=1)

        left = ttk.Frame(body)
        right = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        right.grid(row=0, column=1, sticky="nsew")

        self.tree = ttk.Treeview(left, columns=("name", "page"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Пункт")
        self.tree.heading("name", text="Текст")
        self.tree.heading("page", text="Стр.")
        self.tree.column("#0", width=160, minwidth=90, stretch=False)
        self.tree.column("name", width=520, minwidth=160, stretch=True)
        self.tree.column("page", width=48, minwidth=40, stretch=False, anchor="e")
        scroll_y = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(left, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        self.detail = tk.Text(
            right, width=16, height=12, wrap="word", font=(family, 11),
            padx=10, pady=10, relief="flat", background="#f4f7f3", foreground="#2c3a32",
        )
        self.detail.pack(fill="both", expand=True)
        self.detail.configure(state="disabled")

        self.status = tk.StringVar(value="Выберите один PDF")
        ttk.Label(self, textvariable=self.status, padding=(12, 0, 12, 10)).grid(row=2, column=0, sticky="ew")

    def _choose(self) -> None:
        if self._busy:
            return
        initial = str(INPUT if INPUT.exists() else Path.home())
        picked = filedialog.askopenfilename(
            title="Открыть PDF",
            initialdir=initial,
            filetypes=(("PDF", "*.pdf"), ("Все файлы", "*")),
        )
        if not picked:
            return
        self._load(Path(picked))

    def _load(self, path: Path) -> None:
        self._busy = True
        self.open_btn.state(["disabled"])
        self.status.set(f"Читаю {path.name}...")

        def work() -> None:
            try:
                root, pages, clauses = outline_of(path)
                error = ""
            except Exception as exc:
                root, pages, clauses = None, 0, 0
                error = str(exc)
            self.after(0, lambda root=root, pages=pages, clauses=clauses, error=error, path=path: self._loaded(path, root, pages, clauses, error))

        threading.Thread(target=work, daemon=True).start()

    def _loaded(self, path: Path, root: Block | None, pages: int, clauses: int, error: str) -> None:
        self._busy = False
        self.open_btn.state(["!disabled"])
        if root is None:
            self.status.set("Не удалось прочитать PDF")
            messagebox.showerror("Дерево документа", error or "Не удалось прочитать PDF")
            return
        self.show(path, root, pages, clauses)

    def show(self, path: Path, root: Block, pages: int, clauses: int) -> None:
        self._details.clear()
        self.tree.delete(*self.tree.get_children())
        self._insert("", root, depth=0)
        self.heading.configure(text=path.name)
        self.title(f"Дерево документа - {path.name}")
        if clauses == 0 and not root.body:
            self.status.set(f"страниц {pages}, текстовый слой пуст")
            self._set_detail(
                f"{path.name}\n\n"
                f"Страниц в файле: {pages}.\n"
                "Текстовый слой пуст, пунктов нет.\n"
                "Пустой скан не означает, что пункты открыты."
            )
            return
        self.status.set(f"страниц {pages}, пунктов {clauses}")
        self._set_detail(_detail(root))
        first = self.tree.get_children("")
        if first:
            self.tree.focus(first[0])
            self.tree.selection_set(first[0])

    def _insert(self, parent: str, block: Block, depth: int) -> None:
        label, name = _cells(parent, block)
        iid = self.tree.insert(
            parent,
            "end",
            text=label,
            values=(name, "" if block.page is None else block.page),
            open=(
                depth < 2
                or block.kind in {"table", "columns", "column"}
                or (block.kind == "row" and any(child.kind == "row" for child in block.children))
            ),
        )
        self._details[iid] = block
        for child in block.children:
            self._insert(iid, child, depth + 1)

    def _on_select(self, _event: object) -> None:
        selected = self.tree.selection()
        if not selected:
            return
        block = self._details.get(selected[0])
        if block is not None:
            self._set_detail(_detail(block))

    def _set_detail(self, text: str) -> None:
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")


def _cells(parent: str, block: Block) -> tuple[str, str]:
    if parent == "":
        return block.name, ""
    if block.kind == "part":
        return block.point, _short(block.name)
    return block.point or "-", _short(block.name)


def _detail(block: Block) -> str:
    if block.kind == "doc":
        head = block.name
        if block.body:
            return f"{head}\n\n{block.body}"
        return head
    lines = []
    if block.kind == "part":
        lines.append(block.point)
        if block.name:
            lines.append(block.name)
    elif block.kind == "table":
        lines.append("Таблица")
    elif block.kind == "columns":
        lines.append("Колонки")
    elif block.kind == "column":
        lines.append(block.point)
    elif block.kind == "cell":
        lines.append(block.body or block.point)
    elif block.kind == "image":
        lines.append("Рисунок")
    elif block.kind == "section":
        lines.append(block.point)
    elif block.point:
        lines.append(f"Пункт {block.point}")
    if block.page is not None:
        lines.append(f"Страница {block.page}")
    if block.body:
        lines.append("")
        lines.append(block.body)
    return "\n".join(lines) or block.name


def _short(text: str, limit: int = 110) -> str:
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1] + "..."


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
