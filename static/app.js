/* 伴家同行：即時通知（課程 ch5 Flask-SocketIO 前端 + ch3 DOM 操作與事件） */

// 伺服器推播的內容含使用者輸入（例如聯繫備註），放進 innerHTML 前一律跳脫，避免 XSS
function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// CSRF token 放在 <meta>，fetch 送 POST 時帶在標頭
function csrfToken() {
  const m = document.querySelector('meta[name="csrf-token"]');
  return m ? m.content : "";
}

function showToast(text, level) {
  const box = document.getElementById("toasts");
  const div = document.createElement("div");
  div.className = "toast " + (level || "");
  div.innerText = text;
  box.appendChild(div);
  setTimeout(() => div.remove(), 7000);
}

// 只有登入後才建立 WebSocket 連線
const socket = document.body.dataset.login === "1" && typeof io !== "undefined" ? io() : null;

if (socket) {
  // 個人通知（新派案、紀錄被退回、逾時提醒⋯）
  socket.on("notify", (d) => {
    if (!d.silent) showToast(d.text);
  });

  // 新警示：保護情事、脆弱需求、求救、逾時未報平安
  socket.on("alert_new", (a) => {
    showToast(`【${a.type}】${a.case_no}：${a.message}`, a.level === "danger" ? "danger" : "warn");
    document.querySelectorAll("#alert-badge, .js-alert-badge").forEach((badge) => {
      badge.innerText = Number(badge.innerText || 0) + 1;
      badge.classList.remove("is-hidden");
    });
    const list = document.getElementById("live-alerts");
    if (list) {
      const empty = list.querySelector(".empty");
      if (empty) empty.remove();
      const li = document.createElement("li");
      li.className = a.level === "danger" ? "danger" : "warn";
      li.id = "alert-" + a._id;
      const canAck = document.body.dataset.canAck === "1";
      li.innerHTML = `<span class="pill ${a.level === "danger" ? "danger" : "warn"}">${esc(a.type)}</span>
        <a href="/cases/${encodeURIComponent(a.case_id)}">${esc(a.case_no)}</a> ${esc(a.message)}
        <br><small>${esc(a.created_at.slice(11))} 由 ${esc(a.by)} 回報・期限 ${esc(a.due_at.slice(5))}</small>
        ${canAck ? ackControl(a) : ""}`;
      list.prepend(li);
    }
  });

  socket.on("alert_ack", (d) => {
    const li = document.getElementById("alert-" + d._id);
    if (li) {
      li.style.opacity = ".5";
      const btn = li.querySelector("button");
      if (btn) btn.outerHTML = `<span class="pill ok">${esc(d.by)} 已簽收</span>`;
    }
  });

  // 外訪報備狀態更新（窗口、主管畫面即時更新）
  socket.on("outing_update", (o) => {
    const panel = document.getElementById("live-outings");
    if (!panel) return;
    const empty = panel.querySelector(".empty");
    if (empty) empty.remove();
    let row = document.getElementById("outing-" + o._id);
    if (!row) {
      row = document.createElement("div");
      row.className = "outing";
      row.id = "outing-" + o._id;
      panel.prepend(row);
    }
    const cls = { "外訪中": "ok", "已報平安": "gray", "逾時未回報": "overdue blink", "求救": "danger blink" }[o.status];
    row.innerHTML = `<div><b>${esc(o.worker_name)}</b>・${esc(o.case_no)}<br>
      <small>出發 ${esc(o.depart_at.slice(11))}，預計 ${esc(o.expected_return.slice(11))} 返回</small></div>
      <span class="pill ${cls}">${esc(o.status)}</span>`;
    if (o.status === "求救") showToast(`${o.worker_name} 按下求救，案號 ${o.case_no}，請立即聯繫`, "danger");
  });
}

