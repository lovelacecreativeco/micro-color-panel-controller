"use strict";
const $ = (s, r = document) => r.querySelector(s);
const KNOBS = ["Y_LIFT", "Y_GAMMA", "Y_GAIN", "CONTRAST", "PIVOT", "MID_DETAIL", "COLOR_BOOST", "SHADOWS",
  "HIGHLIGHTS", "SATURATION", "HUE", "LUM_MIX"];
const SIDES = ["LEFT", "CENTER", "RIGHT"];
const LEGEND = { H_LITE: "H/LITE", SHIFT_UP: "◤ SHIFT UP", SHIFT_DOWN: "SHIFT DN ◢", PLAY_REVERSE: "◀", PLAY_FORWARD: "▶", STOP: "■" };
const SPOKEN = { SHIFT_UP: "Shift Up ◤", SHIFT_DOWN: "Shift Down ◢", PLAY_REVERSE: "Play reverse ◀",
  PLAY_FORWARD: "Play forward ▶", STOP: "Stop ■", H_LITE: "H/Lite" };
const WHEEL_IDS = {
  shadow: ["SplitToningShadowHue", "SplitToningShadowSaturation"],
  midtone: ["ColorGradeMidtoneHue", "ColorGradeMidtoneSat"],
  highlight: ["SplitToningHighlightHue", "SplitToningHighlightSaturation"],
  global: ["ColorGradeGlobalHue", "ColorGradeGlobalSat"],
};

// Key positions follow the diagram in Blackmagic's manual, in 1180ths of the width.
const KEYS = (() => {
  const k = {}, rows = [146, 202, 258, 314, 370, 440, 496];
  const col = (names, xs) => names.forEach((n, i) => { k[n] = [xs[i % 2], rows[i >> 1]]; });
  col(["AUTO_COLOR", "OFFSET", "COPY", "PASTE", "UNDO", "REDO", "DELETE", "RESET", "BYPASS", "DISABLE",
    "USER", "LOOP", "SHIFT_UP", "SHIFT_DOWN"], [50, 122]);
  col(["PREV_STILL", "NEXT_STILL", "PREV_KEYFRM", "NEXT_KEYFRM", "PREV_NODE", "NEXT_NODE", "PREV_FRAME",
    "NEXT_FRAME", "PREV_CLIP", "NEXT_CLIP", "PLAY_REVERSE", "PLAY_FORWARD"], [1058, 1130]);
  k.STOP = [1094, 496];
  const line = (names, x, y) => names.forEach((n, i) => { k[n] = [x + 72 * i, y]; });
  line(["PLAY_STILL", "WIPE_STILL", "GRAB_STILL"], 246, 146);
  line(["H_LITE", "VIEWER", "CURSOR", "SELECT"], 482, 146);
  line(["ADD_NODE", "ADD_WINDOW", "ADD_KEYFRM"], 790, 146);
  line(["RESET_LIFT", "RESET_GAMMA", "RESET_GAIN"], 518, 202);
  return k;
})();
const KNOB_X = [50, 137, 224, 311, 459, 546, 633, 720, 869, 956, 1043, 1130];
const BALL_X = [312, 590, 868];

let S = null, catalog = null, params = {}, actions = {}, wheels = {};
let layerId = "base", selected = null, search = "";
let past = [], future = [], saving = Promise.resolve();
const els = {}, turns = {};

// Labels that would not fit on a key; the inspector and tooltips show the full ones.
const SHORT = { copy_settings: "Copy settings", paste_settings: "Paste settings", reset_all: "Reset all", auto_wb: "Auto WB",
  virtual_copy: "Virtual copy", snapshot: "Snapshot", before_after_split: "Before | after", before_after_vertical: "Before / after ↕",
  toggle_grading: "Grading on/off", toggle_mixer: "Mixer on/off", toggle_curve: "Curve on/off", toggle_lens: "Lens on/off",
  toggle_masks: "Masks on/off", mask_overlay: "Mask overlay", mask_invert: "Invert mask", reset_masks: "Remove masks",
  reset_healing: "Remove healing", edit_in_photoshop: "Edit in Ps", rating_up: "Rating +", rating_down: "Rating −",
  mask_linear: "Linear mask", mask_radial: "Radial mask", mask_background: "Backgr. mask", mask_luminance: "Lum. mask",
  mask_subject: "Subject mask", mask_sky: "Sky mask", mask_people: "People mask", mask_brush: "Brush mask", mask_color: "Color mask" };

