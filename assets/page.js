"use strict";
const project = JSON.parse(document.getElementById("data").textContent);
const blocks = new Map(project.blocks.map(b => [b.id, b]));
const zones = new Map(project.zones.map(z => [z.id, z]));
const $ = id => document.getElementById(id);

const ICONS = {
  folder: "M2 5.5A1.5 1.5 0 0 1 3.5 4H8l2 2h6.500A1.5 1.5 0 0 1 18 7.500v7A1.5 1.5 0 0 1 16.5 16h-13A1.5 1.5 0 0 1 2 14.500z",
  code: "M7 6l-4 4 4 4M13 6l4 4-4 4",
  test: "M10 2.500a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15zM6.5 10.200l2.4 2.4 4.6-5",
  web: "M10 2.500a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15zM2.5 10h15M10 2.500c5 5 5 10 0 15M10 2.500c-5 5-5 10 0 15",
  data: "M4 5c0-3 12-3 12 0v10c0 3-12 3-12 0zM4 5c0 3 12 3 12 0M4 10c0 3 12 3 12 0",
  doc: "M5 2.500h7l3.5 3.500v11.500H5zM8 9h5M8 12.500h5",
};
const ORIGINS = {
  header: "Texte de l'auteur, lu en tête du fichier.",
  known: "Rôle habituel d'un fichier de ce nom.",
};

/* Comme dans PlanteBar : le survol explique, le clic fige, un second clic libère. */
let active = null, pinned = null, tab = "overview";
const hidden = new Set(["teste"]);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// Type -> bouton, intitulé vu de la source, intitulé vu de la cible.
const LINK_TYPES = {
  import: ["Importe", "Importe", "Importé par"],
  herite: ["Hérite", "Hérite de ou implémente", "Repris par héritage par"],
  utilise: ["Utilise", "Utilise", "Utilisé par"],
  charge: ["Charge", "Charge", "Chargé par"],
  lance: ["Lance", "Lance", "Lancé par"],
  cite: ["Cite", "Cite", "Cité par"],
  genere: ["Génère", "Génère", "Généré à partir de"],
  teste: ["Teste", "Teste", "Testé par"],
};

/* Le premier type du lien qui n'est pas masqué : il donne la couleur de la flèche. */
function shownType(link) {
  return link.types.find(type => !hidden.has(type));
}

function drawFilters() {
  for (const [type, [label]] of Object.entries(LINK_TYPES)) {
    if (!project.links.some(l => l.types.includes(type))) continue;
    const button = el("button", "t-" + type);
    button.type = "button";
    button.dataset.kind = type;
    button.setAttribute("aria-pressed", !hidden.has(type));
    button.append(el("i"), label);
    $("filters").append(button);
  }
}

function visibleLinks() {
  return tab === "links" ? project.links.filter(l => shownType(l)) : project.links;
}

function makeBlock(block) {
  const button = el("button", "block" + (block.role === "test" ? " test" : ""));
  button.type = "button";
  button.dataset.id = block.id;
  button.title = block.id;
  button.innerHTML = `<svg viewBox="0 0 20 20" aria-hidden="true"><path d="${ICONS[block.icon]}"/></svg>`;
  const label = el("span", "label");
  const size = block.fileCount ? `${block.fileCount} fichiers` : [block.language, block.lines + " lignes"].filter(Boolean).join(" · ");
  label.append(el("b", "", block.name), el("small", "", block.text || size));
  button.append(label);
  watch(button, block.id);
  return button;
}

function watch(button, id) {
  button.addEventListener("mouseenter", () => hover(id));
  button.addEventListener("focus", () => hover(id));
  button.addEventListener("click", event => { event.stopPropagation(); pin(id); });
}

function hover(id) { if (!pinned && active !== id) { active = id; refresh(); } }
function pin(id) { pinned = pinned === id ? null : id; active = id; refresh(); }
function reset() { active = pinned = null; refresh(); }

/* Allume l'élément actif et ses voisins, éteint le reste. Une zone n'éteint rien. */
function refresh() {
  const isBlock = blocks.has(active);
  const near = new Set([active]);
  if (isBlock) for (const l of visibleLinks()) {
    if (l.from === active) near.add(l.to);
    if (l.to === active) near.add(l.from);
  }
  for (const node of document.querySelectorAll("[data-id]")) {
    const id = node.dataset.id;
    node.classList.toggle("active", id === active);
    node.classList.toggle("pinned", id === pinned);
    node.classList.toggle("dim", isBlock && !near.has(id));
    node.setAttribute("aria-pressed", id === pinned);
  }
  const arrows = [...document.querySelectorAll(".arrow")];
  for (const arrow of arrows) {
    const lit = arrow.dataset.from === active || arrow.dataset.to === active;
    arrow.style.opacity = isBlock ? (lit ? 1 : .06) : (arrows.length > 40 ? .3 : .6);
  }
  // Les flèches allumées passent au-dessus des autres.
  if (isBlock) for (const arrow of arrows) {
    if (arrow.style.opacity === "1") arrow.parentNode.append(arrow);
  }
  showPanel();
}