// 保護情事要填通報時間與對象，改到風險回報頁填表；其他類型直接簽收
function ackControl(a) {
  if (a.type === "保護情事") {
    return `<a class="btn small" href="/alerts#alert-${encodeURIComponent(a._id)}">填通報資料並簽收</a>`;
  }
  return `<button class="btn small ghost" data-ack="${esc(a._id)}">簽收</button>`;
}

// 手寫簽名板：開啟後回傳 Promise，簽好按確認得到 PNG（data URL），取消得到 null
const signPad = (() => {
  const dlg = document.getElementById("sign-dialog");
  if (!dlg) return null;
  const canvas = document.getElementById("sign-canvas");
  const ctx = canvas.getContext("2d");
  const ok = document.getElementById("sign-ok");
  let drawing = false, drawn = false, resolver = null;

  function reset() {
    const ratio = window.devicePixelRatio || 1;
    const box = canvas.getBoundingClientRect();
    canvas.width = box.width * ratio;
    canvas.height = box.height * ratio;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.lineWidth = 2.4;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.strokeStyle = "#1a1a19";
    drawn = false;
    ok.disabled = true;
  }
  const pos = (e) => {
    const r = canvas.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  };
  canvas.addEventListener("pointerdown", (e) => {
    drawing = true;
    canvas.setPointerCapture(e.pointerId);
    ctx.beginPath();
    ctx.moveTo(...pos(e));
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!drawing) return;
    ctx.lineTo(...pos(e));
    ctx.stroke();
    drawn = true;
    ok.disabled = false;
  });
  ["pointerup", "pointercancel"].forEach((t) => canvas.addEventListener(t, () => (drawing = false)));

  function finish(value) {
    dlg.close();
    if (resolver) resolver(value);
    resolver = null;
  }
  ok.addEventListener("click", () => finish(drawn ? canvas.toDataURL("image/png") : null));
  document.getElementById("sign-clear").addEventListener("click", reset);
  document.getElementById("sign-cancel").addEventListener("click", () => finish(null));
  dlg.addEventListener("cancel", () => finish(null));

  return {
    open(desc) {
      document.getElementById("sign-desc").textContent = desc || "請在框內手寫簽名，確認你已知悉這筆回報並負責後續追蹤。";
      document.getElementById("sign-time").textContent = new Date().toLocaleString("zh-TW", { hour12: false });
      dlg.showModal();
      reset();
      return new Promise((res) => (resolver = res));
    },
  };
})();

// 簽收警示：先手寫簽名，再用 fetch 送出（不重新整理頁面）
async function ackAlert(id, btn) {
  if (!signPad) return;
  const signature = await signPad.open();
  if (!signature) return;
  btn.disabled = true;
  btn.innerText = "簽收中";
  fetch(`/alerts/${encodeURIComponent(id)}/ack`, {
    method: "POST",
    headers: { "X-Requested-With": "fetch", "X-CSRFToken": csrfToken(), "Content-Type": "application/json" },
    body: JSON.stringify({ signature }),
  })
    .then((r) => r.json().then((j) => {
      if (!r.ok) throw new Error(j.error || r.status);
      return j;
    }))
    .then(() => {
      btn.outerHTML = '<span class="pill ok">已簽收</span>';
      document.querySelectorAll("#alert-badge, .js-alert-badge").forEach((badge) => {
        badge.innerText = Math.max(0, Number(badge.innerText) - 1);
      });
    })
    .catch((err) => {
      btn.disabled = false;
      btn.innerText = "簽收";
      showToast(`簽收沒有成功：${err.message}`, "danger");
    });
}

// 需要簽名的表單（簽署、審核通過、同意、核定、保護情事簽收）：
// 按下標了 data-sign 的按鈕，欄位檢查通過後先跳簽名板，簽名放進隱藏欄位再用同一顆按鈕送出；退回類按鈕不用簽名
document.addEventListener("submit", async (e) => {
  const form = e.target;
  const btn = e.submitter;
  if (e.defaultPrevented || !form.matches("[data-sign-form]") || !btn || !btn.hasAttribute("data-sign")) return;
  if (form.signature.value) return;
  e.preventDefault();
  if (!signPad) return;
  const signature = await signPad.open(btn.dataset.sign);
  if (!signature) return;
  form.signature.value = signature;
  form.requestSubmit(btn);
});