// ---- helpers ---------------------------------------------------------------------
function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.flat().filter(x => x != null && x !== false));
  return e;
}
const pressed = (on, props) => ({ ...props, type: "button", "aria-pressed": String(!!on) });
const clone = x => JSON.parse(JSON.stringify(x));
const isPush = c => c.endsWith("_PUSH");
const kindOf = c => KNOBS.includes(c) || c.endsWith("_RING") ? "turn" : c.endsWith("_BALL") ? "ball" : "key";
const words = c => c.toLowerCase().replace(/_/g, " ").replace(/^./, m => m.toUpperCase());
function title(c) {
  if (SPOKEN[c]) return SPOKEN[c];
  if (isPush(c)) return title(c.slice(0, -5)) + ", pushed";
  if (KNOBS.includes(c)) return words(c) + " knob";
  if (c.endsWith("_BALL")) return words(c.slice(0, -5)) + " trackball";
  return words(c.replace("KEYFRM", "KEYFRAME"));
}
const layers = () => S.layout.layers;
const layer = id => layers().find(l => l.id === id);
const own = (c, id = layerId) => layer(id).controls[c];
const effective = c => own(c) || own(c, "base") || { type: "none" };

function describe(b, c) {
  switch (b.type) {
    case "param": return params[b.param];
    case "wheel": return wheels[b.wheel];
    case "xy": return params[b.x] + " / " + params[b.y];
    case "action": return actions[b.action];
    case "reset": return "Reset " + (b.params.length === 1 ? params[b.params[0]].toLowerCase() : resetName(b.params));
    case "reset_knob": return "Reset " + (() => { const k = effective(c.slice(0, -5)); return k.type === "param" ? params[k.param].toLowerCase() : "knob"; })();
    case "step": return params[b.param] + (b.amount < 0 ? " −" : " +");
    case "preset": return b.preset;
    case "layer": return (layer(b.layer) || {}).name || "Layer";
    default: return "—";
  }
}
function resetName(ps) {
  const w = Object.entries(WHEEL_IDS).find(([, ids]) => ps.includes(ids[0]));
  return w ? w[0] + "s".repeat(w[0] !== "global") : ps.length + " sliders";
}

function banner(text) { const b = $("#banner"); b.textContent = text || ""; b.hidden = !text; }
async function api(path, body) {
  const r = await fetch("/api/" + path, body === undefined ? {} :
    { method: "POST", headers: { "X-Micro-Panel": "1" }, body: JSON.stringify(body) });
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || "Request failed");
  return data;
}
const attempt = f => async (...a) => { try { banner(); return await f(...a); } catch (e) { banner(e.message); } };

// ---- editing ---------------------------------------------------------------------
function edit(change) {
  const before = clone(S.layout);
  change(S.layout);
  if (JSON.stringify(before) === JSON.stringify(S.layout)) return;
  past.push(before); if (past.length > 100) past.shift();
  future = [];
  save(); draw();
}
let saveTimer = 0;
function save() {
  const id = S.settings.active_layout, layout = clone(S.layout);
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    saveTimer = 0;
    saving = saving.then(attempt(() => api("layout", { id, layout })));
  }, 150);
  pendingSave = () => { if (saveTimer) { clearTimeout(saveTimer); saveTimer = 0; saving = saving.then(attempt(() => api("layout", { id, layout }))); } return saving; };
}
let pendingSave = () => saving;
function travel(from, to) {
  if (!from.length) return;
  to.push(clone(S.layout));
  S.layout = from.pop();
  if (!layer(layerId)) layerId = "base";
  save(); draw();
}
const bind = (c, b) => edit(() => { if (b) layer(layerId).controls[c] = b; else delete layer(layerId).controls[c]; });
const patch = (c, changes) => bind(c, { ...effective(c), ...changes });