function row(name, text, id) {
  const node = el(id ? "button" : "div", "row");
  node.append(el("b", "", name));
  if (text) node.append(el("span", "", text));
  if (id) { node.type = "button"; node.addEventListener("click", () => { pinned = null; pin(id); }); }
  return node;
}

function section(panel, title, rows) {
  if (rows.length) panel.append(el("h3", "", title), ...rows);
}

/* Après un changement d'onglet ou de filtre : un élément absent de l'écran éteindrait tout le reste. */
function forgetIfAbsent() {
  const present = [...$(tab).querySelectorAll("[data-id]")].some(node => node.dataset.id === active);
  if (!pinned || !present) active = pinned = null;
}

function showPanel() {
  const panel = $("panel");
  panel.replaceChildren();
  panel.scrollTop = 0;
  const block = blocks.get(active), zone = zones.get(active);
  if (block) {
    panel.append(el("h2", "", block.name));
    panel.append(block.text ? el("p", "", block.text) : el("p", "missing", "Pas encore d'explication pour cet élément."));
    if (ORIGINS[block.origin]) panel.append(el("p", "origin", ORIGINS[block.origin]));
    const links = visibleLinks();
    const other = id => row(blocks.get(id).name, blocks.get(id).text, id);
    for (const [type, [, outgoing, incoming]] of Object.entries(LINK_TYPES)) {
      const typed = links.filter(l => l.types.includes(type));
      section(panel, outgoing, typed.filter(l => l.from === block.id).map(l => other(l.to)));
      section(panel, incoming, typed.filter(l => l.to === block.id).map(l => other(l.from)));
    }
    for (const made of block.generates || []) {
      section(panel, `${made.source.split("/").pop()} génère ${made.files.length} fichier${made.files.length > 1 ? "s" : ""}`,
        made.files.map(f => row(f.path.split("/").pop(), `${f.tool} · ${f.path}`)));
    }
    if (block.files) {
      const rows = block.files.map(f => row(f.name, f.text));
      if (block.fileCount > block.files.length) rows.push(row(`et ${block.fileCount - block.files.length} autres fichiers`));
      section(panel, "Contient", rows);
    }
    section(panel, "Emplacement", [row(block.id, [block.language, block.lines + " lignes"].filter(Boolean).join(" · "))]);
  } else if (zone) {
    panel.append(el("h2", "", zone.title), el("p", "", zone.text));
    section(panel, "Contient", zone.blocks.map(id => row(blocks.get(id).name, blocks.get(id).text, id)));
  } else {
    panel.append(el("h2", "", project.name));
    if (project.summary) panel.append(el("p", "", project.summary));
    panel.append(el("p", "origin", tab === "links"
      ? "Chaque flèche va d'un fichier vers celui dont il a besoin. Survole un bloc pour n'allumer que ses liens, clique pour figer, clique dans le vide pour tout rallumer."
      : "Survole un bloc pour savoir à quoi il sert : ceux qui lui sont liés restent allumés. Clique pour figer l'explication, clique dans le vide pour tout rallumer."));
  }
}

function drawOverview() {
  for (const zone of project.zones) {
    const card = el("div", "zone"), title = el("button", "", zone.title.replaceAll("/", "/\u200b")), grid = el("div", "grid");
    title.type = "button";
    title.dataset.zone = zone.id;
    title.addEventListener("mouseenter", () => hover(zone.id));
    title.addEventListener("focus", () => hover(zone.id));
    title.addEventListener("click", event => { event.stopPropagation(); pinned = null; hover(zone.id); });
    grid.append(...zone.blocks.map(id => makeBlock(blocks.get(id))));
    card.append(title, grid);
    $("overview").append(card);
  }
}

/* ---- Onglet Liens : disposition portée de VueConnexions.swift ---- */

const BOX = { width: 170, height: 36 }, TITLE = 30, ROW = 54, MIN_GAP = 70;

