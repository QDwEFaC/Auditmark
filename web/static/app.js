const ROLES = [
  ["application", "Заявка"],
  ["calculation", "Калькуляция"],
  ["specification", "Постановка"],
  ["report", "Отчет"],
  ["expense", "Расходы"],
  ["evidence", "Подтверждение"],
  ["other", "Прочий файл"],
];

const SEVERITY = { high: 0, medium: 1, low: 2 };
const LABELS = {
  high: "высокая",
  medium: "средняя",
  low: "низкая",
  recommendation: "Рекомендация",
  expected: "Ожидалось",
  actual: "В документе",
};

const filesInput = document.querySelector("#files");
const upload = document.querySelector("#upload");
const picker = document.querySelector(".picker");
const fileList = document.querySelector("#file-list");
const startButton = document.querySelector("#start");
const statusLine = document.querySelector("#status");
const resultPanel = document.querySelector("#result");
const summary = document.querySelector("#summary");
const cards = document.querySelector("#cards");
const filterAll = document.querySelector("#filter-all");
const filterReview = document.querySelector("#filter-review");
const jsonLink = document.querySelector("#json-link");
const csvLink = document.querySelector("#csv-link");

const ROLE_HINTS = [
  ["expense", ["финансов", "расход"]],
  ["report", ["содержательн", "отчет"]],
  ["calculation", ["калькуляц", "расчет"]],
  ["specification", ["постановк", "техническ"]],
  ["application", ["заявк"]],
  ["evidence", ["акт", "подтверж", "скрин"]],
];

let chosen = [];
let current = null;
let reviewOnly = false;
let running = false;

filesInput.addEventListener("change", () => takeFiles(filesInput.files));
["dragenter", "dragover"].forEach((type) => {
  upload.addEventListener(type, (event) => {
    event.preventDefault();
    picker.classList.add("drag");
  });
});
upload.addEventListener("dragleave", (event) => {
  if (!upload.contains(event.relatedTarget)) picker.classList.remove("drag");
});
upload.addEventListener("drop", (event) => {
  event.preventDefault();
  picker.classList.remove("drag");
  takeFiles(event.dataTransfer.files);
});
window.addEventListener("dragover", (event) => event.preventDefault());
window.addEventListener("drop", (event) => event.preventDefault());
startButton.addEventListener("click", startRun);
filterAll.addEventListener("click", () => setFilter(false));
filterReview.addEventListener("click", () => setFilter(true));

function guessRole(name) {
  const text = name.toLowerCase().replaceAll("ё", "е");
  for (const [role, keys] of ROLE_HINTS) {
    if (keys.some((key) => text.includes(key))) return role;
  }
  if (text.includes("счет") && !text.includes("расчет")) return "evidence";
  return "other";
}

function takeFiles(list) {
  [...list].forEach((file) => {
    const known = chosen.some(
      (item) => item.file.name === file.name && item.file.size === file.size && item.file.lastModified === file.lastModified,
    );
    if (!known) chosen.push({ file, role: guessRole(file.name) });
  });
  filesInput.value = "";
  renderFiles();
}

function renderFiles() {
  fileList.replaceChildren();
  startButton.disabled = running || chosen.length === 0;
  if (chosen.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "Файлы еще не добавлены.";
    fileList.append(empty);
    return;
  }
  chosen.forEach((item, index) => {
    const row = document.createElement("div");
    row.className = "file-row";
    const name = document.createElement("span");
    name.textContent = item.file.name;
    const select = document.createElement("select");
    select.ariaLabel = `Роль файла ${item.file.name}`;
    ROLES.forEach(([value, label]) => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = label;
      option.selected = value === item.role;
      select.append(option);
    });
    select.addEventListener("change", () => {
      chosen[index].role = select.value;
    });
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "ghost";
    remove.textContent = "Убрать";
    remove.addEventListener("click", () => {
      chosen.splice(index, 1);
      renderFiles();
    });
    row.append(name, select, remove);
    fileList.append(row);
  });
}