// ---- panel ------------------------------------------------------------------------
function build() {
  const root = $("#panel");
  const add = (c, cls, x, y, ...kids) => {
    const e = h("button", { type: "button", className: "c " + cls }, kids);
    e.style.left = x / 11.8 + "%"; e.style.top = y / 5.35 + "%";
    if (c) { e.dataset.c = c; els[c] = e; }
    root.append(e); return e;
  };
  KNOBS.forEach((k, i) => {
    add(k, "knob", KNOB_X[i], 12.5, h("small", {}, k.replace("_", " ")), h("b"));
    add(k + "_PUSH", "push", KNOB_X[i], 34.5);
  });
  SIDES.forEach((s, i) => {
    add(s + "_RING", "ring", BALL_X[i], 382, h("i"));
    const well = h("div", { className: "c well" });
    well.style.left = BALL_X[i] / 11.8 + "%"; well.style.top = 382 / 5.35 + "%";
    root.append(well);
    add(s + "_BALL", "ball", BALL_X[i], 382, h("b"), h("span", { className: "pt", hidden: true })).well = well;
  });
  for (const [k, [x, y]] of Object.entries(KEYS))
    add(k, "key" + (k === "STOP" ? " wide" : ""), x, y, h("small", {}, LEGEND[k] || k.replace(/_/g, " ")), h("b"));
  root.addEventListener("click", e => { const c = e.target.closest("[data-c]"); if (c && !trying()) select(c.dataset.c); });
  mouseOperation(root);
}

function drawPanel() {
  for (const [c, e] of Object.entries(els)) {
    const mine = own(c), b = effective(c), text = describe(b, c);
    e.classList.toggle("sel", c === selected);
    e.classList.toggle("inherit", !mine && layerId !== "base");
    e.classList.toggle("empty", b.type === "none");
    e.classList.toggle("layer", b.type === "layer");
    e.classList.toggle("lit", b.type === "layer" && b.layer !== "base" && S.active_layers.includes(b.layer));
    const t = $("b, i", e); if (t) t.textContent = SHORT[b.action] || text;
    e.title = title(c) + ": " + (b.type === "none" ? "not assigned" : text);
    e.setAttribute("aria-label", e.title);
    if (c.endsWith("_BALL")) {
      e.well.classList.toggle("hue", b.type === "wheel");
      const pt = $(".pt", e), ids = b.type === "wheel" && WHEEL_IDS[b.wheel];
      const hue = ids && S.values[ids[0]], sat = ids && S.values[ids[1]];
      pt.hidden = hue === undefined || sat === undefined || !ids;
      if (!pt.hidden) {
        const a = hue * Math.PI / 180, r = 62 * sat / 100;   // rim of the hue ring
        pt.style.left = 50 + r * Math.cos(a) + "%"; pt.style.top = 50 - r * Math.sin(a) + "%";
      }
    }
  }
}
function drawLayers() {
  $("#layers").replaceChildren(
    ...layers().map(l => h("button", pressed(l.id === layerId, {
      className: S.active_layers.includes(l.id) && l.id !== "base" ? "live" : "",
      title: l.id === "base" ? "Always active" : "What controls do while this layer is on",
      onclick: () => { layerId = l.id; selected = null; draw(); },
    }), l.name)),
    h("button", { type: "button", onclick: addLayer }, "+ Add layer"));
}
function drawStatus() {
  const p = $("#st-panel"), l = $("#st-lr"), lr = S.lightroom;
  const { battery, charging } = S.panel, low = battery != null && battery <= 20 && !charging;
  p.className = "dot " + (!S.panel.connected ? "bad" : low ? "low" : "on");
  p.textContent = "Panel: " + (S.panel.connected ? "connected" + (battery >= 100 ? ", fully charged" : battery != null ? `, battery ${battery}%${charging ? ", charging" : low ? ". Charge it soon" : ""}` : "") : S.panel.message)
    + (S.paused ? ". Paused while Resolve is in front." : "");
  l.className = "dot " + (lr.connected ? "on" : "bad");
  l.textContent = "Lightroom: " + (!lr.connected ? "not connected. Open Lightroom Classic with the plug-in enabled."
    : lr.module && lr.module !== "develop" ? `connected, ${lr.module} module. Sliders work in Develop.` : "connected")
    + (lr.error ? ` Last error: ${lr.error}` : "");
}
function draw() {
  $("#undo").disabled = !past.length; $("#redo").disabled = !future.length;
  $("#layouts").replaceChildren(...S.layouts.map(l => h("option", { value: l.id, selected: l.id === S.settings.active_layout },
    l.id === S.settings.active_layout ? S.layout.name : l.name)));
  drawLayers(); drawPanel(); drawStatus(); drawInspector();
}
function select(c) { if (c === selected) return; selected = c; search = ""; drawPanel(); drawInspector(); }