/* Méthode du barycentre : chaque bloc se rapproche de la hauteur moyenne de ses voisins. */
function orderColumns(columns, links) {
  const near = new Map();
  for (const l of links) for (const [a, b] of [[l.from, l.to], [l.to, l.from]]) {
    if (!near.has(a)) near.set(a, []);
    near.get(a).push(b);
  }
  for (let pass = 0; pass < 8; pass++) columns.forEach((column, i) => {
    const height = new Map();
    for (const c of columns) c.forEach((id, rank) => height.set(id, (rank + .5) / c.length));
    // Un bloc qui ne fait que générer du code n'a pas de voisin : il garde sa place.
    const target = id => near.has(id)
      ? near.get(id).reduce((sum, n) => sum + height.get(n), 0) / near.get(id).length : height.get(id);
    columns[i] = column.map((id, rank) => ({ id, rank, y: target(id) }))
      .sort((a, b) => a.y - b.y || a.rank - b.rank).map(x => x.id);
  });
  return columns;
}

function layout(columns, links, available) {
  const width = Math.max(available, columns.length * BOX.width + (columns.length - 1) * MIN_GAP);
  const height = TITLE + ROW * Math.max(...columns.map(c => c.length), 6);
  const step = columns.length > 1 ? (width - BOX.width) / (columns.length - 1) : 0;
  const boxes = new Map();
  columns.forEach((column, i) => {
    const pitch = (height - TITLE) / column.length;
    column.forEach((id, rank) => boxes.set(id, { column: i, x: i * step, y: TITLE + (rank + .5) * pitch }));
  });

  // Une flèche qui saute une colonne passe entre deux blocs : cachée derrière l'un, elle semblerait y mener.
  const slots = new Map();
  const routes = links.map(link => {
    const a = boxes.get(link.from), b = boxes.get(link.to), way = Math.sign(b.column - a.column), stops = [];
    for (let c = a.column + way; way && c !== b.column; c += way) {
      const ideal = a.y + (b.y - a.y) * (c - a.column) / (b.column - a.column);
      const ys = columns[c].map(id => boxes.get(id).y), edge = BOX.height / 2 + 9;
      const free = [ys[0] - edge, ...ys.slice(1).map((y, k) => (y + ys[k]) / 2), ys.at(-1) + edge];
      const y = free.reduce((best, v) => Math.abs(v - ideal) < Math.abs(best - ideal) ? v : best);
      const stop = { enter: c * step + (way > 0 ? 0 : BOX.width), leave: c * step + (way > 0 ? BOX.width : 0), y, ideal };
      const key = c + ":" + y;
      if (!slots.has(key)) slots.set(key, []);
      slots.get(key).push(stop);
      stops.push(stop);
    }
    // Même colonne : la flèche boucle d'un seul côté, vers l'intérieur du schéma.
    const loop = a.column === columns.length - 1 && columns.length > 1 ? -1 : 1;
    return { link, a, b, stops, out: way || loop, into: way || -loop };
  });
  for (const group of slots.values()) {
    const gap = Math.min(5, 16 / group.length);
    group.sort((p, q) => p.ideal - q.ideal).forEach((s, k) => { s.y += (k - (group.length - 1) / 2) * gap; });
  }

  // Sur un même côté d'un bloc, les flèches sont espacées et triées selon la hauteur où elles vont.
  const sides = new Map();
  const attach = (box, side, end) => {
    const key = box.column + ":" + box.y + ":" + side;
    if (!sides.has(key)) sides.set(key, []);
    end.x = box.x + (side > 0 ? BOX.width : 0);
    sides.get(key).push({ box, end });
    return end;
  };
  for (const r of routes) {
    r.start = attach(r.a, r.out, { toward: r.stops[0]?.y ?? r.b.y });
    r.end = attach(r.b, -r.into, { toward: r.stops.at(-1)?.y ?? r.a.y });
  }
  for (const group of sides.values()) {
    const gap = Math.min(6, (BOX.height - 8) / group.length);
    group.sort((p, q) => p.end.toward - q.end.toward)
      .forEach(({ box, end }, k) => { end.y = box.y + (k - (group.length - 1) / 2) * gap; });
  }
  return { width, height, step, boxes, routes };
}

/* Courbe en S : elle part et arrive à l'horizontale. */
function curve(from, to, out, into) {
  const bend = out === into ? Math.max(24, Math.abs(to.x - from.x) / 2) : Math.min(20 + Math.abs(to.y - from.y) * .1, 50);
  return `C${from.x + out * bend} ${from.y} ${to.x - into * bend} ${to.y} ${to.x} ${to.y}`;
}