// 求救按鈕：走 WebSocket，比一般表單更快送達
function sendSOS(sid) {
  if (!socket) return;
  if (!confirm("確定要發出求救通知給窗口與主管嗎？")) return;
  socket.emit("sos", { sid: sid });
  const row = document.getElementById("my-outing-" + sid);
  if (row) row.querySelector(".pill").outerHTML = '<span class="pill danger blink">已求救</span>';
  const bar = document.getElementById("outing-bar");
  if (bar) {
    bar.querySelector("b").firstChild.textContent = "已求救・";
    bar.querySelector(".live").classList.add("is-alert");
    bar.querySelector("[data-sos]").outerHTML = '<span class="pill-btn sos">已求救</span>';
  }
}

// 需要再確認一次的表單（例如重設展示資料）
document.addEventListener("submit", (e) => {
  const msg = e.target.dataset.confirm;
  if (msg && !confirm(msg)) e.preventDefault();
});

// 按鈕事件集中在這裡綁定（含推播後才加進畫面的簽收按鈕），HTML 不寫 onclick
document.addEventListener("click", (e) => {
  const ack = e.target.closest("[data-ack]");
  if (ack) ackAlert(ack.dataset.ack, ack);
  const sos = e.target.closest("[data-sos]");
  if (sos) sendSOS(sos.dataset.sos);
});

// 頁首：返回鍵優先回上一頁（從站內來的才回），否則回案件總覽；列印鍵印出目前頁面
document.querySelector("[data-back]")?.addEventListener("click", (e) => {
  if (history.length > 1 && document.referrer.startsWith(location.origin)) {
    e.preventDefault();
    history.back();
  }
});
document.querySelectorAll("[data-print]").forEach((b) => b.addEventListener("click", () => window.print()));

// 右側總覽欄：點分組標題收合／展開；收合狀態記在 localStorage，換頁回來還在
document.querySelectorAll("aside.overview").forEach((panel) => {
  const key = "banjia-ov:" + (panel.getAttribute("aria-label") || "");
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(key) || "{}"); } catch (e) { saved = {}; }
  const groups = [...panel.querySelectorAll(":scope > .card")].filter((g) => g.querySelector(":scope > h2"));
  const nameOf = (g) => g.querySelector(":scope > h2").firstChild.textContent.trim();
  const save = () => {
    const state = {};
    groups.forEach((g) => { if (g.classList.contains("is-collapsed")) state[nameOf(g)] = 1; });
    try { localStorage.setItem(key, JSON.stringify(state)); } catch (e) { /* 無痕模式存不了就算了 */ }
  };
  const setOpen = (g, open) => {
    g.classList.toggle("is-collapsed", !open);
    g.querySelector(":scope > h2").setAttribute("aria-expanded", open ? "true" : "false");
  };
  groups.forEach((g) => {
    const h = g.querySelector(":scope > h2");
    h.setAttribute("role", "button");
    h.tabIndex = 0;
    setOpen(g, !saved[nameOf(g)]);
    const toggle = () => { setOpen(g, g.classList.contains("is-collapsed")); save(); };
    h.addEventListener("click", toggle);
    h.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
  });
});