// ---- inspector ----------------------------------------------------------------------
function picker(groups, isOn, choose, label) {
  const list = h("div", { className: "list", role: "group", "aria-label": label });
  const fill = () => {
    const q = search.trim().toLowerCase().split(/\s+/);
    const out = groups.map(([name, items]) => {
      const hit = items.filter(i => q.every(w => (name + " " + i.label).toLowerCase().includes(w)));
      return hit.length ? [h("h3", {}, name), ...hit.map(i => h("button", pressed(isOn(i.id), { onclick: () => choose(i.id) }), i.label))] : [];
    }).flat();
    list.replaceChildren(...(out.length ? out : [h("p", {}, `Nothing matches “${search}”.`)]));
  };
  fill();
  const box = h("input", { type: "search", placeholder: "Search", value: search, "aria-label": "Search " + label, oninput: e => { search = e.target.value; fill(); } });
  queueMicrotask(() => { const on = $("[aria-pressed=true]", list); if (on) list.scrollTop = on.offsetTop - list.offsetTop - 90; });
  return [box, list];
}
const paramGroups = () => catalog.params.map(g => [g.name, g.params]);
function slider(label, value, min, max, step, apply, unit = "×") {
  const range = h("input", { type: "range", min, max, step, value, "aria-label": label }), num = h("input", { type: "number", min, max, step, value, "aria-label": label + " value" });
  range.oninput = () => { num.value = range.value; };
  range.onchange = () => apply(+range.value);
  num.onchange = () => { const v = Math.min(+max, Math.max(+min, +num.value || +min)); apply(v); };
  return h("div", { className: "field" }, h("span", {}, label), h("div", { className: "row" }, range, num, unit));
}
const check = (label, on, apply) => h("label", {}, h("input", { type: "checkbox", checked: !!on, onchange: e => apply(e.target.checked) }), " " + label);
const seg = (items, on, choose) => h("div", { className: "seg" }, items.map(([id, l]) => h("button", pressed(id === on, { onclick: () => choose(id) }), l)));

