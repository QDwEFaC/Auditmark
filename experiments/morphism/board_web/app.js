const host = document.querySelector("#stage");
const status = document.querySelector("#status");
const detail = document.querySelector("#detail");
const fileList = document.querySelector("#files");
const addButton = document.querySelector("#add");
const dropButton = document.querySelector("#drop");
const picker = document.querySelector("#picker");
let filtersOn = new Set();
const hoverCard = document.querySelector("#hover");
const project = document.querySelector("#project");
const sash = document.querySelector("#sash");

const app = new PIXI.Application({
  backgroundColor: 0xf4f7f3,
  resizeTo: host,
  antialias: true,
});
host.appendChild(app.view);

const world = new PIXI.Container();
app.stage.addChild(world);
app.stage.eventMode = "dynamic";
app.stage.hitArea = app.screen;
app.renderer.on("resize", () => {
  app.stage.hitArea = app.screen;
});

let edges = null;
let simulation = null;
let nodes = [];
let links = [];
let circles = new Map();
let index = new Map();
let selected = new Set();
let files = [];
let fileId = null;
let pan = null;
let dragMove = null;
let dragUp = null;
let ticket = 0;
let wall = 56;
let zone = 0;
let matchLinks = [];
let threshold = 0.75;
let weights = {};
let catalog = [];
let rank = [];
let blendMode = "descend";
let checksOn = new Set();
let voteTicket = 0;
let voteAbort = null;
let voteRunning = false;
let voteTimer = null;
let hoverLink = null;
let hoverNode = null;

app.stage.on("pointerdown", (event) => {
  if (event.target !== app.stage || event.button !== 0) return;
  pan = { x: event.global.x, y: event.global.y, wx: world.x, wy: world.y };
});
app.stage.on("pointermove", (event) => {
  if (!pan) return;
  world.x = pan.wx + event.global.x - pan.x;
  world.y = pan.wy + event.global.y - pan.y;
});
app.stage.on("pointerup", () => {
  pan = null;
});
app.stage.on("pointerupoutside", () => {
  pan = null;
});

app.view.addEventListener("mousemove", trackHover);
app.view.addEventListener("mouseleave", hideHover);

app.view.addEventListener("wheel", (event) => {
  event.preventDefault();
  const rect = app.view.getBoundingClientRect();
  const x = event.clientX - rect.left;
  const y = event.clientY - rect.top;
  const before = world.scale.x || 1;
  const next = Math.min(8, Math.max(0.05, before * Math.exp(-event.deltaY * 0.0012)));
  const localX = (x - world.x) / before;
  const localY = (y - world.y) / before;
  world.scale.set(next);
  world.x = x - localX * next;
  world.y = y - localY * next;
}, { passive: false });

function radiusOf(depth, span) {
  const t = span > 0 ? Math.min(1, depth / span) : 0;
  return 7.4 - 1.8 * t;
}

function paint(sprite, node, on) {
  const radius = node.radius;
  sprite.clear();
  if (on) sprite.lineStyle(2, 0x1a1a1a, 1);
  sprite.beginFill(Number.parseInt(node.color.slice(1), 16), 1);
  sprite.drawCircle(0, 0, radius);
  sprite.endFill();
  sprite.hitArea = new PIXI.Circle(0, 0, radius + 4);
}

function draw() {
  if (!edges) return;
  edges.clear();
  edges.lineStyle(1, 0x9a9a9a, 1);
  for (const link of links) {
    const source = link.source;
    const target = link.target;
    if (!source || !target || source.x === undefined || target.x === undefined) continue;
    if (selected.has(source.id) && selected.has(target.id)) continue;
    edges.moveTo(source.x, source.y);
    edges.lineTo(target.x, target.y);
  }
  edges.lineStyle(2.5, 0x1a1a1a, 1);
  for (const link of links) {
    const source = link.source;
    const target = link.target;
    if (!source || !target || !source.id || !target.id) continue;
    if (!selected.has(source.id) || !selected.has(target.id)) continue;
    edges.moveTo(source.x, source.y);
    edges.lineTo(target.x, target.y);
  }
  for (const node of nodes) {
    const sprite = circles.get(node.id);
    if (!sprite) continue;
    sprite.position.set(node.x, node.y);
    const on = selected.has(node.id);
    if (sprite.onPath !== on) {
      paint(sprite, node, on);
      sprite.onPath = on;
    }
  }
  if (!zone || !matchLinks.length) return;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const node of nodes) {
    minY = Math.min(minY, node.homeY);
    maxY = Math.max(maxY, node.homeY);
  }
  edges.lineStyle(2, 0x8a8a8a, 1);
  edges.moveTo(-zone, minY - 36);
  edges.lineTo(-zone, maxY + 36);
  edges.moveTo(zone, minY - 36);
  edges.lineTo(zone, maxY + 36);
  for (const link of matchLinks) {
    const source = index.get(link.source);
    const target = index.get(link.target);
    if (!source || !target) continue;
    const hot = link === hoverLink;
    edges.lineStyle(hot ? 4.5 : 2.2, linkColor(link.strength), 1);
    edges.moveTo(source.x, source.y);
    edges.lineTo(target.x, target.y);
  }
}

function segmentDistance(px, py, ax, ay, bx, by) {
  const dx = bx - ax;
  const dy = by - ay;
  const length = dx * dx + dy * dy;
  if (length === 0) return Math.hypot(px - ax, py - ay);
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / length));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

function nearestMatch(x, y) {
  const limit = 12 / (world.scale.x || 1);
  let best = null;
  let bestDistance = limit;
  for (const link of matchLinks) {
    const source = index.get(link.source);
    const target = index.get(link.target);
    if (!source || !target) continue;
    const distance = segmentDistance(x, y, source.x, source.y, target.x, target.y);
    if (distance < bestDistance) {
      best = link;
      bestDistance = distance;
    }
  }
  return best;
}

function nearestNode(x, y) {
  let best = null;
  let bestDistance = Infinity;
  for (const node of nodes) {
    if (node.x === undefined || node.y === undefined) continue;
    const reach = (node.radius || 7) + 4;
    const distance = Math.hypot(x - node.x, y - node.y);
    if (distance > reach || distance >= bestDistance) continue;
    best = node;
    bestDistance = distance;
  }
  return best;
}