// 右側總覽欄：每一組標題右邊放「件數」。有事才顯示內容，0 件的組別收成一行淡灰、不再寫一句「目前沒有…」。
// 有保護情事、求救、逾時這類紅色項目的組別，件數變紅；全部都是 0 時只顯示一句「目前沒有待辦」。
// 件數直接從畫面上的列數算，WebSocket 即時推進來的新項目也會跟著更新。
document.querySelectorAll("aside.overview").forEach((panel) => {
  const ROWS = ":scope > p:not(.empty-state):not(.hint), .outing, .timeline > li:not(.empty):not(.muted)";
  const groups = [...panel.querySelectorAll(":scope > .card")].filter((g) => g.querySelector(":scope > h2"));
  const countable = groups.filter((g) => g.querySelector(ROWS) || g.querySelector(".empty-state, .timeline > li.empty, .timeline > li.muted"));
  const title = panel.querySelector(".ov-title");
  const total = document.createElement("span");
  total.className = "ov-total";
  title?.append(total);
  const allClear = document.createElement("p");
  allClear.className = "ov-allclear";
  allClear.textContent = "目前沒有待辦，都處理完了。";
  title?.after(allClear);
  const refresh = () => {
    let sum = 0;
    countable.forEach((g) => {
      const h = g.querySelector(":scope > h2");
      let badge = h.querySelector(".ov-count");
      if (!badge) { badge = document.createElement("span"); badge.className = "ov-count"; h.append(badge); }
      const n = g.querySelectorAll(ROWS).length;
      const urgent = n > 0 && g.querySelector(".pill.danger, .pill.overdue, .timeline > li.danger");
      badge.textContent = n;
      badge.classList.toggle("is-zero", n === 0);
      badge.classList.toggle("is-urgent", Boolean(urgent));
      g.classList.toggle("is-empty", n === 0 && !g.querySelector(":scope > form"));
      sum += n;
    });
    total.textContent = sum && panel.getAttribute("aria-label") === "我的待辦" ? sum + " 件" : "";
    allClear.hidden = sum > 0 || countable.length < groups.length || panel.getAttribute("aria-label") !== "我的待辦";
  };
  refresh();
  new MutationObserver(refresh).observe(panel, { childList: true, subtree: true });
});

// ---------- 手機版表格：每一列改成一張小卡，欄名寫在每格前面 ----------
// 依表頭替每一格加上 data-label；之後用「新增一筆」複製出來的列會一起帶著欄名
document.querySelectorAll("main table").forEach((t) => {
  if (t.closest(".overview") || t.matches(".case-table, .assess-table, .compare-table")) return;
  const head = [...t.rows].find((r) => r.querySelector("th"));
  if (!head) return;
  const names = [...head.cells].map((c) => c.textContent.trim());
  [...t.rows].forEach((r) => {
    if (r === head) return;
    [...r.cells].forEach((c, i) => { if (!c.colSpan || c.colSpan === 1) c.dataset.label = names[i] || ""; });
  });
  head.classList.add("stack-head");
  t.classList.add("stack");
});

// ---------- 手機版「我的」：從底部滑出的選單（列印、登出、主管的個資稽核） ----------
const meSheet = document.getElementById("me-sheet");
document.querySelector("[data-open-me]")?.addEventListener("click", () => meSheet?.showModal());
document.querySelector("[data-close-me]")?.addEventListener("click", () => meSheet?.close());
meSheet?.addEventListener("click", (e) => { if (e.target === meSheet) meSheet.close(); });  // 點背景關閉

