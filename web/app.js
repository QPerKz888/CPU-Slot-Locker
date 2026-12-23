/* 插槽控制器 前端 —— GSAP 驱动 · i18n（zh/en/ru） */
"use strict";

const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));

const ACCENTS = ["var(--cyan)", "var(--violet)", "var(--gold)"];

let state = null;
let lastLogId = 0;
let failCount = 0;
let cardStructKey = "";
let socketStructKey = "";
const pinnedFx = {};   // cpu -> tween，防止叠加

/* 语言切换后：全部动态区域强制重绘 */
function repaintAll() {
  cardStructKey = "";      // 卡片重建（含"持续锁定"等文案）
  socketStructKey = "";    // 插槽头重建
  lastLogId = 0;           // 事件流全量重渲染（翻译历史条目）
  $("#log").removeAttribute("data-init");
  if (state) render(state);
}

async function post(url, body) {
  try {
    await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
  } catch (e) { /* 轮询会反映失败 */ }
}

/* ---------------- 引擎卡片 ---------------- */

function cardHTML(eng, idx) {
  return `
  <div class="card" id="card-${eng.id}" data-id="${eng.id}"
       style="--accent:${ACCENTS[idx % 3]}">
    <div class="card-top">
      <div class="eng-name">${esc(engLabel(eng.label))}<span class="exe">${esc(eng.exe.join(" / "))}</span></div>
      <button class="dualchip" data-role="flat" hidden></button>
      <button class="dualchip" data-role="flatdual" hidden></button>
      <button class="dualchip" data-role="dual" hidden></button>
      <div class="pill" data-role="pill"></div>
    </div>
    <div class="pids" data-role="pids"></div>
    <div class="gpuhint" data-role="gpu" hidden></div>
    <div class="seg" data-role="seg">
      <div class="seg-ind"></div>
      <button data-cpu="0">CPU 0</button>
      <button data-cpu="1">CPU 1</button>
    </div>
    <div class="card-foot">
      <span class="threads" data-role="threads"></span>
      <label class="mini"><input type="checkbox" class="eng-apply" data-role="apply" checked>${esc(I18n.t("card_lock"))}</label>
      <button class="ghost" data-role="applynow">${esc(I18n.t("apply_now"))}</button>
    </div>
  </div>`;
}

function buildCards(engines) {
  const lane = $("#lane");
  $$(".card", lane).forEach((c) => c.remove());
  const swap = $(".swap-wrap");
  engines.forEach((eng, idx) => {
    const wrap = document.createElement("div");
    wrap.innerHTML = cardHTML(eng, idx);
    const card = wrap.firstElementChild;
    lane.insertBefore(card, swap);
    wireCard(card, eng);
    gsap.from(card, { y: 26, opacity: 0, duration: .6, ease: "power3.out" });
  });
  gsap.from(".swap-wrap", { scale: 0, duration: .7, delay: .15, ease: "elastic.out(1,.55)" });
}