async function startRun() {
  if (running) return;
  if (chosen.length === 0) return;
  const roles = chosen.map((item) => item.role);
  const body = new FormData();
  chosen.forEach((item) => body.append("files", item.file));
  body.append("roles", JSON.stringify(roles));
  running = true;
  startButton.disabled = true;
  statusLine.textContent = "Проверка идет.";
  try {
    const response = await fetch("/api/runs", { method: "POST", body });
    const payload = await response.json();
    if (!response.ok) {
      statusLine.textContent = payload.detail || "Проверка не выполнена.";
      return;
    }
    statusLine.textContent = "";
    current = payload;
    resultPanel.classList.remove("hidden");
    setDownloads(payload);
    draw();
  } catch (error) {
    statusLine.textContent = "Нет ответа от сервера.";
  } finally {
    running = false;
    startButton.disabled = chosen.length === 0;
  }
}

function setDownloads(payload) {
  jsonLink.href = `/api/runs/${payload.run_id}/findings.json`;
  csvLink.href = `/api/runs/${payload.run_id}/findings.csv`;
  const ready = payload.downloads_ready;
  jsonLink.toggleAttribute("hidden", !ready);
  csvLink.toggleAttribute("hidden", !ready);
  let note = document.querySelector("#download-note");
  if (!ready) {
    if (!note) {
      note = document.createElement("span");
      note.id = "download-note";
      note.textContent = "Запись файла еще не готова.";
      jsonLink.parentElement.append(note);
    }
  } else if (note) {
    note.remove();
  }
}

function setFilter(review) {
  reviewOnly = review;
  filterAll.classList.toggle("on", !review);
  filterReview.classList.toggle("on", review);
  draw();
}

function draw() {
  const findings = [...(current.result.findings || [])].sort(
    (left, right) => (SEVERITY[left.severity] ?? 9) - (SEVERITY[right.severity] ?? 9),
  );
  const counts = { high: 0, medium: 0, low: 0, review: 0 };
  findings.forEach((finding) => {
    counts[finding.severity] = (counts[finding.severity] || 0) + 1;
    if (finding.manual_review) counts.review += 1;
  });
  summary.replaceChildren();
  [
    ["high", "Высокая", counts.high],
    ["medium", "Средняя", counts.medium],
    ["low", "Низкая", counts.low],
    ["review", "На проверке", counts.review],
  ].forEach(([kind, label, count]) => {
    const item = document.createElement("p");
    item.className = `stat ${kind}`;
    const value = document.createElement("strong");
    value.textContent = String(count);
    const name = document.createElement("span");
    name.textContent = label;
    item.append(value, name);
    summary.append(item);
  });
  cards.replaceChildren();
  findings
    .filter((finding) => !reviewOnly || finding.manual_review)
    .forEach((finding) => cards.append(card(finding)));
}

function card(finding) {
  const article = document.createElement("article");
  article.className = "card";
  const title = document.createElement("h3");
  title.textContent = finding.summary || finding.type;
  const meta = document.createElement("p");
  meta.className = "meta";
  meta.append(tag(LABELS[finding.severity] || finding.severity, finding.severity));
  meta.append(tag(finding.type, ""));
  meta.append(document.createTextNode(` Уверенность ${finding.confidence}`));
  if (finding.manual_review) meta.append(tag("ждет подтверждения", "review"));
  article.append(title, meta);
  const fields = document.createElement("div");
  fields.className = "fields";
  ["recommendation", "expected", "actual"].forEach((key) => {
    if (finding[key] == null || finding[key] === "") return;
    const row = document.createElement("div");
    row.textContent = `${LABELS[key]}: ${finding[key]}`;
    fields.append(row);
  });
  article.append(fields);
  (finding.evidence || []).forEach((piece) => article.append(evidence(piece)));
  return article;
}

function evidence(piece) {
  const block = document.createElement("div");
  const where = document.createElement("p");
  where.className = "meta";
  if (piece.image_index != null) {
    where.textContent = `${piece.document_id}, страница ${piece.page}, изображение ${piece.image_index}`;
    const image = document.createElement("img");
    image.alt = "";
    image.src = `/api/runs/${current.run_id}/documents/${encodeURIComponent(piece.document_id)}/images/${piece.page}/${piece.image_index}`;
    block.append(where, image);
    return block;
  }
  where.textContent = `${piece.document_id}, страница ${piece.page}`;
  const quote = document.createElement("blockquote");
  quote.className = "quote";
  quote.textContent = piece.quote || "";
  block.append(where, quote);
  return block;
}

renderFiles();

function tag(text, kind) {
  const span = document.createElement("span");
  span.className = `tag ${kind}`.trim();
  span.textContent = text;
  return span;
}