const TYPES = {
  turn: [["param", "Slider"], ["none", "Nothing"]],
  ball: [["wheel", "Color wheel"], ["xy", "Two sliders"], ["none", "Nothing"]],
  key: [["action", "Command"], ["reset", "Reset"], ["step", "Nudge slider"], ["preset", "Preset"], ["layer", "Layer"], ["none", "Nothing"]],
};
function starter(type, c) {
  return {
    param: { type, param: "Exposure" }, wheel: { type, wheel: "shadow" }, xy: { type, x: "Temperature", y: "Tint" },
    action: { type, action: "undo" }, reset: { type, params: ["Exposure"] }, reset_knob: { type },
    step: { type, param: "Exposure", amount: 0.05 }, preset: { type, preset: "Preset name" },
    layer: { type, layer: (layers()[1] || layers()[0]).id, mode: "hold" }, none: { type },
  }[type];
}
let axis = "x";
function drawInspector() {
  const box = $("#inspector"), scroll = $(".list", box)?.scrollTop;
  box.replaceChildren(...(selected ? controlForm(selected) : layerForm()));
  const list = $(".list", box);
  if (list && scroll && box.dataset.c === selected) queueMicrotask(() => { list.scrollTop = scroll; });
  box.dataset.c = selected || "";
}
function controlForm(c) {
  const b = effective(c), mine = own(c), kind = kindOf(c), out = [h("div", {}, h("h2", {}, title(c)), h("p", {}, "Layer: " + layer(layerId).name))];
  if (KNOBS.includes(c) || isPush(c)) out.push(seg([[c.replace(/_PUSH$/, ""), "Turning"], [c.replace(/_PUSH$/, "") + "_PUSH", "Pushing"]], c, select));
  if (!mine && layerId !== "base") {
    out.push(h("p", {}, `Same as Base: ${describe(b, c)}.`),
      h("button", { type: "button", className: "main", onclick: () => bind(c, clone(b)) }, "Change it on this layer"));
    return out;
  }
  if (layerId !== "base") out.push(h("button", { type: "button", className: "link", onclick: () => bind(c, null) }, "Use the Base assignment again"));
  const types = isPush(c) ? [["reset_knob", "Reset this knob"], ...TYPES.key] : TYPES[kind];
  out.push(seg(types, b.type, t => { if (t !== b.type) { search = ""; bind(c, starter(t, c)); } }));

  if (b.type === "param") out.push(...picker(paramGroups(), id => id === b.param, id => patch(c, { param: id }), "sliders"),
    slider("Speed", b.speed ?? 1, 0.1, 5, 0.1, v => patch(c, { speed: v })), check("Reverse direction", b.invert, v => patch(c, { invert: v })));
  if (b.type === "wheel") out.push(seg(catalog.wheels.map(w => [w.id, w.label]), b.wheel, w => patch(c, { wheel: w })),
    h("p", { className: "note" }, "Direction sets the hue, distance from the middle sets the saturation."),
    slider("Speed", b.speed ?? 1, 0.1, 5, 0.1, v => patch(c, { speed: v })));
  if (b.type === "xy") out.push(seg([["x", "Left and right: " + params[b.x]], ["y", "Up and down: " + params[b.y]]], axis, a => { axis = a; drawInspector(); }),
    ...picker(paramGroups(), id => id === b[axis], id => patch(c, { [axis]: id }), "sliders"),
    slider("Speed", b.speed ?? 1, 0.1, 5, 0.1, v => patch(c, { speed: v })));
  if (b.type === "action") out.push(...picker(catalog.actions.map(g => [g.name, g.actions]), id => id === b.action, id => patch(c, { action: id }), "commands"));
  if (b.type === "reset") out.push(h("p", {}, "Choose every slider this key should reset."),
    ...picker(paramGroups(), id => b.params.includes(id), id => {
      const next = b.params.includes(id) ? b.params.filter(p => p !== id) : [...b.params, id];
      if (!next.length) return banner("A reset key needs at least one slider.");
      if (next.length > 16) return banner("A reset key can hold up to 16 sliders.");
      banner(); patch(c, { params: next });
    }, "sliders"));
  if (b.type === "reset_knob") out.push(h("p", {}, "Resets whatever the knob controls on the current layer."));
  if (b.type === "step") out.push(...picker(paramGroups(), id => id === b.param, id => patch(c, { param: id }), "sliders"),
    slider("Change per press", Math.round(b.amount * 1000) / 10, -50, 50, 0.5, v => patch(c, { amount: v / 100 }), "% of range"));
  if (b.type === "preset") out.push(h("label", { className: "field" }, h("span", {}, "Develop preset, exactly as named in Lightroom"),
    h("input", { type: "text", maxLength: 200, value: b.preset, onchange: e => e.target.value.trim() && patch(c, { preset: e.target.value.trim() }) })));
  if (b.type === "layer") out.push(seg(layers().map(l => [l.id, l.name]), b.layer, l => patch(c, { layer: l })),
    seg([["hold", "While held"], ["toggle", "Press on, press off"]], b.mode, m => patch(c, { mode: m })));
  return out;
}
function layerForm() {
  const l = layer(layerId), base = l.id === "base";
  const out = [h("div", {}, h("h2", {}, l.name), h("p", {}, base ? "Select a control on the panel to change what it does." :
    "Select a control to give it a different job while this layer is on. Dimmed controls work as in Base."))];
  if (base) return out;
  const n = Object.keys(l.controls).length, opens = layers().flatMap(x => Object.entries(x.controls)
    .filter(([, b]) => b.type === "layer" && b.layer === l.id).map(([c]) => title(c)));
  out.push(h("p", {}, opens.length ? "Turned on by " + [...new Set(opens)].join(", ") + "." : "No key turns this layer on yet. Select a key in Base and choose Layer."),
    h("label", { className: "field" }, h("span", {}, "Name"), h("input", { type: "text", maxLength: 40, value: l.name, onchange: e => e.target.value.trim() && edit(() => { l.name = e.target.value.trim(); }) })),
    slider("Speed of all knobs, rings and balls", l.speed ?? 1, 0.05, 3, 0.05, v => edit(() => { l.speed = v; })),
    h("button", { type: "button", className: "danger", onclick: () => edit(lay => {
      lay.layers = lay.layers.filter(x => x !== l);
      for (const x of lay.layers) for (const [c, b] of Object.entries(x.controls)) if (b.type === "layer" && b.layer === l.id) x.controls[c] = { type: "none" };
      layerId = "base";
    }) }, `Delete layer (${n} assignments)`));
  return out;
}
function addLayer() {
  let n = 1; while (layer("layer_" + n)) n++;
  edit(lay => { lay.layers.push({ id: "layer_" + n, name: "Layer " + n, speed: 1, controls: {} }); layerId = "layer_" + n; selected = null; });
}