// ---------- 手機版長表單：一次填一部分（關懷訪視紀錄表） ----------
// 每個 fieldset 是一步，最後一步是摘要與送出；只在手機寬度啟用，電腦版維持一整頁
const stepForm = document.querySelector("form[data-steps]");
if (stepForm && matchMedia("(max-width: 820px)").matches) {
  const steps = [...stepForm.querySelectorAll("fieldset, [data-step-final]")];
  const bar = document.createElement("div");
  bar.className = "step-bar";
  bar.innerHTML = '<div class="step-prog" aria-hidden="true"></div><p class="step-label" aria-live="polite"></p>' +
    '<div class="step-btns"><button type="button" class="btn ghost" data-prev>上一步</button><button type="button" class="btn" data-next>下一步</button></div>';
  document.body.append(bar);                                           // 放在 body：表單有進場動畫，fixed 會跟著跑掉
  stepForm.classList.add("is-stepped");
  const prog = bar.querySelector(".step-prog");
  prog.innerHTML = steps.map(() => "<span></span>").join("");
  let cur = 0;
  const usable = (el) => !el.closest(".is-hidden");                      // 跳題後被藏起來的部分不算
  const show = (i) => {
    cur = i;
    steps.forEach((s, k) => s.classList.toggle("step-on", k === i));
    stepForm.querySelectorAll(":scope > .card, #detail-part > .card").forEach((c) =>
      c.classList.toggle("step-on", c.contains(steps[i])));
    const live = steps.filter(usable);
    const n = live.indexOf(steps[i]);
    [...prog.children].forEach((d, k) => d.classList.toggle("f", k <= n));
    [...prog.children].forEach((d, k) => d.classList.toggle("is-hidden", k >= live.length));
    const name = steps[i].querySelector("legend")?.textContent.replace(/^[一二三四五六七八九十]+、/, "") || "訪視摘要與送出";
    bar.querySelector(".step-label").textContent = `第 ${n + 1} 步，共 ${live.length} 步・${name}`;
    bar.querySelector("[data-prev]").disabled = n === 0;
    bar.querySelector("[data-next]").classList.toggle("is-hidden", n === live.length - 1);
    window.scrollTo({ top: 0 });
  };
  const move = (dir) => {
    if (dir > 0) {                                                      // 往下一步前先檢查這一步的必填
      const bad = [...steps[cur].querySelectorAll("input, select, textarea")].find((f) => usable(f) && !f.checkValidity());
      if (bad) { bad.reportValidity(); return; }
    }
    let i = cur + dir;
    while (steps[i] && !usable(steps[i])) i += dir;
    if (steps[i]) show(i);
  };
  bar.querySelector("[data-prev]").addEventListener("click", () => move(-1));
  bar.querySelector("[data-next]").addEventListener("click", () => move(1));
  // 送出時若有藏在別步的必填沒填，跳到那一步
  stepForm.addEventListener("invalid", (e) => {
    const i = steps.findIndex((s) => s.contains(e.target));
    if (i >= 0 && i !== cur) show(i);
  }, true);
  show(0);
}

// 等第下拉在手機上改成分段按鈕（原本的下拉仍在，只是看不到，送出與檢查都照舊）
if (matchMedia("(max-width: 820px)").matches) {
  document.querySelectorAll("select.grade").forEach((sel) => {
    const seg = document.createElement("div");
    seg.className = "seg";
    seg.setAttribute("role", "group");
    [...sel.options].filter((o) => o.value).forEach((o) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = o.textContent;
      b.dataset.v = o.value;
      b.setAttribute("aria-pressed", "false");
      if (Number(o.value) >= 3) b.classList.add("bad");
      b.addEventListener("click", () => {
        sel.value = o.value;
        sel.dispatchEvent(new Event("change", { bubbles: true }));
        sel.classList.add("seg-source");                                  // 頁面自己的腳本會改 className，再補回來
        seg.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      });
      seg.append(b);
    });
    sel.classList.add("seg-source");
    sel.after(seg);
  });
}

// 欄位旁的「不詳」鈕：家訪時問不到的先填不詳，送出後系統列成待補問
document.querySelectorAll("[data-unknown]").forEach((field) => {
  const UNK = "不詳";
  const wrap = document.createElement("div");
  wrap.className = "unk-wrap";
  field.parentNode.insertBefore(wrap, field);
  wrap.appendChild(field);
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "unk-btn";
  btn.textContent = UNK;
  btn.title = "現場問不到，之後補問";
  wrap.appendChild(btn);
  let before = "";
  const sync = () => {
    const on = field.value.trim() === UNK;
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    field.classList.toggle("is-unknown", on);
    field.readOnly = on;
  };
  btn.addEventListener("click", () => {
    if (field.value.trim() === UNK) { field.value = before; }
    else { before = field.value; field.value = UNK; }
    sync();
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
  sync();
});