function hideHover() {
  const wasLink = hoverLink !== null;
  if (!hoverLink && !hoverNode && hoverCard.hidden) return;
  hoverLink = null;
  hoverNode = null;
  hoverCard.hidden = true;
  hoverCard.replaceChildren();
  if (wasLink) draw();
}

function placeHover(clientX, clientY) {
  hoverCard.hidden = false;
  hoverCard.style.left = "0px";
  hoverCard.style.top = "0px";
  const box = hoverCard.getBoundingClientRect();
  let left = clientX + 16;
  let top = clientY + 16;
  if (left + box.width > window.innerWidth - 8) left = clientX - box.width - 16;
  if (top + box.height > window.innerHeight - 8) top = clientY - box.height - 16;
  hoverCard.style.left = `${Math.max(8, left)}px`;
  hoverCard.style.top = `${Math.max(8, top)}px`;
}

function lineOf(parent, className, text) {
  const row = document.createElement("p");
  row.className = className;
  row.textContent = text;
  parent.appendChild(row);
}

function showNodeHover(node, clientX, clientY) {
  const wasLink = hoverLink !== null;
  const changed = hoverNode !== node || wasLink;
  hoverLink = null;
  hoverNode = node;
  if (changed) {
    hoverCard.replaceChildren();
    lineOf(hoverCard, "point", node.title);
    if (wasLink) draw();
  }
  placeHover(clientX, clientY);
}

function showHover(link, clientX, clientY) {
  const changed = hoverLink !== link || hoverNode !== null;
  hoverNode = null;
  hoverLink = link;
  const source = index.get(link.source);
  const target = index.get(link.target);
  if (!source || !target) {
    hideHover();
    return;
  }
  if (changed) {
    hoverCard.replaceChildren();
    lineOf(hoverCard, "role", "Источник");
    lineOf(hoverCard, "doc", files[source.doc] ? files[source.doc].name : "");
    lineOf(hoverCard, "point", source.title);
    lineOf(hoverCard, "role", "Закрывающий пункт");
    lineOf(hoverCard, "doc", files[target.doc] ? files[target.doc].name : "");
    lineOf(hoverCard, "point", target.title);
    draw();
  }
  placeHover(clientX, clientY);
}

function trackHover(event) {
  if (pan || dragMove) {
    hideHover();
    return;
  }
  const rect = app.view.getBoundingClientRect();
  const local = world.toLocal(new PIXI.Point(event.clientX - rect.left, event.clientY - rect.top));
  const node = nearestNode(local.x, local.y);
  if (node && node.title) {
    showNodeHover(node, event.clientX, event.clientY);
    return;
  }
  if (!zone || !matchLinks.length) {
    hideHover();
    return;
  }
  const link = nearestMatch(local.x, local.y);
  if (!link) {
    hideHover();
    return;
  }
  showHover(link, event.clientX, event.clientY);
}

function linkColor(strength) {
  const span = Math.max(1 - threshold, 0.01);
  const t = Math.max(0, Math.min(1, (strength - threshold) / span));
  const mix = (from, to) => Math.round(from + (to - from) * t);
  return (mix(180, 90) << 16) | (mix(190, 148) << 8) | mix(182, 112);
}

function lineage(id) {
  const chain = [];
  let guard = 0;
  while (id && guard < 10000) {
    chain.push(id);
    const node = index.get(id);
    if (!node) break;
    id = node.parent;
    guard += 1;
  }
  return chain;
}

function releaseDrag() {
  if (dragMove) app.stage.off("pointermove", dragMove);
  if (dragUp) {
    app.stage.off("pointerup", dragUp);
    app.stage.off("pointerupoutside", dragUp);
  }
  dragMove = null;
  dragUp = null;
  pan = null;
}

function startDrag(event, node) {
  event.stopPropagation();
  if (event.button !== 0) return;
  const originX = event.global.x;
  const originY = event.global.y;
  let moved = false;
  const move = (ev) => {
    const dx = ev.global.x - originX;
    const dy = ev.global.y - originY;
    if (dx * dx + dy * dy < 16) return;
    moved = true;
    const local = world.toLocal(ev.global);
    node.fx = local.x;
    node.fy = local.y;
    const limit = zone || wall;
    if (node.side === "left") node.fx = Math.min(node.fx, -limit);
    if (node.side === "right") node.fx = Math.max(node.fx, limit);
    if (simulation) simulation.alpha(0.3).restart();
  };
  const up = () => {
    releaseDrag();
    if (!moved) choose(node);
  };
  releaseDrag();
  dragMove = move;
  dragUp = up;
  app.stage.on("pointermove", move);
  app.stage.on("pointerup", up);
  app.stage.on("pointerupoutside", up);
}

function makeCircle(node) {
  const sprite = new PIXI.Graphics();
  sprite.eventMode = "dynamic";
  sprite.cursor = "pointer";
  paint(sprite, node, false);
  sprite.onPath = false;
  sprite.position.set(node.x, node.y);
  sprite.on("pointerdown", (event) => startDrag(event, node));
  circles.set(node.id, sprite);
  world.addChild(sprite);
}

function keepWall() {
  const limit = zone || wall;
  for (const node of nodes) {
    if (node.fx != null) continue;
    if (node.side === "left" && node.x > -limit) {
      node.x = -limit;
      if (node.vx > 0) node.vx = 0;
    } else if (node.side === "right" && node.x < limit) {
      node.x = limit;
      if (node.vx < 0) node.vx = 0;
    }
  }
}

function shiftHalves(extra) {
  for (const node of nodes) {
    const sign = node.side === "right" ? 1 : node.side === "left" ? -1 : 0;
    if (!sign) continue;
    node.homeX += sign * extra;
    node.x += sign * extra;
    if (node.parent == null) {
      node.fx = node.homeX;
      node.fy = node.homeY;
    }
  }
}