// ---- operating the panel with the mouse ---------------------------------------------
const trying = () => $("#try").checked;
const input = body => api("input", body).catch(e => banner(e.message));
function mouseOperation(root) {
  root.addEventListener("wheel", e => {
    const c = e.target.closest("[data-c]")?.dataset.c.replace(/_PUSH$/, "").replace(/_BALL$/, "_RING");
    if (!trying() || !c || kindOf(c) !== "turn") return;
    e.preventDefault();
    input({ control: c, delta: Math.round(-e.deltaY * 90) });
  }, { passive: false });
  let ball = null, key = null;
  root.addEventListener("pointerdown", e => {
    const c = e.target.closest("[data-c]")?.dataset.c;
    if (!trying() || !c || e.button) return;
    if (kindOf(c) === "ball") { ball = { c, x: e.clientX, y: e.clientY }; root.setPointerCapture(e.pointerId); }
    else if (kindOf(c) === "key") { key = c; input({ control: c, pressed: true }); }
  });
  root.addEventListener("pointermove", e => {
    if (!ball) return;
    input({ control: ball.c, dx: Math.round((e.clientX - ball.x) * 30000), dy: Math.round((ball.y - e.clientY) * 30000) });
    ball.x = e.clientX; ball.y = e.clientY;
  });
  const up = () => { if (key) input({ control: key, pressed: false }); ball = key = null; };
  addEventListener("pointerup", up); addEventListener("pointercancel", up); addEventListener("blur", up);
}