function wireCard(card, eng) {
  $$("[data-role=seg] button", card).forEach((btn) => {
    btn.addEventListener("click", () => {
      const cpu = +btn.dataset.cpu;
      if (state && getEng(state, eng.id)?.cpu === cpu) return;
      gsap.fromTo(btn, { scale: .9 }, { scale: 1, duration: .35, ease: "back.out(3)" });
      post("/api/assign", { id: eng.id, cpu });
      refreshSoon();
    });
  });
  $("[data-role=applynow]", card).addEventListener("click", (e) => {
    gsap.fromTo(e.currentTarget, { scale: .92 }, { scale: 1, duration: .3, ease: "back.out(3)" });
    post("/api/apply", { id: eng.id });
    refreshSoon();
  });
  $("[data-role=apply]", card).addEventListener("change", (e) => {
    post("/api/engine", { id: eng.id, apply: e.currentTarget.checked });
    refreshSoon();
  });
  $("[data-role=dual]", card).addEventListener("click", (e) => {
    gsap.fromTo(e.currentTarget, { scale: .9 }, { scale: 1, duration: .35, ease: "back.out(3)" });
    const cur = state && getEng(state, eng.id);
    post("/api/mode", { id: eng.id, mode: cur && cur.mode === "dual" ? "single" : "dual" });
    refreshSoon();
  });
  $("[data-role=flat]", card).addEventListener("click", (e) => {
    gsap.fromTo(e.currentTarget, { scale: .9 }, { scale: 1, duration: .35, ease: "back.out(3)" });
    const cur = state && getEng(state, eng.id);
    post("/api/mode", { id: eng.id, mode: cur && cur.mode === "flat" ? "single" : "flat" });
    refreshSoon();
  });
  $("[data-role=flatdual]", card).addEventListener("click", (e) => {
    gsap.fromTo(e.currentTarget, { scale: .9 }, { scale: 1, duration: .35, ease: "back.out(3)" });
    const cur = state && getEng(state, eng.id);
    post("/api/mode", { id: eng.id, mode: cur && cur.mode === "flatdual" ? "single" : "flatdual" });
    refreshSoon();
  });
  // GPU 建议“采纳”按钮：chip 内容随检测重建，用事件委托挂一次即可
  card.addEventListener("click", (e) => {
    const b = e.target.closest("[data-role=gpuadopt]");
    if (!b) return;
    post("/api/assign", { id: eng.id, cpu: +b.dataset.cpu });
    refreshSoon();
  });
}