function releaseDock() {
  for (const node of nodes) {
    if (!node.docked) continue;
    node.docked = false;
    if (node.parent == null) {
      node.fx = node.homeX;
      node.fy = node.homeY;
    } else {
      node.fx = null;
      node.fy = null;
    }
  }
  matchLinks = [];
}

function closeZone() {
  hideHover();
  releaseDock();
  if (!zone) return;
  shiftHalves(-(zone - wall));
  zone = 0;
}

function seat(id) {
  const node = index.get(id);
  if (!node || node.docked) return;
  node.docked = true;
  node.fx = node.side === "left" ? -zone : zone;
  node.fy = node.homeY;
  node.x = node.fx;
  node.y = node.fy;
}

function dock(links, nextLane) {
  closeZone();
  if (!links.length || !nextLane) {
    if (simulation) simulation.alpha(0.35).restart();
    frame(nodes, 0);
    draw();
    return;
  }
  shiftHalves(nextLane - wall);
  zone = nextLane;
  matchLinks = links;
  for (const link of links) {
    seat(link.source);
    seat(link.target);
  }
  if (simulation) simulation.alpha(0.55).restart();
  frame(nodes, 0);
  draw();
}

function frame(items, attempt) {
  const width = app.screen.width;
  const height = app.screen.height;
  if ((width < 2 || height < 2) && attempt < 30) {
    requestAnimationFrame(() => frame(items, attempt + 1));
    return;
  }
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const node of items) {
    minX = Math.min(minX, node.homeX);
    minY = Math.min(minY, node.homeY);
    maxX = Math.max(maxX, node.homeX);
    maxY = Math.max(maxY, node.homeY);
  }
  const reach = Math.max(Math.abs(minX), Math.abs(maxX), wall);
  minX = Math.min(minX, -reach);
  maxX = Math.max(maxX, reach);
  const spanX = Math.max(maxX - minX, 1);
  const spanY = Math.max(maxY - minY, 1);
  const pad = 48;
  const scale = Math.max(0.08, Math.min((width - pad * 2) / spanX, (height - pad * 2) / spanY, 1.6));
  world.scale.set(scale);
  world.x = (width - spanX * scale) / 2 - minX * scale;
  world.y = (height - spanY * scale) / 2 - minY * scale;
}

function sideCenter(items, side) {
  let low = Infinity;
  let high = -Infinity;
  let seen = false;
  for (const node of items) {
    if (node.side !== side || node.y === undefined) continue;
    seen = true;
    if (node.y < low) low = node.y;
    if (node.y > high) high = node.y;
  }
  return seen ? (low + high) / 2 : null;
}

function meetSides(items) {
  const left = sideCenter(items, "left");
  const right = sideCenter(items, "right");
  if (left === null || right === null) return;
  const shift = left - right;
  for (const node of items) {
    if (node.side !== "right") continue;
    node.y += shift;
    node.homeY += shift;
    if (typeof node.fy === "number") node.fy = node.y;
  }
}

function mount(graph) {
  releaseDrag();
  if (simulation) {
    simulation.on("tick", null);
    simulation.stop();
    simulation = null;
  }
  edges = null;
  world.removeChildren().forEach((child) => child.destroy());
  circles = new Map();
  wall = Number(graph.wall) || 56;
  zone = 0;
  matchLinks = [];
  nodes = graph.nodes.map((node) => ({ ...node, homeX: node.x, homeY: node.y }));
  meetSides(nodes);
  const span = new Map();
  for (const node of nodes) {
    span.set(node.doc, Math.max(span.get(node.doc) ?? 0, node.depth));
  }
  for (const node of nodes) node.radius = radiusOf(node.depth, span.get(node.doc) ?? 0);
  links = graph.links.map((link) => ({ source: link.source, target: link.target }));
  index = new Map(nodes.map((node) => [node.id, node]));
  edges = new PIXI.Graphics();
  world.addChild(edges);
  if (!nodes.length) return;
  for (const node of nodes) makeCircle(node);
  simulation = d3.forceSimulation(nodes)
    .force("link", d3.forceLink(links).id((item) => item.id).distance(36).strength(0.7))
    .force("charge", d3.forceManyBody().strength(-28).distanceMax(180))
    .force("collide", d3.forceCollide().radius((item) => item.radius + 2))
    .force("x", d3.forceX((item) => item.homeX).strength(0.12))
    .force("y", d3.forceY((item) => item.homeY).strength(0.12))
    .on("tick", () => {
      keepWall();
      draw();
    });
  frame(nodes, 0);
  draw();
}

function paintStatus(nodeCount) {
  if (!files.length) {
    status.textContent = "Добавьте PDF. Связей между документами нет.";
    return;
  }
  const tail = matchLinks.length
    ? `сопоставлений ${matchLinks.length}`
    : "связей между документами нет";
  status.textContent = `документов ${files.length}, узлов ${nodeCount}, ${tail}`;
}

const sideButton = document.querySelector("#change-side");
sideButton.addEventListener("click", async () => {
  const doc = files.find(item => item.id === fileId);
  if (!doc) return;
  sideButton.disabled = true;
  try {
    const response = await fetch("/api/docs/source", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: doc.id, source: !doc.source }),
    });
    if (!response.ok) throw new Error();
    await reload();
  } catch {
    status.textContent = "Не удалось изменить сторону документа.";
  } finally {
    renderFiles();
  }
});

function renderFiles() {
  fileList.replaceChildren();
  for (const doc of files) {
    const item = document.createElement("li");
    item.textContent = (doc.source ? "Слева · " : "Справа · ") + doc.name;
    item.title = doc.name;
    if (doc.id === fileId) item.className = "on";
    item.addEventListener("click", () => {
      fileId = doc.id;
      renderFiles();
    });
    fileList.appendChild(item);
  }
  dropButton.disabled = !fileId;
  const selected = files.find(item => item.id === fileId);
  sideButton.disabled = !selected;
  sideButton.textContent = selected?.source ? "Перенести вправо" : "Сделать исходным (слева)";
}

function showPane(name) {
  for (const button of document.querySelectorAll(".tabs button")) {
    button.classList.toggle("on", button.dataset.pane === name);
  }
  for (const pane of document.querySelectorAll("#project .pane")) {
    pane.hidden = pane.dataset.pane !== name;
  }
}