function drawArrow(route) {
  const NS = "http://www.w3.org/2000/svg", tip = 6;
  const group = document.createElementNS(NS, "g"), line = document.createElementNS(NS, "path");
  const head = document.createElementNS(NS, "polygon");
  const { start, end, stops, out, into, link } = route;
  const last = { x: end.x - into * tip, y: end.y };
  let d = `M${start.x} ${start.y}`, from = start;
  for (const s of stops) {
    d += curve(from, { x: s.enter, y: s.y }, out, out) + `L${s.leave} ${s.y}`;
    from = { x: s.leave, y: s.y };
  }
  line.setAttribute("d", d + curve(from, last, out, into));
  head.setAttribute("points", `${end.x},${end.y} ${last.x},${end.y - 3.5} ${last.x},${end.y + 3.5}`);
  group.setAttribute("class", "arrow t-" + shownType(link));
  group.dataset.from = link.from;
  group.dataset.to = link.to;
  group.append(line, head);
  return group;
}

/* Permet d'aller à la ligne entre les mots d'un nom : "CalculNote", "mon_fichier.py". */
function breakable(name) {
  return name.replace(/([a-zà-ÿ0-9])(?=[A-ZÀ-Þ])|([._/-])(?=.)/g, "$&\u200b");
}

function drawLinks() {
  const graph = $("graph"), links = project.links.filter(l => shownType(l));
  graph.replaceChildren();
  const used = new Set(links.flatMap(l => [l.from, l.to]));
  // Un modèle ou une grammaire n'importe rien : sans colonne à part, on ne pourrait pas cliquer dessus.
  const colored = new Set(project.roles.map(role => role.id));
  const makers = project.blocks.filter(b => b.generates && !colored.has(b.role)).map(b => b.id);
  if (!links.length && !makers.length) {
    graph.append(el("p", "", "Aucun lien à afficher entre les fichiers de ce projet."));
    return;
  }
  const roles = project.roles.map(role => ({ role, ids: project.blocks.filter(b => b.role === role.id && used.has(b.id)).map(b => b.id) }))
    .filter(c => c.ids.length);
  if (makers.length) roles.unshift({ role: { title: "Génère du code" }, ids: makers });
  // Cible d'un seul lien « génère » : elle n'a pas de rôle, mais sa flèche a besoin d'un bloc.
  const placed = new Set(roles.flatMap(c => c.ids));
  const rest = [...used].filter(id => !placed.has(id));
  if (rest.length) roles.push({ role: { title: "Code généré" }, ids: rest });
  // Les tests appellent tout le reste : à gauche, leurs flèches vont dans le même sens que les autres.
  roles.sort((a, b) => (b.role.id === "test") - (a.role.id === "test"));
  const columns = orderColumns(roles.map(c => c.ids), links);
  const plan = layout(columns, links, $("links").clientWidth - 40);
  graph.style.width = plan.width + "px";
  graph.style.height = plan.height + "px";
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "arrows");
  svg.setAttribute("width", plan.width);
  svg.setAttribute("height", plan.height);
  svg.setAttribute("aria-hidden", "true"); // les mêmes liens sont écrits dans le volet
  svg.append(...plan.routes.map(drawArrow));
  graph.append(svg);
  roles.forEach(({ role }, i) => {
    const title = el("h3", "", role.title);
    title.style.left = i * plan.step + "px";
    graph.append(title);
  });
  for (const id of columns.flat()) {
    const node = makeBlock(blocks.get(id)), box = plan.boxes.get(id);
    node.querySelector("b").textContent = breakable(blocks.get(id).shortName);
    node.style.left = box.x + "px";
    node.style.top = box.y - BOX.height / 2 + "px";
    graph.append(node);
  }
}

function show(name) {
  tab = name;
  for (const button of document.querySelectorAll("[role=tab]")) button.setAttribute("aria-selected", button.dataset.tab === name);
  for (const id of ["overview", "links", "tree"]) $(id).hidden = id !== name;
  if (name === "links") drawLinks();
  forgetIfAbsent();
  refresh();
}

for (const button of document.querySelectorAll("[role=tab]")) button.addEventListener("click", () => show(button.dataset.tab));
drawFilters();
for (const button of document.querySelectorAll("[data-kind]")) button.addEventListener("click", event => {
  event.stopPropagation();
  const kind = button.dataset.kind;
  if (!hidden.delete(kind)) hidden.add(kind);
  button.setAttribute("aria-pressed", !hidden.has(kind));
  drawLinks();
  forgetIfAbsent();
  refresh();
});
for (const id of ["overview", "links"]) $(id).addEventListener("click", reset);
document.addEventListener("keydown", event => { if (event.key === "Escape") reset(); });
window.addEventListener("resize", () => { if (tab === "links") { drawLinks(); forgetIfAbsent(); refresh(); } });
drawOverview();
show("overview");