// ---- live events ------------------------------------------------------------------------
const typing = () => { const a = document.activeElement; return $("dialog[open]") || (a && a.matches("input[type=text],input[type=search],input[type=number]")); };
function touched(c) {
  const e = els[c]; if (!e) return;
  e.classList.add("touch"); clearTimeout(e.t); e.t = setTimeout(() => e.classList.remove("touch"), 180);
  if ($("#follow").checked && !typing() && effective(c).type !== "layer") select(c);
}
function listen() {
  const es = new EventSource("/api/events");
  const on = (k, f) => es.addEventListener(k, e => f(JSON.parse(e.data)));
  es.onopen = async () => { try { if (!saveTimer) { await saving; S = await api("state"); if (!layer(layerId)) layerId = "base"; warn(); draw(); } } catch { /* retried on next open */ } };
  es.onerror = () => banner("The panel bridge is not running. Start it from Lightroom: File > Plug-in Extras > Start panel bridge.");
  on("panel", d => { S.panel = d; drawStatus(); });
  on("lightroom", d => { S.lightroom = d; if (!d.connected) S.values = {}; drawStatus(); drawPanel(); });
  on("paused", d => { S.paused = d; drawStatus(); });
  on("values", d => { Object.assign(S.values, d); drawPanel(); });
  on("layers", d => {
    S.active_layers = d;
    if ($("#follow").checked && !typing() && layer(d[0])) layerId = d[0];
    drawLayers(); drawPanel(); if (!typing()) drawInspector();
  });
  on("motion", d => {
    for (const [c, v] of Object.entries(d)) {
      if (!Array.isArray(v) && els[c]) { turns[c] = (turns[c] || 0) + v / 1000; els[c].style.setProperty("--turn", turns[c] + "deg"); }
    }
    const top = Object.entries(d).sort((a, b) => size(b[1]) - size(a[1]))[0]; touched(top[0]);
  });
  on("key", d => { if (d.pressed) { if (ledFound) ledFound(d.control); else touched(d.control); } });
}
const size = v => Array.isArray(v) ? Math.abs(v[0]) + Math.abs(v[1]) : Math.abs(v);
function warn() { banner(S.warnings.length ? S.warnings.join(" ") : ""); }

// ---- dialogs -------------------------------------------------------------------------------
function ask(heading, value, ok, danger) {
  return new Promise(done => {
    const d = $("#ask"), text = value === null ? null : h("input", { type: "text", value, maxLength: 60, required: true, "aria-label": heading });
    $("form", d).replaceChildren(h("h2", {}, heading), ...(text ? [text] : []), h("div", { className: "end" },
      h("button", { value: "", formNoValidate: true }, "Cancel"), h("button", { value: "ok", className: danger ? "danger" : "main" }, ok)));
    const finish = yes => { if (d.open) d.close(); done(yes ? (text ? text.value.trim() || null : true) : null); };
    $("form", d).onsubmit = e => { e.preventDefault(); finish(e.submitter && e.submitter.value === "ok"); };
    d.oncancel = () => finish(false);
    // Enter in the text box must confirm, not hit the first (Cancel) button.
    if (text) text.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); if (text.value.trim()) finish(true); } };
    d.showModal(); if (text) text.select();
  });
}
function adopt(state) { S = state; past = []; future = []; layerId = "base"; selected = null; draw(); }
const MENU = {
  async rename() { const n = await ask("Rename layout", S.layout.name, "Rename"); if (n) edit(l => { l.name = n; }); },
  async duplicate() { await pendingSave(); adopt(await api("layout/add", { layout: { ...S.layout, name: (S.layout.name + " copy").slice(0, 60) } })); },
  async factory() { await pendingSave(); adopt(await api("layout/add", { layout: await api("factory") })); },
  async import() { $("#file").value = ""; $("#file").click(); },
  async export() {
    const a = h("a", { href: URL.createObjectURL(new Blob([JSON.stringify(S.layout, null, 2)], { type: "application/json" })), download: S.layout.name.replace(/[^\w -]+/g, "_") + ".json" });
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  },
  async delete() {
    if (S.layouts.length < 2) throw new Error("This is the only layout. Add another one before deleting it.");
    if (await ask(`Delete “${S.layout.name}”? This cannot be undone.`, null, "Delete layout", true)) { await pendingSave(); adopt(await api("layout/delete", { id: S.settings.active_layout })); }
  },
};