function clearDetail() {
  detail.classList.remove("report");
  detail.replaceChildren();
  const empty = document.createElement("p");
  empty.className = "empty";
  empty.textContent = "Выберите вершину.";
  detail.append(empty);
}

function clearSelection() {
  ticket += 1;
  selected = new Set();
  clearDetail();
}

function childCount(id) {
  let count = 0;
  for (const node of nodes) {
    if (node.parent === id) count += 1;
  }
  return count;
}

function neighborLabel(count) {
  const mod10 = count % 10;
  const mod100 = count % 100;
  let word = "соседей";
  if (mod10 === 1 && mod100 !== 11) word = "сосед";
  else if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) word = "соседа";
  return `${count} ${word}`;
}

function renderDetail(data) {
  detail.classList.remove("report");
  const ids = lineage(data.id).slice().reverse();
  detail.replaceChildren();
  let parent = detail;
  ids.forEach((id, depth) => {
    const node = index.get(id);
    const branch = document.createElement("div");
    branch.className = depth === ids.length - 1 ? "branch on" : "branch";
    const head = document.createElement("div");
    head.className = "head";
    const title = document.createElement("span");
    title.className = "title";
    title.textContent = node ? node.title : "";
    head.append(title);
    if (depth < ids.length - 1) {
      const count = childCount(id);
      if (count > 0) {
        const note = document.createElement("span");
        note.className = "neighbors";
        note.textContent = neighborLabel(count);
        head.append(note);
      }
    }
    branch.append(head);
    parent.append(branch);
    parent = branch;
  });
  if (data.page !== null && data.page !== undefined) {
    const meta = document.createElement("p");
    meta.className = "meta";
    meta.textContent = `Страница ${data.page}`;
    parent.append(meta);
  }
  if (data.note) {
    const duty = document.createElement("p");
    duty.className = "meta";
    duty.textContent = data.note;
    parent.append(duty);
  }
  if (data.body) {
    const body = document.createElement("p");
    body.className = "body";
    body.textContent = data.body;
    parent.append(body);
  }
}

async function choose(node) {
  const mine = ++ticket;
  showPane("structure");
  selected = new Set(lineage(node.id));
  draw();
  const response = await fetch(`/api/nodes/${encodeURIComponent(node.id)}`);
  if (mine !== ticket) return;
  if (!response.ok) {
    clearDetail();
    return;
  }
  const data = await response.json();
  if (mine !== ticket) return;
  renderDetail(data);
}

async function reload() {
  const response = await fetch(`/api/graph?filters=${encodeURIComponent([...filtersOn].join(","))}`);
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) {
    const message = (data && data.error) || "Не удалось открыть документы";
    status.textContent = message;
    logLine(`${message}.`);
    return;
  }
  files = Array.isArray(data.documents)
    ? data.documents
    : files;
  if (!files.some((doc) => doc.id === fileId)) {
    fileId = files.length ? files[files.length - 1].id : null;
  }
  renderFiles();
  clearSelection();
  mount(data);
  paintStatus(data.nodes.length);
  clearTimeout(voteTimer);
  await refreshAll();
}

for (const button of document.querySelectorAll(".tabs button")) {
  button.addEventListener("click", () => showPane(button.dataset.pane));
}

let resizing = false;
sash.addEventListener("pointerdown", (event) => {
  if (event.button !== 0) return;
  resizing = true;
  try {
    sash.setPointerCapture(event.pointerId);
  } catch (error) {
    resizing = true;
  }
  document.body.classList.add("resizing");
});
sash.addEventListener("pointermove", (event) => {
  if (!resizing) return;
  const edge = project.getBoundingClientRect().left;
  const tools = document.querySelector("#tools").getBoundingClientRect().width;
  const room = window.innerWidth - tools - sash.getBoundingClientRect().width - 160;
  const next = Math.min(Math.max(event.clientX - edge, 260), Math.max(260, room));
  project.style.width = `${next}px`;
  if (typeof app.resize === "function") app.resize();
});
function stopResize(event) {
  if (!resizing) return;
  resizing = false;
  if (event && sash.hasPointerCapture(event.pointerId)) sash.releasePointerCapture(event.pointerId);
  document.body.classList.remove("resizing");
}
sash.addEventListener("pointerup", stopResize);
sash.addEventListener("pointercancel", stopResize);

addButton.addEventListener("click", () => picker.click());
picker.addEventListener("change", () => {
  const file = picker.files && picker.files[0];
  picker.value = "";
  if (file) upload(file);
});
dropButton.addEventListener("click", removeSelected);

async function upload(file) {
  addButton.disabled = true;
  status.textContent = `Читаю ${file.name}...`;
  logLine(`Читаю ${file.name}.`);
  try {
    const body = new FormData();
    body.append("file", file, file.name);
    const response = await fetch("/api/docs", { method: "POST", body });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const message = data.error || "Не удалось прочитать PDF";
      status.textContent = message;
      logLine(`${message}.`);
      return;
    }
    logLine(`Документ ${data.name || file.name} открыт.`);
    files.push({ id: data.id, name: data.name });
    fileId = data.id;
    renderFiles();
    await reload();
  } finally {
    addButton.disabled = false;
  }
}

async function removeSelected() {
  if (!fileId) return;
  const gone = files.find((doc) => doc.id === fileId);
  dropButton.disabled = true;
  const response = await fetch(`/api/docs/${encodeURIComponent(fileId)}`, { method: "DELETE" });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const message = data.error || "Не удалось убрать документ";
    status.textContent = message;
    logLine(`${message}.`);
    dropButton.disabled = !fileId;
    return;
  }
  logLine(gone && gone.name ? `Документ ${gone.name} убран.` : "Документ убран.");
  files = files.filter((doc) => doc.id !== fileId);
  fileId = files.length ? files[files.length - 1].id : null;
  renderFiles();
  await reload();
}

function round2(value) {
  return Math.round(value * 100) / 100;
}

function selectedIds() {
  return rank.filter((id) => Object.prototype.hasOwnProperty.call(weights, id));
}