function updateCard(card, eng, prevEng) {
  const dual = eng.mode === "dual";
  const flat = eng.mode === "flat";
  const flatdual = eng.mode === "flatdual";
  const cross = dual || flatdual;
  const cpuAll = state.sockets.map((s) => s.cpu).join("+");
  // 状态胶囊
  const pill = $("[data-role=pill]", card);
  let ptext = I18n.t("st_" + eng.status);
  if (eng.status === "pinned")
    ptext += " " + (dual ? I18n.t("cpu_all")
      : flatdual ? I18n.t("cpu_all") + "·" + I18n.t("mode_flat2")
      : "CPU" + eng.cpu + (flat ? "·" + I18n.t("mode_flat") : ""));
  if (pill.textContent !== ptext) {
    pill.textContent = ptext;
    gsap.fromTo(pill, { scale: .82, opacity: .4 }, { scale: 1, opacity: 1, duration: .35, ease: "back.out(3)" });
  }
  pill.className = "pill " + eng.status + (cross || flat ? " dual" : "");
  card.classList.toggle("pinned", eng.status === "pinned");
  card.classList.toggle("error", eng.status === "error");
  card.classList.toggle("dual", cross || flat);

  // 模式芯片（互斥由服务端 mode 单值保证）
  const dc = $("[data-role=dual]", card);
  dc.hidden = state.sockets.length < 2;
  dc.textContent = I18n.t("mode_all");
  dc.title = I18n.t("mode_all_title");
  dc.classList.toggle("on", dual);
  const fc = $("[data-role=flat]", card);
  fc.hidden = false;
  fc.textContent = I18n.t("mode_flat");
  fc.title = I18n.t("mode_flat_title");
  fc.classList.toggle("on", flat);
  const fd = $("[data-role=flatdual]", card);
  fd.hidden = state.sockets.length < 2;
  fd.textContent = I18n.t("mode_flat2");
  fd.title = I18n.t("mode_flat2_title");
  fd.classList.toggle("on", flatdual);

  // 分段选择器滑动（跨侧模式变暗：线程不在单侧；单侧平铺仍亮在本侧）
  const seg = $("[data-role=seg]", card);
  const ind = $(".seg-ind", seg);
  seg.classList.toggle("dim", cross);
  const shift = eng.cpu * (seg.clientWidth / 2 - 4);
  gsap.to(ind, { x: shift, duration: .5, ease: "power3.inOut" });
  $$("button", seg).forEach((b) => b.classList.toggle("on", +b.dataset.cpu === eng.cpu));
  // 新分配的一次弹性提示
  if (prevEng && prevEng.cpu !== eng.cpu) {
    gsap.fromTo(seg, { y: -4 }, { y: 0, duration: .45, ease: "bounce.out" });
  }

  // pid 芯片
  const pids = $("[data-role=pids]", card);
  const sig = eng.pids.map((p) => `${p.pid}:${p.status}:${p.ok}/${p.total}:${p.drift}:${p.proc_group}:${p.pmode}`).join("|");
  if (pids.dataset.sig !== sig) {
    pids.dataset.sig = sig;
    pids.innerHTML = eng.pids.map((p) => {
      const cls = p.status === "error" ? " err" : "";
      const mchar = p.pmode === "D" ? "d"
        : p.pmode === "F" ? "f"
        : (p.proc_group == null ? "t" : "p");
      const mode = p.status === "pinned"
        ? " ·" + I18n.t("mode_badge_" + mchar) : "";
      const extra = p.status === "watching" ? I18n.t("pending") :
        p.drift ? `↻${p.drift}` : `${p.ok}/${p.total}${mode}`;
      const tip = I18n.t("mode_" + mchar + "_title");
      return `<span class="pidchip${cls}" title="${esc(tip)}">pid <b>${p.pid}</b> · ${extra}</span>`;
    }).join("") || `<span class="pidchip" style="opacity:.45">${esc(I18n.t("no_pid"))}</span>`;
    gsap.from($$(".pidchip", pids), { opacity: 0, y: 6, duration: .3, stagger: .06 });
  }

  // 线程计数 & 控件状态
  const t = eng.pids.reduce((a, p) => ({ ok: a.ok + p.ok, total: a.total + p.total }), { ok: 0, total: 0 });
  $("[data-role=threads]", card).innerHTML =
    I18n.t("threads", { ok: t.ok, total: t.total, cpu: cross ? cpuAll : eng.cpu });
  const chk = $("[data-role=apply]", card);
  if (chk.checked !== eng.apply && document.activeElement !== chk) chk.checked = eng.apply;

  // GPU↔插槽匹配建议（服务端 NVIDIA 探测，5s 节流；非 N 卡/未知时不出现）
  const hint = $("[data-role=gpu]", card);
  const adv = state.gpu && state.gpu.advice ? state.gpu.advice[eng.id] : null;
  const gsig = adv ? JSON.stringify(adv) + "|" + eng.cpu : "";
  if (hint.dataset.sig !== gsig) {
    hint.dataset.sig = gsig;
    hint.title = adv ? I18n.t("gpu_sub") : "";
    if (!adv) {
      hint.hidden = true; hint.className = "gpuhint"; hint.innerHTML = "";
    } else if (adv.dual) {
      hint.hidden = false; hint.className = "gpuhint ok";
      hint.innerHTML = esc(I18n.t("gpu_dual"));
      gsap.from(hint, { opacity: 0, y: 5, duration: .5 });
    } else if (adv.span) {
      hint.hidden = false; hint.className = "gpuhint warn";
      hint.innerHTML = esc(I18n.t("gpu_span", {
        gpus: adv.gpus.map((g) => g.name + "@" + g.bus).join(", "),
      }));
      gsap.from(hint, { opacity: 0, y: 5, duration: .5 });
    } else if (adv.suggest != null && adv.mismatch) {
      hint.hidden = false; hint.className = "gpuhint warn";
      hint.innerHTML =
        esc(I18n.t("gpu_warn", { suggest: adv.suggest, current: eng.cpu })) +
        ` <button data-role="gpuadopt" data-cpu="${adv.suggest}">` +
        esc(I18n.t("gpu_adopt")) + "</button>";
      gsap.from(hint, { opacity: 0, y: 5, duration: .5 });
    } else if (adv.suggest != null) {
      hint.hidden = false; hint.className = "gpuhint ok";
      hint.innerHTML = esc(I18n.t("gpu_ok", { cpu: adv.suggest }));
    } else {
      hint.hidden = true; hint.className = "gpuhint"; hint.innerHTML = "";
    }
  }
}

/* ---------------- 插槽视图 ---------------- */