let ledFound = null;
function openSettings() {
  const d = $("#settings"), set = attempt(async (k, v) => { S.settings = (await api("settings", { [k]: v })).settings; });
  const num = (k, label, min, max, step, unit) => slider(label, S.settings[k], min, max, step, v => set(k, v), unit);
  const flag = (k, label) => check(label, S.settings[k], v => set(k, v));
  let bit = null;
  const out = h("output", {}, "Off"), say = h("p", { className: "note", "aria-live": "polite" });
  const names = () => { const m = Object.entries(S.settings.leds); say.textContent = "Known: " + (m.map(([c, b]) => `${title(c)} (${b + 1})`).join(", ") || "none") + "."; };
  const show = attempt(async b => {
    bit = b; out.textContent = b === null ? "Off" : `LED ${b + 1}`;
    ledFound = b === null ? null : attempt(async c => {
      const leds = Object.fromEntries(Object.entries(S.settings.leds).filter(([k, v]) => v !== bit && k !== c));
      await set("leds", { ...leds, [c]: bit }); names(); await show((bit + 1) % 48);
    });
    await api("led", { bit: b });
  });
  $("form", d).replaceChildren(h("h2", {}, "Settings"),
    num("knob_speed", "Knob speed", 0.1, 5, 0.1), num("ring_speed", "Ring speed", 0.1, 5, 0.1), num("ball_speed", "Trackball speed", 0.1, 5, 0.1),
    num("brightness", "Key brightness", 0, 255, 5, ""),
    flag("ball_invert_x", "Reverse trackballs left and right"), flag("ball_invert_y", "Reverse trackballs up and down"), flag("ball_swap_xy", "Swap trackball axes"),
    flag("reveal_panels", "Scroll Lightroom to the panel being adjusted"), flag("bezel_on_layer", "Show the layer name in Lightroom when it changes"),
    flag("pause_for_resolve", "Ignore the panel while DaVinci Resolve is in front"), flag("release_when_idle", "Release the panel when Lightroom and this page are closed"),
    h("h3", {}, "Indicator lights"),
    h("p", {}, "Keys that turn on a layer can light up. Step through the lights, and when one comes on, press that key on the panel."),
    h("div", { className: "led" }, h("button", { type: "button", onclick: () => show(bit === null ? 0 : (bit + 47) % 48) }, "Previous"), out,
      h("button", { type: "button", onclick: () => show(bit === null ? 0 : (bit + 1) % 48) }, "Next"), h("button", { type: "button", onclick: () => show(null) }, "Turn off")), say,
    h("div", { className: "end" }, h("button", { type: "button", onclick: attempt(async () => { await pendingSave(); await api("quit", {}); d.close(); }) }, "Stop the bridge"), h("button", { className: "main" }, "Done")));
  names();
  d.onclose = () => { if (bit !== null) show(null); };
  d.showModal();
}

// ---- start ----------------------------------------------------------------------------------
$("#layouts").onchange = attempt(async e => { const id = e.target.value; await pendingSave(); adopt(await api("settings", { active_layout: id })); });
$("#menu").onclick = e => { const k = e.target.dataset.do; if (k) { $("#menu").open = false; attempt(MENU[k])(); } };
addEventListener("click", e => { if (!e.target.closest("#menu")) $("#menu").open = false; });
$("#file").onchange = attempt(async e => {
  const f = e.target.files[0]; if (!f) return;
  let layout; try { layout = JSON.parse(await f.text()); } catch { throw new Error(`${f.name} is not a layout file.`); }
  await pendingSave(); adopt(await api("layout/add", { layout }));
});
$("#settings-open").onclick = openSettings;
$("#undo").onclick = () => travel(past, future);
$("#redo").onclick = () => travel(future, past);
$("#try").onchange = () => $("#panel").classList.toggle("trying", trying());
addEventListener("keydown", e => {
  if (typing()) return;
  const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
  if (mod && k === "z") { e.preventDefault(); e.shiftKey ? travel(future, past) : travel(past, future); }
  else if (mod && k === "y") { e.preventDefault(); travel(future, past); }
  else if (k === "escape" && selected) { selected = null; draw(); }
});
(async () => {
  try {
    [catalog, S] = await Promise.all([api("catalog"), api("state")]);
    for (const g of catalog.params) for (const p of g.params) params[p.id] = p.label;
    for (const g of catalog.actions) for (const a of g.actions) actions[a.id] = a.label;
    for (const w of catalog.wheels) wheels[w.id] = w.label;
    build(); warn(); draw(); listen();
  } catch (e) { banner("Could not load the layout: " + e.message); }
})();