function writeEqual(ids, total) {
  const count = ids.length;
  if (!count) return;
  let used = 0;
  ids.forEach((id, index) => {
    if (index === count - 1) {
      weights[id] = round2(total - used);
      return;
    }
    const part = round2(total / count);
    weights[id] = part;
    used += part;
  });
  const tail = ids[ids.length - 1];
  weights[tail] = round2(weights[tail] + round2(total - ids.reduce((sum, id) => sum + weights[id], 0)));
}

function writeShare(ids, total) {
  if (blendMode === "equal") writeEqual(ids, total);
  else writeDescending(ids, total);
}

function writeDescending(ids, total) {
  const count = ids.length;
  if (!count) return;
  const triangle = count * (count + 1) / 2;
  let used = 0;
  ids.forEach((id, index) => {
    if (index === count - 1) {
      weights[id] = round2(total - used);
      return;
    }
    const part = round2(total * (count - index) / triangle);
    weights[id] = Math.max(0, part);
    used += weights[id];
  });
  const tail = ids[ids.length - 1];
  const drift = round2(total - ids.reduce((sum, id) => sum + weights[id], 0));
  weights[tail] = round2((weights[tail] || 0) + drift);
}

function relay() {
  const ids = selectedIds();
  if (!ids.length) return;
  if (ids.length === 1) {
    weights[ids[0]] = 1;
    return;
  }
  writeShare(ids, 1);
}

function slide(id, raw) {
  const ids = selectedIds();
  const index = ids.indexOf(id);
  if (index < 0) return;
  const above = ids.slice(0, index);
  const below = ids.slice(index + 1);
  const usedAbove = above.reduce((sum, key) => sum + Number(weights[key] || 0), 0);
  const current = round2(Number(weights[id] || 0));
  const cap = round2(Math.max(0, 1 - usedAbove));
  const ceiling = index === 0 ? cap : current;
  let next = round2(Math.min(ceiling, Math.max(0, Number(raw) || 0)));
  if (!below.length) next = current;
  weights[id] = next;
  if (below.length) writeShare(below, round2(Math.max(0, cap - next)));
}

function setBlend(mode) {
  blendMode = mode;
  relay();
  updateWeightLabels();
  scheduleRefresh();
}

function updateWeightLabels() {
  const ids = selectedIds();
  for (const row of document.querySelectorAll("#algorithms .tile")) {
    const id = row.dataset.id;
    const on = Object.prototype.hasOwnProperty.call(weights, id);
    row.querySelector("input[type=checkbox]").checked = on;
    const weight = row.querySelector(".weight");
    const label = row.querySelector(".coef");
    const name = row.querySelector(".name");
    if (!on) {
      weight.hidden = true;
      label.textContent = "";
      name.removeAttribute("title");
      continue;
    }
    const index = ids.indexOf(id);
    const last = index === ids.length - 1;
    const range = weight.querySelector("input");
    weight.hidden = false;
    range.disabled = ids.length < 2;
    range.min = "0";
    range.max = "1";
    range.value = String(weights[id]);
    label.textContent = Number(weights[id]).toFixed(2);
    name.title = ids.length < 2
      ? "Одна функция. Коэффициент 1."
      : last
        ? "Здесь остаток. Ниже функций нет."
        : index === 0
          ? "Сдвиг пересчитывает функции ниже."
          : "Влево отдает остаток функциям ниже.";
  }
  const equal = document.querySelector("#blend-equal");
  const descend = document.querySelector("#blend-descend");
  if (equal) equal.classList.toggle("on", blendMode === "equal");
  if (descend) descend.classList.toggle("on", blendMode === "descend");
}

function toggleAlgorithm(id, on) {
  if (on) weights[id] = 0;
  else delete weights[id];
  relay();
  updateWeightLabels();
  scheduleRefresh();
}

function scheduleRefresh() {
  clearTimeout(voteTimer);
  voteTimer = setTimeout(() => {
    refreshAll();
  }, 200);
}

function idleCheck(message) {
  document.querySelector("#check-summary").textContent = message;
  const body = document.querySelector("#check-body");
  body.replaceChildren();
  const row = document.createElement("tr");
  const cell = document.createElement("td");
  cell.colSpan = 4;
  cell.className = "empty";
  cell.textContent = message;
  row.append(cell);
  body.append(row);
}