function buildSockets(sockets) {
  const host = $("#sockets");
  host.innerHTML = sockets.map((s) => `
    <div class="socket" id="sock-${s.cpu}" data-cpu="${s.cpu}">
      <div class="sock-head">
        <b>${esc(I18n.t("sock_cpu", { cpu: s.cpu }))}</b>
        <small>${esc(I18n.t("sock_meta", { cpu: s.cpu, group: s.group, cpus: s.cpus, mask: s.mask }))}</small>
        <span class="sock-tags" data-role="tags"></span>
      </div>
      <div class="dots">${"<i></i>".repeat(s.cpus)}</div>
    </div>`).join("");
  gsap.from(".socket", { y: 18, opacity: 0, duration: .5, stagger: .08 });
}

function updateSockets() {
  for (const s of state.sockets) {
    const el = $("#sock-" + s.cpu);
    if (!el) continue;
    const here = state.engines.filter(
      (e) => e.mode === "dual" || e.cpu === s.cpu);
    const pinnedEngs = here.filter((e) => e.status === "pinned");
    const errEngs = here.filter((e) => e.status === "error");
    const dots = $$(".dots i", el);

    // 标签
    const tags = $("[data-role=tags]", el);
    tags.innerHTML = here.map((e) => {
      const idx = state.engines.findIndex((x) => x.id === e.id);
      return `<span class="sock-tag" style="color:${ACCENTS[idx % 3]}">${esc(engLabel(e.label))}</span>`;
    }).join("");

    // 点阵着色
    let cls = "on-target";
    if (errEngs.length) cls = "bad";
    else if (pinnedEngs.length === 2) cls = "on-both";
    else if (pinnedEngs.length === 1) {
      cls = "on" + state.engines.findIndex((x) => x.id === pinnedEngs[0].id) % 3;
      if (cls === "on2") cls = "on-both"; // 第三色用金色系
    }
    else if (!here.length) cls = "";
    else cls = "on-target";
    if (cls === "on-target" && here.some((e) => e.status === "watching")) cls = "bad";
    dots.forEach((d) => {
      const had = d.className;
      d.className = cls;
      if (!had && cls) gsap.fromTo(d, { opacity: .2 }, { opacity: 1, duration: .4 });
    });
    el.className = "socket" + (
      pinnedEngs.length === 2 ? " lit01" :
      pinnedEngs.length === 1 ? " lit" + state.engines.findIndex((x) => x.id === pinnedEngs[0].id) % 3 :
      "");

    // 新锁定 → 扫光脉冲（GSAP stagger）
    const wasPinned = el._pinned;
    el._pinned = pinnedEngs.length > 0;
    if (el._pinned && !wasPinned) {
      if (pinnedFx[s.cpu]) pinnedFx[s.cpu].kill();
      pinnedFx[s.cpu] = gsap.fromTo(dots,
        { opacity: .25, scale: .8 },
        {
          opacity: 1, scale: 1, duration: .5, ease: "power2.out",
          stagger: { each: .012, from: "random" },
          onComplete: () => gsap.set(dots, { clearProps: "scale,opacity" }),
        });
    }
  }
}

/* ---------------- 事件流 ---------------- */

function renderLog() {
  const ul = $("#log");
  const fresh = state.log.filter((l) => l.id > lastLogId).reverse(); // 新→旧
  if (!fresh.length) return;
  if (!ul.dataset.init) {
    ul.dataset.init = "1";
    ul.innerHTML = state.log.slice().reverse().map(liHTML).join("");
    lastLogId = Math.max(...state.log.map((l) => l.id), 0);
    return;
  }
  lastLogId = Math.max(lastLogId, ...fresh.map((l) => l.id));
  fresh.forEach((l) => ul.insertAdjacentHTML("afterbegin", liHTML(l)));
  gsap.from($$("#log li").slice(0, fresh.length),
    { opacity: 0, x: -12, duration: .35, stagger: .04 });
  while (ul.children.length > 200) ul.lastChild.remove();
}
function liHTML(l) {
  return `<li class="${l.level}"><time>${l.t}</time>${esc(I18n.logText(l))}</li>`;
}

/* ---------------- 设置 / 头部 ---------------- */

function renderChrome() {
  const badge = $("#adminBadge");
  badge.textContent = I18n.t(state.admin ? "admin" : "user");
  badge.classList.toggle("warn", !state.admin);
  $("#setNote").textContent =
    state.admin ? "" : I18n.t("setnote_notadmin");
  const sel = $("#intervalSel");
  if (document.activeElement !== sel) sel.value = String(state.interval_ms);
  const gsel = $("#graceSel");
  if (document.activeElement !== gsel) gsel.value = String(state.startup_grace_ms || 0);
  const chk = $("#applyExisting");
  if (document.activeElement !== chk) chk.checked = state.apply_existing;
  const gi = $("#gpuInvert");
  if (document.activeElement !== gi) gi.checked = !!state.gpu_invert;

  // 总闸开关与暂停横幅
  const lock = $("#lockSwitch");
  if (document.activeElement !== lock) lock.checked = state.locked;
  $("#lockWrap").classList.toggle("off", !state.locked);
  const pb = $("#pausedBar");
  const wasHidden = pb.hidden;
  pb.hidden = state.locked;
  if (!pb.hidden && wasHidden) gsap.from(pb, { opacity: 0, y: -8, duration: .4 });

  if (state.tick !== $("#hb").dataset.tick) {
    $("#hb").dataset.tick = state.tick;
    gsap.fromTo("#hb i",
      { scale: .55, opacity: .45 },
      { scale: 1, opacity: 1, duration: .45, ease: "back.out(3)" });
  }
}

/* ---------------- 轮询与总渲染 ---------------- */

function render(d) {
  const prev = state;
  state = d;
  failCount = 0;
  $("#offline").hidden = true;
  I18n.adoptServer(d.lang);

  const ck = d.engines.map((e) => e.id).join(",");
  if (ck !== cardStructKey) { cardStructKey = ck; buildCards(d.engines); }
  const sk = d.sockets.map((s) => `${s.cpu}:${s.cpus}`).join(",");
  if (sk !== socketStructKey) { socketStructKey = sk; buildSockets(d.sockets); }

  d.engines.forEach((eng) => {
    const card = $("#card-" + eng.id);
    if (card) updateCard(card, eng, prev && getEng(prev, eng.id));
  });
  updateSockets();
  renderChrome();
  renderLog();
}

async function poll() {
  try {
    const r = await fetch("/api/state");
    render(await r.json());
  } catch (e) {
    if (++failCount >= 2) {
      const o = $("#offline");
      if (o.hidden) { o.hidden = false; gsap.from(o, { opacity: 0, y: -8, duration: .4 }); }
    }
  }
}
let refreshTimer = null;
function refreshSoon() {
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(poll, 260);
}

async function doSwap() {
  await post("/api/swap", {});
  gsap.fromTo("#swapBtn svg", { rotate: 0 }, { rotate: 360, duration: .7, ease: "power2.inOut" });
  gsap.fromTo("#swapBtn", { boxShadow: "0 0 0 14px rgba(255,209,102,.18)" },
              { boxShadow: "0 0 0 6px rgba(255,209,102,.05)", duration: .8, ease: "power2.out" });
  refreshSoon();
}

/* ---------------- 杂项 ---------------- */

function esc(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}
function getEng(st, id) { return st.engines.find((e) => e.id === id); }

document.addEventListener("DOMContentLoaded", () => {
  I18n.onChange = repaintAll;
  I18n.init();
  $("#swapBtn").addEventListener("click", doSwap);
  $("#intervalSel").addEventListener("change", (e) =>
    post("/api/settings", { interval_ms: +e.target.value }));
  $("#graceSel").addEventListener("change", (e) =>
    post("/api/settings", { startup_grace_ms: +e.target.value }));
  $("#lockSwitch").addEventListener("change", (e) => {
    post("/api/settings", { locked: e.currentTarget.checked });
    refreshSoon();
  });
  $("#applyExisting").addEventListener("change", (e) =>
    post("/api/settings", { apply_existing: e.currentTarget.checked }));
  $("#gpuInvert").addEventListener("change", (e) => {
    post("/api/settings", { gpu_invert: e.currentTarget.checked });
    refreshSoon();
  });
  poll();
  setInterval(poll, 1200);
});