async function refreshAll() {
  const mine = ++voteTicket;
  if (voteAbort && voteRunning) {
    voteAbort.abort();
    logLine("Прежний просчет остановлен.");
  }
  voteRunning = false;
  voteAbort = null;
  clearRings();
  const chosen = { ...weights };
  const indicator = document.querySelector("#agent-status");
  indicator.textContent = "AI Agent выключен. Запросов к модели нет.";
  const analysis = document.querySelector("#analysis-note");
  if (!Object.keys(chosen).length) {
    closeZone();
    if (simulation) simulation.alpha(0.35).restart();
    if (nodes.length) frame(nodes, 0);
    draw();
    analysis.textContent = "Отметьте алгоритм сопоставления.";
    idleCheck("Отметьте алгоритм сопоставления.");
    paintStatus(nodes.length);
    setBusy(false);
    return;
  }
  analysis.textContent = "Считаю...";
  document.querySelector("#check-summary").textContent = "Считаю...";
  const payload = {
    weights: chosen,
    checks: [...checksOn],
    threshold,
    filters: [...filtersOn],
  };
  const agent = Object.hasOwn(chosen, "agent") ? activeAgent() : null;
  if (Object.hasOwn(chosen, "agent") && (!agent?.url.trim() || !agent.model.trim())) {
    const hint = "AI Agent требует URL и модель. Нажмите логотип Morpheus → Агенты.";
    indicator.textContent = hint;
    analysis.textContent = hint;
    idleCheck(hint);
    setBusy(false);
    return;
  }
  if (agent) payload.agent = agent;
  const model = agent && agent.model ? agent.model : "";
  if (agent) indicator.textContent = `${model} · Подбираю пары...`;
  logLine(model ? `Подбираю пары для ${model}.` : "Считаю сопоставление.");
  setBusy(true);
  stageShown = "";
  const started = performance.now();
  const flight = new AbortController();
  voteAbort = flight;
  voteRunning = true;
  let report = {};
  let reportResponse;
  try {
    reportResponse = await fetch("/api/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: flight.signal,
    });
    report = await readEvents(reportResponse, flight.signal, stats => {
      const { left, right, sent, answers, valid } = stats;
      const total = left * right;
      if (!total) {
        const missing = !files.some(f => f.source) ? "Выберите исходный PDF слева в разделе Проект."
          : !files.some(f => !f.source) ? "Добавьте документ справа." : "Проверьте фильтры и текст PDF.";
        indicator.textContent = `Запросов нет. Пунктов слева ${left}, справа ${right}. ${missing}`;
        return;
      }
      const state = answers === total ? "Готово" : sent > answers ? "Жду ответ" : "Сопоставление";
      indicator.textContent = `${model} · ${state}. Запросов ${sent} из ${total}, ответов ${answers}, оценок ${valid}.`;
    });
    if (!reportResponse.ok || !report.match) {
      throw Object.assign(new Error(report.error || "Не получен результат расчета"), { board: true });
    }
  } catch (error) {
    if (mine !== voteTicket || (error && error.name === "AbortError")) return;
    const message = error && error.board ? error.message : "Не удалось посчитать";
    if (agent) indicator.textContent += ` Расчет прерван. ${message}`;
    analysis.textContent = message;
    logLine(error && error.board ? `${message}.` : "Запрос не дошел.");
    return;
  } finally {
    if (mine === voteTicket) {
      voteRunning = false;
      setBusy(false);
      clearRings();
    }
  }
  if (mine !== voteTicket) return;
  const elapsed = ((performance.now() - started) / 1000).toFixed(1);
  const match = report.match;
  if (agent) logLine(indicator.textContent);
  dock(match.links || [], match.lane || 0);
  paintStatus(nodes.length);
  logLine(`Сопоставление: связей ${(match.links || []).length}. Прошло ${elapsed} с.`);
  if (!checksOn.size) {
    idleCheck("Отметьте проверку.");
    analysis.textContent = `Связей ${report.links || 0}. Отметьте проверку.`;
    logLine(`Отчет: связей ${report.links || 0}. Проверка не отмечена.`);
    return;
  }
  renderCheck(report);
  const findings = (report.findings || []).length;
  analysis.textContent = `Связей ${report.links || 0}, замечаний ${findings}.`;
  logLine(`Отчет: связей ${report.links || 0}, замечаний ${findings}.`);
}

function setBusy(on) {
  const button = document.querySelector('#dock button[data-desk="trace"]');
  if (button) button.classList.toggle("busy", on);
}

let stageShown = "";

function clearRings() {
  for (const ring of document.querySelectorAll(".ring.live")) ring.classList.remove("live");
}

function showRing(kind, id) {
  const box = document.querySelector(kind === "check" ? "#checks" : "#algorithms");
  const other = document.querySelector(kind === "check" ? "#algorithms" : "#checks");
  if (other) {
    for (const ring of other.querySelectorAll(".ring.live")) ring.classList.remove("live");
  }
  let name = id;
  if (box) {
    for (const ring of box.querySelectorAll(".ring")) {
      const row = ring.closest("[data-id]");
      const on = Boolean(row && row.dataset.id === id);
      ring.classList.toggle("live", on);
      if (on && row.dataset.name) name = row.dataset.name;
    }
  }
  const key = `${kind}:${id}`;
  if (key === stageShown) return;
  stageShown = key;
  const analysis = document.querySelector("#analysis-note");
  if (analysis) analysis.textContent = kind === "check" ? `Сравнение: ${name}` : `Функция: ${name}`;
  logLine(kind === "check" ? `Сравнение: ${name}.` : `Функция: ${name}.`);
}

function ringMark() {
  const ring = document.createElement("span");
  ring.className = "ring";
  ring.setAttribute("aria-hidden", "true");
  return ring;
}

async function readEvents(response, signal, onInference) {
  const type = response.headers.get("content-type") || "";
  if (!type.includes("ndjson")) return response.json().catch(() => ({}));
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  let result = null;
  while (true) {
    const step = await reader.read();
    if (signal.aborted) throw new DOMException("Aborted", "AbortError");
    if (step.done) break;
    pending += decoder.decode(step.value, { stream: true });
    let cut = pending.indexOf("\n");
    while (cut >= 0) {
      const line = pending.slice(0, cut).trim();
      pending = pending.slice(cut + 1);
      if (line) {
        const event = JSON.parse(line);
        if (event.inference) onInference(event.inference);
        if (event.error) {
          const failure = new Error(event.error);
          failure.board = true;
          throw failure;
        }
        if (event.stage && event.id) showRing(event.stage, event.id);
        if (event.result) result = event.result;
      }
      cut = pending.indexOf("\n");
    }
  }
  return result || {};
}

function logLine(text) {
  const box = document.querySelector("#log");
  if (!box) return;
  const stamp = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  const line = document.createElement("div");
  line.textContent = `${pad(stamp.getHours())}:${pad(stamp.getMinutes())}:${pad(stamp.getSeconds())}  ${text}`;
  box.append(line);
  while (box.childElementCount > 200) box.firstElementChild.remove();
  box.scrollTop = box.scrollHeight;
}

function showDesk(name) {
  document.querySelector("#check").hidden = name !== "check";
  document.querySelector("#trace").hidden = name !== "trace";
  for (const button of document.querySelectorAll("#dock button")) {
    button.classList.toggle("on", button.dataset.desk === name);
  }
  if (name === "workspace" && typeof app.resize === "function") app.resize();
}

function pointCell(doc, page, title) {
  const cell = document.createElement("td");
  const where = document.createElement("span");
  where.className = "where";
  where.textContent = page ? `${doc}, стр. ${page}` : doc;
  const name = document.createElement("span");
  name.textContent = title || "";
  cell.append(where, name);
  return cell;
}

function renderCheck(data) {
  const findings = data.findings || [];
  const summary = document.querySelector("#check-summary");
  const body = document.querySelector("#check-body");
  const voice = catalog
    .filter((item) => data.weights && data.weights[item.id] !== undefined)
    .map((item) => `${item.name} ${Number(data.weights[item.id]).toFixed(2)}`)
    .join(", ");
  const head = `Связей ${data.links || 0}. Замечаний ${findings.length}.`;
  summary.textContent = voice ? `${head} ${voice}` : head;
  body.replaceChildren();
  const note = !data.links
    ? "Связей нет, сверять нечего."
    : findings.length
      ? ""
      : "По связанным пунктам расхождений нет.";
  if (note) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 4;
    cell.className = "empty";
    cell.textContent = note;
    row.append(cell);
    body.append(row);
    return;
  }
  for (const item of findings) {
    const row = document.createElement("tr");
    const check = document.createElement("td");
    check.textContent = item.check || "";
    const remark = document.createElement("td");
    remark.textContent = item.note || "";
    row.append(
      check,
      pointCell(item.sourceDoc, item.sourcePage, item.sourceTitle),
      pointCell(item.targetDoc, item.targetPage, item.targetTitle),
      remark,
    );
    body.append(row);
  }
}

function bindTileDrag(row) {
  const grip = row.querySelector(".grip");
  grip.addEventListener("dragstart", (event) => {
    row.classList.add("dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", row.dataset.id);
  });
  row.addEventListener("dragover", (event) => {
    event.preventDefault();
    const dragging = document.querySelector("#algorithms .tile.dragging");
    if (!dragging || dragging === row) return;
    const mid = row.getBoundingClientRect().top + row.getBoundingClientRect().height / 2;
    row.parentElement.insertBefore(dragging, event.clientY < mid ? row : row.nextSibling);
  });
  row.addEventListener("drop", (event) => event.preventDefault());
  grip.addEventListener("dragend", () => {
    row.classList.remove("dragging");
    const slots = selectedIds().map((id) => weights[id]);
    rank = [...document.querySelectorAll("#algorithms .tile")].map((item) => item.dataset.id);
    selectedIds().forEach((id, index) => {
      weights[id] = slots[index];
    });
    updateWeightLabels();
    scheduleRefresh();
  });
}

async function loadAlgorithms() {
  const box = document.querySelector("#algorithms");
  const response = await fetch("/api/algorithms");
  const data = await response.json().catch(() => ({ algorithms: [] }));
  catalog = data.algorithms || [];
  rank = catalog.map((item) => item.id);
  box.replaceChildren();
  for (const item of catalog) {
    const row = document.createElement("div");
    row.className = "tile";
    row.dataset.id = item.id;
    row.dataset.name = item.name;
    const head = document.createElement("div");
    head.className = "head";
    const grip = document.createElement("span");
    grip.className = "grip";
    grip.draggable = true;
    grip.setAttribute("role", "button");
    grip.setAttribute("aria-label", `Порядок: ${item.name}`);
    grip.textContent = "::";
    grip.title = "Перетащите, чтобы изменить порядок";
    const label = document.createElement("label");
    label.className = "head";
    const boxInput = document.createElement("input");
    boxInput.type = "checkbox";
    const name = document.createElement("span");
    name.className = "name";
    name.textContent = item.name;
    const coef = document.createElement("span");
    coef.className = "coef";
    label.append(ringMark(), boxInput, name, coef);
    head.append(grip, label);
    const weight = document.createElement("label");
    weight.className = "weight";
    weight.hidden = true;
    const range = document.createElement("input");
    range.type = "range";
    range.min = "0";
    range.max = "1";
    range.step = "0.01";
    range.value = "1";
    weight.append(range);
    row.append(head, weight);
    boxInput.addEventListener("change", () => {
      toggleAlgorithm(item.id, boxInput.checked);
    });
    range.addEventListener("input", () => {
      slide(item.id, Number(range.value));
      updateWeightLabels();
      scheduleRefresh();
    });
    bindTileDrag(row);
    box.append(row);
  }
  updateWeightLabels();
}

async function loadFilters() {
  const box = document.querySelector("#filters");
  const response = await fetch("/api/filters");
  const data = await response.json().catch(() => ({ filters: [] }));
  if (!response.ok || !(data.filters || []).length) return false;
  box.replaceChildren();
  filtersOn = new Set();
  for (const item of data.filters || []) {
    if (item.on) filtersOn.add(item.id);
    const label = document.createElement("label");
    label.className = "tick";
    label.title = item.note || "";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = Boolean(item.on);
    const name = document.createElement("span");
    name.textContent = item.name;
    label.append(input, name);
    input.addEventListener("change", () => {
      if (input.checked) filtersOn.add(item.id);
      else filtersOn.delete(item.id);
      reload();
    });
    box.append(label);
  }
  return true;
}

async function loadChecks() {
  const box = document.querySelector("#checks");
  const response = await fetch("/api/checks");
  const data = await response.json().catch(() => ({ checks: [] }));
  box.replaceChildren();
  checksOn = new Set();
  for (const item of data.checks || []) {
    checksOn.add(item.id);
    const label = document.createElement("label");
    label.className = "tick";
    label.dataset.id = item.id;
    label.dataset.name = item.name;
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = true;
    const name = document.createElement("span");
    name.textContent = item.name;
    label.append(ringMark(), input, name);
    input.addEventListener("change", () => {
      if (input.checked) checksOn.add(item.id);
      else checksOn.delete(item.id);
      scheduleRefresh();
    });
    box.append(label);
  }
}

const AGENT_KEY = "morpheus-agents";

function readAgents() {
  try {
    const raw = JSON.parse(localStorage.getItem(AGENT_KEY) || "[]");
    if (!Array.isArray(raw)) return [];
    return raw.filter((item) => item && typeof item === "object").map((item) => ({
      id: String(item.id || ""),
      url: String(item.url || ""),
      token: String(item.token || ""),
      model: String(item.model || ""),
      on: Boolean(item.on),
    })).filter((item) => item.id);
  } catch (error) {
    return [];
  }
}

function writeAgents(items) {
  localStorage.setItem(AGENT_KEY, JSON.stringify(items));
}

function activeAgent() {
  const found = readAgents().find((item) => item.on);
  if (!found) return null;
  return { url: found.url, token: found.token, model: found.model };
}

function field(title, input) {
  const label = document.createElement("label");
  const name = document.createElement("span");
  name.textContent = title;
  label.append(name, input);
  return label;
}

function renderAgents() {
  const box = document.querySelector("#agent-list");
  const items = readAgents();
  box.replaceChildren();
  for (const item of items) {
    const card = document.createElement("article");
    card.className = "agent-card";
    const pick = document.createElement("label");
    pick.className = "pick";
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "agent-on";
    radio.checked = item.on;
    const pickName = document.createElement("span");
    pickName.textContent = "Использовать в AI Agent";
    pick.append(radio, pickName);
    const url = document.createElement("input");
    url.type = "url";
    url.value = item.url;
    url.placeholder = "https://openrouter.ai/api/v1";
    url.autocomplete = "off";
    const provider = document.createElement("select");
    provider.add(new Option("Свой сервер", ""));
    provider.add(new Option("OpenAI", "https://api.openai.com/v1"));
    provider.add(new Option("OpenRouter", "https://openrouter.ai/api/v1"));
    provider.value = url.value.replace(/\/+$/, "");
    if (provider.selectedIndex < 0) provider.selectedIndex = 0;
    url.readOnly = !!provider.value;
    const token = document.createElement("input");
    token.type = "password";
    token.value = item.token;
    token.autocomplete = "off";
    const model = document.createElement("input");
    model.type = "text";
    model.value = item.model;
    model.placeholder = "qwen/qwen-2.5-7b-instruct";
    model.autocomplete = "off";
    const load = document.createElement("button");
    load.type = "button";
    load.textContent = "Загрузить модели";
    const status = document.createElement("small");
    status.setAttribute("role", "status");
    const choices = document.createElement("select");
    choices.setAttribute("aria-label", "Выбор модели");
    choices.hidden = true;
    const end = document.createElement("div");
    end.className = "row-end";
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Убрать";
    end.append(remove);
    card.append(
      pick,
      field("Провайдер", provider),
      field("Базовый адрес", url),
      field("API-токен", token),
      load, status, choices,
      field("ID модели (можно ввести вручную)", model),
      end,
    );
    const save = () => {
      const next = readAgents().map((row) => row.id === item.id
        ? { ...row, url: url.value, token: token.value, model: model.value }
        : row);
      writeAgents(next);
    };
    let revision = 0;
    function resetList() {
      revision++;
      choices.hidden = true;
      status.textContent = "";
      load.disabled = false;
      save();
    }
    provider.addEventListener("change", () => {
      url.value = provider.value;
      url.readOnly = !!provider.value;
      token.value = model.value = "";
      resetList();
    });
    url.addEventListener("input", () => {
      token.value = model.value = "";
      resetList();
    });
    token.addEventListener("input", resetList);
    model.addEventListener("input", () => {
      choices.value = model.value;
      save();
    });
    choices.addEventListener("change", () => {
      model.value = choices.value;
      save();
    });
    load.addEventListener("click", async () => {
      const current = ++revision;
      load.disabled = true;
      choices.hidden = true;
      status.textContent = "Загружаю список…";
      try {
        const response = await fetch("/api/agent/models", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ agent: { url: url.value, token: token.value } }),
        });
        const result = await response.json();
        if (revision !== current || !card.isConnected) return;
        if (!response.ok) {
          status.textContent = result.error;
          return;
        }
        const ids = result.models;
        choices.replaceChildren(new Option("Выберите модель", ""), ...ids.map(id => new Option(id, id)));
        choices.hidden = !ids.length;
        status.textContent = ids.length ? "Выберите модель с поддержкой Chat Completions." : "Список пуст. Введите ID вручную.";
        if (ids.length === 1 && !model.value.trim()) {
          model.value = ids[0];
          save();
        }
        choices.value = ids.includes(model.value) ? model.value : "";
      } catch {
        if (revision === current) status.textContent = "Не удалось загрузить список. Введите ID вручную.";
      } finally {
        if (revision === current) load.disabled = false;
      }
    });
    radio.addEventListener("change", () => {
      if (!radio.checked) return;
      writeAgents(readAgents().map((row) => ({ ...row, on: row.id === item.id })));
      renderAgents();
    });
    remove.addEventListener("click", () => {
      const left = readAgents().filter((row) => row.id !== item.id);
      if (item.on && left.length) left[0] = { ...left[0], on: true };
      writeAgents(left);
      renderAgents();
    });
    box.append(card);
  }
}

function openSettings() {
  document.querySelector("#settings").hidden = false;
  renderAgents();
}

function closeSettings() {
  document.querySelector("#settings").hidden = true;
}

document.querySelector("#brand").addEventListener("click", openSettings);
document.querySelector("#settings-close").addEventListener("click", closeSettings);
document.querySelector("#settings").addEventListener("click", (event) => {
  if (event.target.id === "settings") closeSettings();
});
document.querySelector(".settings-card").addEventListener("click", (event) => {
  event.stopPropagation();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !document.querySelector("#settings").hidden) closeSettings();
});
document.querySelector("#agent-add").addEventListener("click", () => {
  const items = readAgents();
  items.push({
    id: `${Date.now()}`,
    url: "",
    token: "",
    model: "",
    on: items.every((item) => !item.on),
  });
  writeAgents(items);
  renderAgents();
});

for (const button of document.querySelectorAll("#dock button")) {
  button.addEventListener("click", () => showDesk(button.dataset.desk));
}
document.querySelector("#blend-equal").addEventListener("click", () => setBlend("equal"));
document.querySelector("#blend-descend").addEventListener("click", () => setBlend("descend"));
document.querySelector("#threshold").addEventListener("input", (event) => {
  threshold = Number(event.target.value);
  document.querySelector("#threshold-value").textContent = threshold.toFixed(2);
  scheduleRefresh();
});

loadAlgorithms();
loadChecks();
loadFilters().then((ok) => {
  if (ok) reload();
});
