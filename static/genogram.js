/* 伴家同行：家系圖與生態圖（手繪辨識 → 工整的圖）
 *
 * 社工用手指或筆在畫布上畫，每畫完一筆就判斷是什麼符號：
 *   畫圈＝女、畫方＝男、畫三角＝懷孕或性別不詳；在人物裡畫一撇＝疾病或身障、畫 X＝過世；
 *   把一個人框起來＝案主、把幾個人圈起來＝同住；兩人之間畫線＝婚姻、親子或關係線（直線或鋸齒）；
 *   在伴侶線上畫一撇＝分居、兩撇＝離婚。
 * 判斷不確定時，筆畫旁邊會跳出幾個可能的選項，先套用最有可能的那個，點別的就換掉。
 * 存檔時送出的是「資料」（成員、關係、外部系統），畫面永遠依資料重畫，所以一定是工整的圖。
 *
 * 只用原生 JS 與 SVG（課程 ch3 DOM 操作），不需要額外套件。
 */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const SIZE = 40;            // 人物圖形邊長
  const ROW = 110;            // 一代一排的高度：人物的 y 會對齊到最近的一排
  const GRID = 10;
  const VIEW = { w: 960, h: 620 };
  const ECO = { cx: 480, cy: 310, r: 96, sr: 48 };

  const LABEL = {
    sex: { M: "男", F: "女", U: "懷孕或性別不詳" },
    partner: { marriage: "婚姻", separated: "分居", divorced: "離婚", cohabit: "同居", widowed: "喪偶" },
    child: { birth: "親生", adopted: "收養", foster: "寄養" },
    emotion: { very_close: "過度緊密", close: "親近", distant: "疏遠", conflict: "衝突", cutoff: "斷絕往來", violence: "暴力" },
    link: { strong: "強", normal: "普通", weak: "薄弱", stress: "壓力或衝突", none: "尚未往來" },
    flow: { none: "沒有方向", to_family: "資源流向案家", to_system: "案家付出", both: "互相" },
    cat: { formal: "正式系統", informal: "非正式系統" },
  };

  // ================================================================ 幾何小工具
  const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const pathLen = (pts) => pts.reduce((s, p, i) => (i ? s + dist(p, pts[i - 1]) : 0), 0);

  function bbox(pts) {
    const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
    const b = { x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) };
    b.w = b.x2 - b.x1; b.h = b.y2 - b.y1; b.cx = (b.x1 + b.x2) / 2; b.cy = (b.y1 + b.y2) / 2;
    b.diag = Math.hypot(b.w, b.h);
    return b;
  }

  function resample(pts, n) {
    const total = pathLen(pts);
    if (pts.length < 2 || total === 0) return pts.slice();
    const step = total / (n - 1), out = [pts[0]];
    let acc = 0, prev = pts[0];
    for (let i = 1; i < pts.length; i++) {
      let cur = pts[i], d = dist(prev, cur);
      while (acc + d >= step && d > 0) {
        const t = (step - acc) / d;
        const q = { x: prev.x + t * (cur.x - prev.x), y: prev.y + t * (cur.y - prev.y) };
        out.push(q); prev = q; d = dist(prev, cur); acc = 0;
      }
      acc += d; prev = cur;
    }
    while (out.length < n) out.push(pts[pts.length - 1]);
    return out.slice(0, n);
  }

  function polyArea(pts) {
    let s = 0;
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length];
      s += a.x * b.y - b.x * a.y;
    }
    return Math.abs(s) / 2;
  }

  // 轉角數：沿著筆畫看方向變化，急轉超過 55 度的地方算一個角（相鄰的合併）
  function corners(pts, closed) {
    const n = pts.length, k = 3, found = [];
    for (let i = 0; i < n; i++) {
      if (!closed && (i < k || i >= n - k)) continue;
      const a = pts[(i - k + n) % n], b = pts[i], c = pts[(i + k) % n];
      const v1 = Math.atan2(b.y - a.y, b.x - a.x), v2 = Math.atan2(c.y - b.y, c.x - b.x);
      let d = Math.abs(v2 - v1);
      if (d > Math.PI) d = 2 * Math.PI - d;
      if (d > 0.96) found.push({ i, d });
    }
    const groups = [];
    for (const f of found) {
      const last = groups[groups.length - 1];
      if (last && f.i - last.end <= k) { last.end = f.i; if (f.d > last.d) last.d = f.d; } else groups.push({ start: f.i, end: f.i, d: f.d });
    }
    if (closed && groups.length > 1 && groups[0].start + n - groups[groups.length - 1].end <= k) groups.pop();
    return groups.length;
  }

  function segIntersect(p1, p2, p3, p4) {
    const d = (p2.x - p1.x) * (p4.y - p3.y) - (p2.y - p1.y) * (p4.x - p3.x);
    if (d === 0) return false;
    const t = ((p3.x - p1.x) * (p4.y - p3.y) - (p3.y - p1.y) * (p4.x - p3.x)) / d;
    const u = ((p3.x - p1.x) * (p2.y - p1.y) - (p3.y - p1.y) * (p2.x - p1.x)) / d;
    return t >= 0 && t <= 1 && u >= 0 && u <= 1;
  }

  function strokeCrosses(pts, a, b) {
    for (let i = 1; i < pts.length; i++) if (segIntersect(pts[i - 1], pts[i], a, b)) return true;
    return false;
  }

  function pointInPoly(p, poly) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const a = poly[i], b = poly[j];
      if ((a.y > p.y) !== (b.y > p.y) && p.x < ((b.x - a.x) * (p.y - a.y)) / (b.y - a.y) + a.x) inside = !inside;
    }
    return inside;
  }

  function distToSeg(p, a, b) {
    const l2 = (b.x - a.x) ** 2 + (b.y - a.y) ** 2;
    if (!l2) return dist(p, a);
    const t = Math.max(0, Math.min(1, ((p.x - a.x) * (b.x - a.x) + (p.y - a.y) * (b.y - a.y)) / l2));
    return dist(p, { x: a.x + t * (b.x - a.x), y: a.y + t * (b.y - a.y) });
  }

  // ================================================================ 筆畫辨識（純函式，測試直接呼叫）
  const Recog = {
    /** 一筆畫是「封閉圖形」還是「線」。頭尾距離小於整體大小的 30% 就算封閉。 */
    isClosed(pts) {
      const b = bbox(pts);
      return pts.length > 8 && b.diag > 14 && dist(pts[0], pts[pts.length - 1]) < Math.max(18, 0.3 * b.diag)
        && pathLen(pts) > 2.2 * b.diag * 0.6;
    },

    /** 封閉圖形是圓、方還是三角：回傳依分數排序的候選。
     *  主要看「填滿率」＝圖形面積 ÷ 外框面積（圓約 0.79、方約 0.9 以上、三角約 0.5），再用轉角數與圓度微調。 */
    shape(pts) {
      const r = resample(pts, 64), b = bbox(r);
      const fill = polyArea(r) / Math.max(1, b.w * b.h);
      const c = { x: r.reduce((s, p) => s + p.x, 0) / r.length, y: r.reduce((s, p) => s + p.y, 0) / r.length };
      const ds = r.map((p) => dist(p, c)), mean = ds.reduce((s, d) => s + d, 0) / ds.length;
      const cv = Math.sqrt(ds.reduce((s, d) => s + (d - mean) ** 2, 0) / ds.length) / Math.max(1, mean);
      const k = corners(r, true);
      const near = (v, mu, sd) => Math.exp(-((v - mu) ** 2) / (2 * sd * sd));
      const score = {
        F: near(fill, 0.785, 0.06) * near(cv, 0.03, 0.05) * (k <= 1 ? 1 : k === 2 ? 0.6 : 0.2),
        M: near(fill, 0.9, 0.08) * near(cv, 0.1, 0.06) * (k === 4 ? 1 : k === 3 || k === 5 ? 0.5 : 0.25),
        U: near(fill, 0.5, 0.09) * (k === 3 ? 1 : k === 2 || k === 4 ? 0.6 : 0.3),
      };
      const total = score.F + score.M + score.U || 1;
      return Object.entries(score).map(([type, s]) => ({ type, p: s / total }))
        .sort((a, b2) => b2.p - a.p).map((x) => Object.assign(x, { fill, cv, corners: k }));
    },

    /** 線是直線還是鋸齒：直度＝頭尾距離 ÷ 筆畫長度；鋸齒會左右來回很多次。 */
    line(pts) {
      const a = pts[0], z = pts[pts.length - 1], len = pathLen(pts) || 1;
      const straight = dist(a, z) / len;
      const r = resample(pts, 48);
      const dx = z.x - a.x, dy = z.y - a.y, L = Math.hypot(dx, dy) || 1;
      // 數「左右來回」幾次：離中心線的距離每反轉一次（擺幅超過 5px）算一次
      let flips = 0, dir = 0, ext = null;
      for (const p of r) {
        const side = ((p.x - a.x) * dy - (p.y - a.y) * dx) / L;
        if (ext === null) { ext = side; continue; }
        if (dir === 0) {
          if (side > ext + 5) { dir = 1; ext = side; } else if (side < ext - 5) { dir = -1; ext = side; }
        } else if (dir === 1) {
          if (side > ext) ext = side; else if (side < ext - 5) { flips++; dir = -1; ext = side; }
        } else if (side < ext) ext = side; else if (side > ext + 5) { flips++; dir = 1; ext = side; }
      }
      const zig = flips >= 3 && straight < 0.8;
      const angle = Math.abs(Math.atan2(dy, dx) * 180 / Math.PI); // 0＝水平、90＝垂直
      return { straight, zig, flips, angle: angle > 90 ? 180 - angle : angle };
    },
  };

  // ---------------------------------------------------------------- 多筆畫
  // 手繪常常不是一筆畫完（方形分四筆、圓分兩段、X 兩筆、虛線好幾小段），
  // 先把「時間上連續、位置上靠近」的筆畫收成一組，停筆後再把整組當成一個符號辨識。
  Object.assign(Recog, {
    /** 把幾筆畫接成一條：每次找端點離目前尾巴最近的那一筆接上（必要時反過來接）。 */
    chain(strokes) {
      if (strokes.length === 1) return strokes[0].slice();
      const rest = strokes.slice(1).map((s) => s.slice());
      let out = strokes[0].slice();
      // 第一筆也可能要反過來，才能接上最近的下一筆
      const tail = out[out.length - 1], head = out[0];
      const near = (p) => Math.min(...rest.map((s) => Math.min(dist(p, s[0]), dist(p, s[s.length - 1]))));
      if (near(head) < near(tail)) out.reverse();
      while (rest.length) {
        const end = out[out.length - 1];
        let best = 0, rev = false, bd = Infinity;
        rest.forEach((s, i) => {
          const a = dist(end, s[0]), b = dist(end, s[s.length - 1]);
          if (a < bd) { bd = a; best = i; rev = false; }
          if (b < bd) { bd = b; best = i; rev = true; }
        });
        const next = rest.splice(best, 1)[0];
        out = out.concat(rev ? next.reverse() : next);
      }
      return out;
    },

    /** 兩三條差不多平行、差不多一樣長的線（＝親近／過度緊密，生態圖＝強）。回傳條數，不是就回 0。 */
    parallel(strokes) {
      if (strokes.length < 2 || strokes.length > 4) return 0;
      const segs = strokes.map((s) => ({ a: s[0], z: s[s.length - 1], len: pathLen(s), chord: dist(s[0], s[s.length - 1]) }));
      if (segs.some((g) => g.chord < 30 || g.chord / g.len < 0.85)) return 0;
      const ang = (g) => Math.atan2(g.z.y - g.a.y, g.z.x - g.a.x);
      const base = ang(segs[0]);
      for (const g of segs.slice(1)) {
        let d = Math.abs(ang(g) - base) % Math.PI;
        if (d > Math.PI / 2) d = Math.PI - d;
        if (d > 0.3) return 0;                                   // 方向差超過約 17 度
        if (Math.abs(g.chord - segs[0].chord) > 0.5 * segs[0].chord) return 0;
        const mid = { x: (g.a.x + g.z.x) / 2, y: (g.a.y + g.z.y) / 2 };
        if (distToSeg(mid, segs[0].a, segs[0].z) > 30) return 0;   // 彼此要靠近
      }
      return segs.length;
    },

    /** 好幾小段排成一直線、中間有空隙（＝虛線）。回傳整條線的兩端，不是就回 null。 */
    dashed(strokes) {
      if (strokes.length < 3) return null;
      if (strokes.some((s) => dist(s[0], s[s.length - 1]) > 45)) return null; // 每一小段都短
      const all = Recog.chain(strokes), a = all[0], z = all[all.length - 1];
      const L = dist(a, z);
      if (L < 60 || strokes.some((s) => s.some((p) => distToSeg(p, a, z) > Math.max(10, L * 0.08)))) return null;
      return { a, z, pts: all };
    },

    /** 每一筆都在這個框裡面 */
    allInside(strokes, cx, cy, half) {
      return strokes.every((s) => s.every((p) => Math.abs(p.x - cx) <= half && Math.abs(p.y - cy) <= half));
    },

    /** 兩筆短線互相交叉（＝ X） */
    isX(strokes) {
      return strokes.length === 2 && strokeCrosses(strokes[1], strokes[0][0], strokes[0][strokes[0].length - 1]);
    },
  });

  // ================================================================ 畫圖（依資料畫出工整的 SVG）
  function el(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs || {}) if (attrs[k] !== undefined && attrs[k] !== null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }

  function text(parent, x, y, s, cls) {
    const t = el("text", { x, y, class: cls || "gm-text", "text-anchor": "middle" }, parent);
    t.textContent = s;
    return t;
  }

  const byId = (list, id) => list.find((x) => x.id === id);

  // 伴侶線：兩人下方往下拉一段，再橫向接起來（家系圖慣例）；回傳中點，子女線從這裡往下接
  function partnerGeom(data, r) {
    const a = byId(data.people, r.a), b = byId(data.people, r.b);
    if (!a || !b) return null;
    const [l, rr] = a.x <= b.x ? [a, b] : [b, a];
    const y = Math.max(l.y, rr.y) + SIZE / 2 + 44; // 讓出姓名與註記兩行字的位置
    return { l, r: rr, y, mid: { x: (l.x + rr.x) / 2, y } };
  }

  function zigzagPath(a, b, amp, step) {
    const dx = b.x - a.x, dy = b.y - a.y, L = Math.hypot(dx, dy) || 1;
    const ux = dx / L, uy = dy / L, nx = -uy, ny = ux, n = Math.max(2, Math.round(L / step));
    let d = `M${a.x},${a.y}`;
    for (let i = 1; i < n; i++) {
      const t = (i / n) * L, s = i % 2 ? amp : -amp;
      d += ` L${a.x + ux * t + nx * s},${a.y + uy * t + ny * s}`;
    }
    return d + ` L${b.x},${b.y}`;
  }

  function trim(a, b, ra, rb) {
    const dx = b.x - a.x, dy = b.y - a.y, L = Math.hypot(dx, dy) || 1;
    return [{ x: a.x + (dx / L) * ra, y: a.y + (dy / L) * ra }, { x: b.x - (dx / L) * rb, y: b.y - (dy / L) * rb }];
  }

  function arrowHead(g, from, to, cls) {
    const ang = Math.atan2(to.y - from.y, to.x - from.x), s = 10;
    const p1 = { x: to.x - s * Math.cos(ang - 0.45), y: to.y - s * Math.sin(ang - 0.45) };
    const p2 = { x: to.x - s * Math.cos(ang + 0.45), y: to.y - s * Math.sin(ang + 0.45) };
    el("path", { d: `M${to.x},${to.y} L${p1.x},${p1.y} L${p2.x},${p2.y} Z`, class: cls }, g);
  }

  function renderGenogram(svg, data, sel) {
    svg.querySelectorAll(".gm-layer").forEach((n) => n.remove());
    const g = el("g", { class: "gm-layer" }, svg);

    // 同住圈：把同住的人用虛線圈起來
    const home = data.people.filter((p) => p.household);
    if (home.length) {
      const b = bbox(home.map((p) => ({ x: p.x, y: p.y })));
      el("rect", { x: b.x1 - 44, y: b.y1 - 40, width: b.w + 88, height: b.h + 98, rx: 28, class: "gm-household" }, g);
    }

    for (const r of data.partners) {
      const pg = partnerGeom(data, r);
      if (!pg) continue;
      const lg = el("g", { class: "gm-hit" + (sel === r.id ? " is-sel" : ""), "data-id": r.id, "data-kind": "partner" }, g);
      const d = `M${pg.l.x},${pg.l.y + SIZE / 2} V${pg.y} H${pg.r.x} V${pg.r.y + SIZE / 2}`;
      el("path", { d, class: "gm-hitarea" }, lg);
      el("path", { d, class: "gm-line" + (r.type === "cohabit" ? " dashed" : "") }, lg);
      const m = pg.mid;
      const slashes = r.type === "separated" ? 1 : r.type === "divorced" ? 2 : 0;
      for (let i = 0; i < slashes; i++) {
        const o = (i - (slashes - 1) / 2) * 8;
        el("line", { x1: m.x + o - 5, y1: m.y + 9, x2: m.x + o + 5, y2: m.y - 9, class: "gm-line" }, lg);
      }
      if (r.type === "widowed") {
        el("path", { d: `M${m.x - 7},${m.y - 7} L${m.x + 7},${m.y + 7} M${m.x + 7},${m.y - 7} L${m.x - 7},${m.y + 7}`, class: "gm-line" }, lg);
      }
    }

    for (const r of data.children) {
      const c = byId(data.people, r.child);
      let top;
      const pr = byId(data.partners, r.parent);
      if (pr) { const pg = partnerGeom(data, pr); if (!pg) continue; top = pg.mid; } else {
        const p = byId(data.people, r.parent);
        if (!p) continue;
        top = { x: p.x, y: p.y + SIZE / 2 };
      }
      if (!c) continue;
      const bar = top.y + Math.max(14, (c.y - SIZE / 2 - top.y) / 2);
      const d = `M${top.x},${top.y} V${bar} H${c.x} V${c.y - SIZE / 2}`;
      const lg = el("g", { class: "gm-hit" + (sel === r.id ? " is-sel" : ""), "data-id": r.id, "data-kind": "child" }, g);
      el("path", { d, class: "gm-hitarea" }, lg);
      el("path", { d, class: "gm-line" + (r.type === "adopted" ? " dashed" : r.type === "foster" ? " dotted" : "") }, lg);
    }

    for (const r of data.emotions) {
      const a = byId(data.people, r.a), b = byId(data.people, r.b);
      if (!a || !b) continue;
      const [p, q] = trim(a, b, SIZE * 0.75, SIZE * 0.75);
      const lg = el("g", { class: "gm-hit" + (sel === r.id ? " is-sel" : ""), "data-id": r.id, "data-kind": "emotion" }, g);
      el("line", { x1: p.x, y1: p.y, x2: q.x, y2: q.y, class: "gm-hitarea" }, lg);
      const danger = r.type === "conflict" || r.type === "violence";
      const cls = "gm-emo" + (danger ? " danger" : "");
      const L = dist(p, q) || 1, nx = -(q.y - p.y) / L, ny = (q.x - p.x) / L;
      if (r.type === "close" || r.type === "very_close") {
        const n = r.type === "close" ? 2 : 3;
        for (let i = 0; i < n; i++) {
          const o = (i - (n - 1) / 2) * 5;
          el("line", { x1: p.x + nx * o, y1: p.y + ny * o, x2: q.x + nx * o, y2: q.y + ny * o, class: cls }, lg);
        }
      } else if (r.type === "distant") {
        el("line", { x1: p.x, y1: p.y, x2: q.x, y2: q.y, class: cls + " dashed" }, lg);
      } else if (r.type === "cutoff") {
        const m = { x: (p.x + q.x) / 2, y: (p.y + q.y) / 2 }, ux = (q.x - p.x) / L, uy = (q.y - p.y) / L;
        el("line", { x1: p.x, y1: p.y, x2: m.x - ux * 8, y2: m.y - uy * 8, class: cls }, lg);
        el("line", { x1: m.x + ux * 8, y1: m.y + uy * 8, x2: q.x, y2: q.y, class: cls }, lg);
        for (const s of [-4, 4]) {
          el("line", { x1: m.x + ux * s + nx * 9, y1: m.y + uy * s + ny * 9, x2: m.x + ux * s - nx * 9, y2: m.y + uy * s - ny * 9, class: cls }, lg);
        }
      } else {
        el("path", { d: zigzagPath(p, q, 5, 9), class: cls }, lg);
        if (r.type === "violence") arrowHead(lg, p, q, "gm-arrow danger");
      }
    }

    for (const p of data.people) {
      const pg = el("g", { class: "gm-person gm-hit" + (sel === p.id ? " is-sel" : ""), "data-id": p.id, "data-kind": "person", transform: `translate(${p.x},${p.y})` }, g);
      const h = SIZE / 2, cls = "gm-shape" + (p.ill ? " ill" : "");
      const shapeFor = (o) => p.sex === "M" ? el("rect", { x: -h - o, y: -h - o, width: SIZE + 2 * o, height: SIZE + 2 * o, class: o ? "gm-frame" : cls }, pg)
        : p.sex === "F" ? el("circle", { r: h + o, class: o ? "gm-frame" : cls }, pg)
          : el("path", { d: `M0,${-h - o * 1.6} L${h + o * 1.3},${h + o} L${-h - o * 1.3},${h + o} Z`, class: o ? "gm-frame" : cls }, pg);
      if (p.target) shapeFor(6);
      shapeFor(0);
      if (p.ill) el("path", { d: p.sex === "F" ? `M${-h * 0.7},${h * 0.7} L${h * 0.7},${-h * 0.7}` : `M${-h},${h} L${h},${-h}`, class: "gm-mark" }, pg);
      if (p.deceased) el("path", { d: `M${-h * 0.7},${-h * 0.7} L${h * 0.7},${h * 0.7} M${h * 0.7},${-h * 0.7} L${-h * 0.7},${h * 0.7}`, class: "gm-mark" }, pg);
      if (p.age !== "" && p.age !== undefined && !p.deceased) text(pg, 0, p.sex === "U" ? 10 : 5, String(p.age), "gm-age");
      const line1 = [p.relation, p.name].filter(Boolean).join(" ");
      if (line1) text(pg, 0, h + (p.target ? 22 : 16), line1, "gm-text");
      const line2 = [p.deceased && p.age !== "" ? `歿 ${p.age} 歲` : "", p.caregiver ? "主要照顧者" : "", p.note].filter(Boolean).join("・");
      if (line2) text(pg, 0, h + (p.target ? 37 : 31), line2, "gm-note");
    }
  }

  function renderEcomap(svg, data, sel) {
    svg.querySelectorAll(".gm-layer").forEach((n) => n.remove());
    const g = el("g", { class: "gm-layer" }, svg);
    const C = { x: ECO.cx, y: ECO.cy };
    for (const s of data.systems) {
      if (s.link === "none") continue;
      const [p, q] = trim(C, s, ECO.r, ECO.sr);
      const lg = el("g", { class: "gm-hit" + (sel === s.id ? " is-sel" : ""), "data-id": s.id, "data-kind": "system" }, g);
      if (s.link === "stress") el("path", { d: zigzagPath(p, q, 5, 10), class: "gm-eco stress" }, lg);
      else el("line", { x1: p.x, y1: p.y, x2: q.x, y2: q.y, class: "gm-eco " + s.link }, lg);
      if (s.flow === "to_family" || s.flow === "both") arrowHead(lg, q, p, "gm-arrow");
      if (s.flow === "to_system" || s.flow === "both") arrowHead(lg, p, q, "gm-arrow");
    }
    // 中間的大圓：案家（列出同住成員）
    const cg = el("g", { class: "gm-center" }, g);
    el("circle", { cx: C.x, cy: C.y, r: ECO.r, class: "gm-family" }, cg);
    text(cg, C.x, C.y - 30, "案家", "gm-title");
    const home = data.people.filter((p) => p.household);
    (home.length ? home : data.people).slice(0, 5).forEach((p, i) => {
      text(cg, C.x, C.y - 4 + i * 17, [p.relation, p.name].filter(Boolean).join(" ") || LABEL.sex[p.sex], "gm-note");
    });
    for (const s of data.systems) {
      const sg = el("g", { class: "gm-system gm-hit" + (sel === s.id ? " is-sel" : "") + (s.cat === "informal" ? " informal" : ""), "data-id": s.id, "data-kind": "system", transform: `translate(${s.x},${s.y})` }, g);
      el("circle", { r: ECO.sr, class: "gm-sys" }, sg);
      const words = s.name.length > 5 ? [s.name.slice(0, 5), s.name.slice(5, 10)] : [s.name];
      words.forEach((w, i) => text(sg, 0, (i - (words.length - 1) / 2) * 16 + 5, w, "gm-text"));
      if (s.note) text(sg, 0, ECO.sr + 16, s.note, "gm-note");
    }
  }

  // ================================================================ 編輯器
  const uid = (p) => p + Math.random().toString(36).slice(2, 8);
  const snap = (p) => ({ x: Math.round(p.x / GRID) * GRID, y: Math.max(40, Math.round((p.y - 60) / ROW) * ROW + 60) });

  function mount(root) {
    const svg = root.querySelector("svg.gm-canvas");
    const initial = JSON.parse(root.querySelector("script[type='application/json']").textContent || "null");
    const editable = root.dataset.editable === "1";
    let data = Object.assign({ people: [], partners: [], children: [], emotions: [], systems: [], informant: "" }, initial || {});
    let view = "geno", sel = null, history = [], tool = "pen", dirty = false;
    const panel = root.querySelector(".gm-panel");
    const chips = root.querySelector(".gm-chips");
    const status = root.querySelector(".gm-status");

    svg.setAttribute("viewBox", `0 0 ${VIEW.w} ${VIEW.h}`);
    const draw = () => {
      (view === "geno" ? renderGenogram : renderEcomap)(svg, data, sel);
      if (focusAt && !chips.hidden) el("circle", { cx: focusAt.x, cy: focusAt.y, r: 34, class: "gm-focus" }, svg.querySelector(".gm-layer"));
    };
    const snapshot = () => { history.push(JSON.stringify(data)); if (history.length > 50) history.shift(); dirty = true; };
    const say = (s) => { if (status) status.textContent = s; };

    function toSvg(e) {
      const pt = svg.createSVGPoint();
      pt.x = e.clientX; pt.y = e.clientY;
      const p = pt.matrixTransform(svg.getScreenCTM().inverse());
      return { x: p.x, y: p.y };
    }

    // ---------- 可能選項：先套用第一個，點別的就換成那個
    // 可能選項放在畫布正下方（不蓋住畫布，手指也不會擋到），畫布上用一個小圈標出是哪一筆
    let focusAt = null;
    function offer(title, options, at, sure) {
      const base = history.length - 1; // 套用前的狀態
      chips.innerHTML = "";
      const head = document.createElement("span");
      head.className = "gm-chips-title";
      head.textContent = sure ? title : title + "（不確定，請點選）";
      chips.appendChild(head);
      options.forEach((o, i) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "chip" + (i === 0 ? " is-on" : "");
        b.textContent = o.label;
        b.addEventListener("click", () => {
          // 換選項不算新的一步：回到套用前的狀態，再套用這個選項
          history.length = base + 1;
          data = JSON.parse(history[base]);
          o.apply();
          chips.querySelectorAll(".chip").forEach((c) => c.classList.remove("is-on"));
          b.classList.add("is-on");
          draw();
        });
        chips.appendChild(b);
      });
      chips.classList.toggle("is-unsure", !sure);
      chips.hidden = false;
      focusAt = at;
    }
    // 套用第一個選項，同時跳出其他可能選項
    function applyWithOptions(title, options, at, sure) {
      snapshot(); // history 最後一筆＝套用前
      options[0].apply();
      offer(title, options, at, sure);
      draw();
    }
    const hideChips = () => { chips.hidden = true; focusAt = null; };

    // ---------- 找筆畫碰到的東西
    function personAt(p, pad) {
      return data.people.find((q) => Math.abs(q.x - p.x) <= SIZE / 2 + pad && Math.abs(q.y - p.y) <= SIZE / 2 + pad);
    }
    function partnerNear(p) {
      for (const r of data.partners) {
        const pg = partnerGeom(data, r);
        if (pg && Math.abs(p.y - pg.y) < 18 && p.x > pg.l.x - 4 && p.x < pg.r.x + 4) return r;
      }
      return null;
    }
    function partnerCrossed(pts) {
      for (const r of data.partners) {
        const pg = partnerGeom(data, r);
        if (pg && strokeCrosses(pts, { x: pg.l.x, y: pg.y }, { x: pg.r.x, y: pg.y })) return r;
      }
      return null;
    }
    const systemAt = (p) => data.systems.find((s) => dist(s, p) <= ECO.sr + 14);
    const inCenter = (p) => dist(p, { x: ECO.cx, y: ECO.cy }) <= ECO.r + 16;

    // 畫在人物裡的記號：一撇＝疾病或身障；短時間內第二撇跟第一撇交叉＝ X ＝過世
    let lastMark = null;

    function onStrokeGeno(pts) {
      const b = bbox(pts);
      if (b.diag < 8) return false;
      const closed = Recog.isClosed(pts);
      const a = pts[0], z = pts[pts.length - 1];

      if (closed) {
        const inside = data.people.filter((q) => pointInPoly(q, pts));
        if (inside.length >= 2) {
          applyWithOptions("把圈起來的人", [
            { label: "標成同住", apply: () => inside.forEach((q) => (byId(data.people, q.id).household = true)) },
            { label: "取消同住", apply: () => inside.forEach((q) => (byId(data.people, q.id).household = false)) },
          ], { x: b.cx, y: b.y2 }, true);
          return true;
        }
        if (inside.length === 1 && b.w > SIZE * 1.05 && b.h > SIZE * 1.05) {
          const q = inside[0];
          applyWithOptions("認成", [
            { label: "案主（雙框）", apply: () => { data.people.forEach((x) => (x.target = false)); byId(data.people, q.id).target = true; } },
            { label: "取消", apply: () => {} },
          ], { x: q.x, y: q.y }, true);
          return true;
        }
        if (inside.length === 0 && personAt({ x: b.cx, y: b.cy }, 0)) return false; // 畫在人物上面的小圈，忽略
        // 新成員
        const cands = Recog.shape(pts);
        const sure = cands[0].p >= 0.6 && cands[0].p - cands[1].p >= 0.25;
        const pos = snap({ x: b.cx, y: b.cy });
        if (personAt(pos, SIZE * 0.2)) pos.x += SIZE + 20;
        const id = uid("p");
        const make = (sex) => () => { data.people.push({ id, sex, name: "", age: "", deceased: false, target: false, ill: false, household: false, caregiver: false, relation: "", note: "", x: pos.x, y: pos.y }); sel = id; };
        applyWithOptions("認成", cands.map((c) => ({ label: { F: "女 ○", M: "男 □", U: "三角 △" }[c.type], apply: make(c.type) })), pos, sure);
        return true;
      }

      // 畫在人物裡的記號
      const host = personAt(a, 2) && personAt(a, 2) === personAt(z, 2) && b.w < SIZE * 1.6 && b.h < SIZE * 1.6 ? personAt(a, 2) : null;
      if (host) {
        const now = Date.now();
        const p = byId(data.people, host.id);
        if (lastMark && lastMark.id === host.id && now - lastMark.t < 4000 && strokeCrosses(pts, lastMark.a, lastMark.z)) {
          lastMark = null;
          data = JSON.parse(history.pop()); // 第一撇先套用了「疾病」，改成過世：回到第一撇之前重來
          applyWithOptions("認成", [
            { label: "已過世 ×", apply: () => { byId(data.people, host.id).deceased = true; } },
            { label: "疾病或身障", apply: () => { byId(data.people, host.id).ill = true; } },
            { label: "取消", apply: () => {} },
          ], p, true);
          return true;
        }
        lastMark = { id: host.id, t: now, a, z };
        applyWithOptions("認成", [
          { label: "疾病或身障 ／", apply: () => { byId(data.people, host.id).ill = true; } },
          { label: "已過世 ×", apply: () => { byId(data.people, host.id).deceased = true; } },
          { label: "取消", apply: () => {} },
        ], p, false);
        return true;
      }

      // 在伴侶線上畫一撇或兩撇
      const crossed = !personAt(a, 6) && !personAt(z, 6) && b.diag < 70 ? partnerCrossed(pts) : null;
      if (crossed) {
        const nowT = Date.now();
        const second = lastMark && lastMark.partner === crossed.id && nowT - lastMark.t < 4000;
        const xMark = second && strokeCrosses(pts, lastMark.a, lastMark.z);
        lastMark = { partner: crossed.id, t: nowT, a, z };
        const set = (t) => () => { byId(data.partners, crossed.id).type = t; };
        const order = xMark ? ["widowed", "divorced", "separated"] : second ? ["divorced", "separated", "widowed"] : ["separated", "divorced", "widowed"];
        applyWithOptions("伴侶關係改成", order.map((t) => ({ label: LABEL.partner[t], apply: set(t) })).concat([{ label: "婚姻", apply: set("marriage") }]),
          partnerGeom(data, crossed).mid, !!xMark || second);
        return true;
      }

      // 連線：兩端碰到人物或伴侶線
      const pa = personAt(a, 22), pz = personAt(z, 22);
      const ln = Recog.line(pts);
      if (pa && pz && pa.id !== pz.id) {
        const mid = { x: (pa.x + pz.x) / 2, y: (pa.y + pz.y) / 2 };
        const addPartner = (type) => () => data.partners.push({ id: uid("m"), a: pa.id, b: pz.id, type });
        const upper = pa.y <= pz.y ? pa : pz, lower = upper === pa ? pz : pa;
        const addChild = (type) => () => data.children.push({ id: uid("k"), parent: upper.id, child: lower.id, type });
        const addEmo = (type, from, to) => () => data.emotions.push({ id: uid("e"), a: (from || pa).id, b: (to || pz).id, type });
        let opts, sure;
        if (ln.zig) {
          opts = [{ label: "衝突", apply: addEmo("conflict") },
            { label: "暴力（畫線方向：施暴→受害）", apply: addEmo("violence") },
            { label: "暴力（反方向）", apply: addEmo("violence", pz, pa) },
            { label: "斷絕往來", apply: addEmo("cutoff") }];
          sure = true;
        } else if (ln.angle < 25 && Math.abs(pa.y - pz.y) < ROW / 2) {
          const hasPartner = data.partners.some((r) => [r.a, r.b].includes(pa.id) && [r.a, r.b].includes(pz.id));
          opts = [{ label: "婚姻", apply: addPartner("marriage") }, { label: "同居", apply: addPartner("cohabit") },
            { label: "親近", apply: addEmo("close") }, { label: "過度緊密", apply: addEmo("very_close") }, { label: "疏遠", apply: addEmo("distant") }];
          if (hasPartner) opts.push(opts.shift(), opts.shift());
          sure = false;
        } else if (Math.abs(pa.y - pz.y) >= ROW / 2) {
          opts = [{ label: "親子（親生）", apply: addChild("birth") }, { label: "收養", apply: addChild("adopted") }, { label: "寄養", apply: addChild("foster") },
            { label: "親近", apply: addEmo("close") }, { label: "疏遠", apply: addEmo("distant") }];
          sure = ln.angle > 50;
        } else {
          opts = [{ label: "親近", apply: addEmo("close") }, { label: "婚姻", apply: addPartner("marriage") }, { label: "疏遠", apply: addEmo("distant") }];
          sure = false;
        }
        applyWithOptions("這條線是", opts, mid, sure);
        return true;
      }
      // 從伴侶線往下畫到子女
      const fromPartner = partnerNear(a) || partnerNear(z);
      const kid = partnerNear(a) ? pz : pa;
      if (fromPartner && kid && ![fromPartner.a, fromPartner.b].includes(kid.id)) {
        const add = (type) => () => data.children.push({ id: uid("k"), parent: fromPartner.id, child: kid.id, type });
        applyWithOptions("子女", [{ label: "親生", apply: add("birth") }, { label: "收養", apply: add("adopted") }, { label: "寄養", apply: add("foster") }], kid, true);
        return true;
      }
      return false;
    }

    // 一組多筆畫：先看是不是「只有多筆才成立」的符號，否則接成一筆，照單筆的規則辨識最終形狀
    function onGroupGeno(strokes) {
      if (strokes.length === 1) return onStrokeGeno(strokes[0]);
      const all = strokes.flat(), b = bbox(all);
      const a0 = strokes[0][0], zN = strokes[strokes.length - 1][strokes[strokes.length - 1].length - 1];

      // 人物裡的記號：兩筆交叉＝過世
      const host = data.people.find((q) => Recog.allInside(strokes, q.x, q.y, SIZE / 2 + 6));
      if (host) {
        const x = Recog.isX(strokes);
        lastMark = null;
        applyWithOptions("認成", (x ? ["dead", "ill"] : ["ill", "dead"]).map((k) => k === "dead"
          ? { label: "已過世 ×", apply: () => { byId(data.people, host.id).deceased = true; } }
          : { label: "疾病或身障", apply: () => { byId(data.people, host.id).ill = true; } }).concat([{ label: "取消", apply: () => {} }]), host, x);
        return true;
      }

      // 伴侶線上的短撇：一撇分居、兩撇離婚、交叉成 X＝喪偶
      if (b.diag < 80 && !personAt(a0, 6) && !personAt(zN, 6)) {
        const crossed = data.partners.find((r) => strokes.every((s) => partnerCrossed(s) === r));
        if (crossed) {
          const x = Recog.isX(strokes);
          const order = x ? ["widowed", "divorced", "separated"] : strokes.length >= 2 ? ["divorced", "separated", "widowed"] : ["separated", "divorced", "widowed"];
          const set = (t) => () => { byId(data.partners, crossed.id).type = t; };
          applyWithOptions("伴侶關係改成", order.map((t) => ({ label: LABEL.partner[t], apply: set(t) })).concat([{ label: "婚姻", apply: set("marriage") }]),
            partnerGeom(data, crossed).mid, true);
          return true;
        }
      }

      // 兩人之間兩三條平行線＝親近、過度緊密
      const n = Recog.parallel(strokes);
      if (n) {
        const ends = strokes.map((s) => [personAt(s[0], 24), personAt(s[s.length - 1], 24)]);
        const [pa, pz] = ends[0];
        if (pa && pz && pa !== pz && ends.every(([x, y]) => (x === pa && y === pz) || (x === pz && y === pa))) {
          const add = (type) => () => data.emotions.push({ id: uid("e"), a: pa.id, b: pz.id, type });
          const opts = n >= 3 ? [["very_close", "過度緊密 ≡"], ["close", "親近 ="]] : [["close", "親近 ="], ["very_close", "過度緊密 ≡"]];
          applyWithOptions("這幾條線是", opts.map(([t, l]) => ({ label: l, apply: add(t) })), { x: (pa.x + pz.x) / 2, y: (pa.y + pz.y) / 2 }, true);
          return true;
        }
      }

      // 好幾小段排成一條線＝虛線：疏遠、同居，或往下的虛線＝收養
      const dash = Recog.dashed(strokes);
      if (dash) {
        const pa = personAt(dash.a, 24), pz = personAt(dash.z, 24), fromPartner = partnerNear(dash.a) || partnerNear(dash.z);
        if (pa && pz && pa !== pz) {
          const vertical = Math.abs(pa.y - pz.y) >= ROW / 2, upper = pa.y <= pz.y ? pa : pz, lower = upper === pa ? pz : pa;
          const emo = { label: "疏遠（虛線）", apply: () => data.emotions.push({ id: uid("e"), a: pa.id, b: pz.id, type: "distant" }) };
          const coh = { label: "同居", apply: () => data.partners.push({ id: uid("m"), a: pa.id, b: pz.id, type: "cohabit" }) };
          const adopt = { label: "收養", apply: () => data.children.push({ id: uid("k"), parent: upper.id, child: lower.id, type: "adopted" }) };
          applyWithOptions("這條虛線是", vertical ? [adopt, emo] : [emo, coh], { x: (pa.x + pz.x) / 2, y: (pa.y + pz.y) / 2 }, !vertical);
          return true;
        }
        const kid = fromPartner && (partnerNear(dash.a) ? pz : pa);
        if (kid && ![fromPartner.a, fromPartner.b].includes(kid.id)) {
          const add = (type) => () => data.children.push({ id: uid("k"), parent: fromPartner.id, child: kid.id, type });
          applyWithOptions("子女", [{ label: "收養", apply: add("adopted") }, { label: "寄養", apply: add("foster") }, { label: "親生", apply: add("birth") }], kid, true);
          return true;
        }
      }

      // 其他：接成一筆，辨識最終形狀（四筆方形、兩段圓、三筆三角、斷掉的連線或鋸齒）
      return onStrokeGeno(Recog.chain(strokes));
    }

    function onGroupEco(strokes) {
      if (strokes.length === 1) return onStrokeEco(strokes[0]);
      const touches = (s) => {
        const a = s[0], z = s[s.length - 1];
        return (inCenter(a) && systemAt(z)) || (inCenter(z) && systemAt(a)) || null;
      };
      const n = Recog.parallel(strokes);
      const sys = n && touches(strokes[0]);
      if (sys && strokes.every((st) => touches(st) === sys)) {
        const set = (link) => () => { byId(data.systems, sys.id).link = link; };
        applyWithOptions(`與「${sys.name}」的關係`, [{ label: "強（多條線）", apply: set("strong") }, { label: "普通", apply: set("normal") }], { x: (sys.x + ECO.cx) / 2, y: (sys.y + ECO.cy) / 2 }, true);
        return true;
      }
      const dash = Recog.dashed(strokes);
      const ds = dash && ((inCenter(dash.a) && systemAt(dash.z)) || (inCenter(dash.z) && systemAt(dash.a)));
      if (ds) {
        const set = (link) => () => { byId(data.systems, ds.id).link = link; };
        applyWithOptions(`與「${ds.name}」的關係`, [{ label: "薄弱（虛線）", apply: set("weak") }, { label: "普通", apply: set("normal") }], { x: (ds.x + ECO.cx) / 2, y: (ds.y + ECO.cy) / 2 }, true);
        return true;
      }
      return onStrokeEco(Recog.chain(strokes));
    }

    function onStrokeEco(pts) {
      const b = bbox(pts);
      if (b.diag < 8) return false;
      const a = pts[0], z = pts[pts.length - 1];
      if (Recog.isClosed(pts) && !inCenter({ x: b.cx, y: b.cy }) && !systemAt({ x: b.cx, y: b.cy })) {
        const id = uid("s");
        const at = { x: Math.round(b.cx / GRID) * GRID, y: Math.round(b.cy / GRID) * GRID };
        const add = (cat) => () => { data.systems.push({ id, name: "未命名", cat, link: "none", flow: "none", note: "", x: at.x, y: at.y }); sel = id; };
        applyWithOptions("新增外部系統", [{ label: "正式系統", apply: add("formal") }, { label: "非正式系統", apply: add("informal") }], at, true);
        openPanel();
        return true;
      }
      const s = (inCenter(a) && systemAt(z)) || (inCenter(z) && systemAt(a));
      if (s) {
        const ln = Recog.line(pts);
        const set = (link, flow) => () => { const x = byId(data.systems, s.id); x.link = link; if (flow) x.flow = flow; };
        const towardFamily = inCenter(z);
        let opts;
        if (ln.zig) opts = [{ label: "壓力或衝突", apply: set("stress") }, { label: "普通", apply: set("normal") }];
        else if (s.link === "normal" || s.link === "strong") opts = [{ label: "強（再畫一條＝更強）", apply: set("strong") }, { label: "普通", apply: set("normal") }];
        else opts = [{ label: "普通", apply: set("normal") }, { label: "強", apply: set("strong") }, { label: "薄弱", apply: set("weak") }];
        opts.push({ label: towardFamily ? "資源流向案家 →" : "案家付出 →", apply: () => { set(s.link === "none" ? "normal" : s.link)(); byId(data.systems, s.id).flow = towardFamily ? "to_family" : "to_system"; } });
        applyWithOptions(`與「${s.name}」的關係`, opts, { x: (s.x + ECO.cx) / 2, y: (s.y + ECO.cy) / 2 }, !!ln.zig || s.link !== "none");
        return true;
      }
      return false;
    }

    // ---------- 手繪
    let stroke = null, ink = null, drag = null;
    svg.addEventListener("pointerdown", (e) => {
      if (!editable) {
        const hit = e.target.closest(".gm-hit");
        sel = hit ? hit.dataset.id : null; draw(); openPanel(); return;
      }
      svg.setPointerCapture(e.pointerId);
      const p = toSvg(e);
      if (tool === "move") {
        const hit = e.target.closest(".gm-hit");
        sel = hit ? hit.dataset.id : null;
        const obj = sel && (byId(data.people, sel) || byId(data.systems, sel));
        if (obj && ["person", "system"].includes(hit.dataset.kind)) { snapshot(); drag = { obj, dx: p.x - obj.x, dy: p.y - obj.y, moved: false }; }
        draw(); openPanel();
        return;
      }
      hideChips();
      clearTimeout(groupTimer);
      if (group.length && !nearGroup(p)) finishGroup(); // 畫到別處：前一組先辨識
      stroke = [p];
      ink = el("polyline", { class: "gm-ink", points: `${p.x},${p.y}` }, svg);
    });
    svg.addEventListener("pointermove", (e) => {
      const p = toSvg(e);
      if (drag) {
        drag.obj.x = Math.round((p.x - drag.dx) / GRID) * GRID;
        drag.obj.y = Math.round((p.y - drag.dy) / GRID) * GRID;
        drag.moved = true; draw(); return;
      }
      if (!stroke) return;
      const last = stroke[stroke.length - 1];
      if (dist(last, p) < 2) return;
      stroke.push(p);
      ink.setAttribute("points", stroke.map((q) => `${q.x},${q.y}`).join(" "));
    });
    const end = () => {
      if (drag) {
        if (byId(data.people, drag.obj.id) && view === "geno") Object.assign(drag.obj, snap(drag.obj));
        if (!drag.moved) history.pop();
        drag = null; draw(); return;
      }
      if (!stroke) return;
      const pts = stroke;
      stroke = null;
      if (pts.length < 3) { if (ink) ink.remove(); return; }
      group.push(pts); groupInk.push(ink); ink = null;
      clearTimeout(groupTimer);
      groupTimer = setTimeout(finishGroup, GROUP_WAIT);
    };

    // ---------- 筆畫分組：同一個符號常分好幾筆畫，停筆一下（或畫到別處）才一起辨識
    const GROUP_WAIT = 900;
    let group = [], groupInk = [], groupTimer = null;
    function nearGroup(p) {
      const b = bbox(group.flat());
      return p.x > b.x1 - 30 && p.x < b.x2 + 30 && p.y > b.y1 - 30 && p.y < b.y2 + 30;
    }
    function finishGroup() {
      clearTimeout(groupTimer);
      if (!group.length) return;
      const strokes = group;
      groupInk.forEach((n) => n && n.remove());
      group = []; groupInk = [];
      const ok = view === "geno" ? onGroupGeno(strokes) : onGroupEco(strokes);
      if (!ok) say(strokes.length > 1 ? `這 ${strokes.length} 筆沒有認出來：可以重畫，或改用「選取」點人物修改` : "這一筆沒有認出來：畫圈或方新增成員，或從一個人畫到另一個人連線");
      else { say(""); openPanel(); }
    }
    svg.addEventListener("pointerup", end);
    svg.addEventListener("pointercancel", end);

    // ---------- 右側的編輯面板：點選人物、線或外部系統後修改內容
    function field(labelText, input) {
      const w = document.createElement("label");
      w.className = "gm-field";
      const s = document.createElement("span");
      s.textContent = labelText;
      w.append(s, input);
      return w;
    }
    function input(obj, key, type, extra) {
      const i = document.createElement("input");
      i.type = type || "text";
      Object.assign(i, extra || {});
      if (i.type === "checkbox") { i.checked = !!obj[key]; i.addEventListener("change", () => { snapshot(); obj[key] = i.checked; if (key === "target" && i.checked) data.people.forEach((x) => { if (x !== obj) x.target = false; }); draw(); }); } else {
        i.value = obj[key] ?? "";
        i.addEventListener("focus", () => snapshot(), { once: true });
        i.addEventListener("input", () => { obj[key] = i.value; draw(); });
      }
      if (!editable) i.disabled = true;
      return i;
    }
    function select(obj, key, options) {
      const s = document.createElement("select");
      for (const [v, t] of Object.entries(options)) { const o = document.createElement("option"); o.value = v; o.textContent = t; s.appendChild(o); }
      s.value = obj[key];
      s.disabled = !editable;
      s.addEventListener("change", () => { snapshot(); obj[key] = s.value; draw(); });
      return s;
    }
    function openPanel() {
      if (!panel) return;
      panel.innerHTML = "";
      const h = document.createElement("h3");
      const kind = sel && (byId(data.people, sel) ? "person" : byId(data.partners, sel) ? "partner" : byId(data.children, sel) ? "child" : byId(data.emotions, sel) ? "emotion" : byId(data.systems, sel) ? "system" : null);
      if (!kind) {
        h.textContent = view === "geno" ? "怎麼畫" : "怎麼畫生態圖";
        panel.appendChild(h);
        const ul = document.createElement("ul");
        ul.className = "gm-help";
        (view === "geno" ? ["畫圈＝女、畫方＝男、畫三角＝懷孕或性別不詳", "從一個人畫到另一個人：橫線＝婚姻或關係、直線＝親子、鋸齒＝衝突、兩三條平行線＝親近、虛線＝疏遠或同居", "從伴侶線往下畫到孩子＝這段婚姻的子女", "在人物裡畫一撇＝疾病或身障，畫 X＝過世", "在伴侶線上畫一撇＝分居、兩撇＝離婚", "把一個人框起來＝案主，把幾個人圈起來＝同住", "可以分好幾筆畫（例如方形畫四筆、X 畫兩筆、虛線畫好幾小段），停筆約 1 秒才會一起辨識", "改成「選取」可以拖動位置、點人物填姓名年齡"]
          : ["在外圍畫圈＝新增一個外部系統", "從中間的案家畫到系統：直線＝有往來、鋸齒＝壓力，再畫一條＝更強", "從系統畫向案家＝資源流向案家", "畫兩三條平行線＝強、畫好幾小段虛線＝薄弱", "點系統可以改名稱、強弱與資源內容"]).forEach((t) => { const li = document.createElement("li"); li.textContent = t; ul.appendChild(li); });
        panel.appendChild(ul);
        if (editable) panel.appendChild(field("資料提供者", input(data, "informant", "text", { placeholder: "例如：阿嬤口述" })));
        return;
      }
      const obj = byId(data[{ person: "people", partner: "partners", child: "children", emotion: "emotions", system: "systems" }[kind]], sel);
      h.textContent = { person: "成員", partner: "伴侶關係", child: "親子關係", emotion: "關係線", system: "外部系統" }[kind];
      panel.appendChild(h);
      if (kind === "person") {
        panel.append(field("與案主關係", input(obj, "relation", "text", { placeholder: "例如：母、外婆" })), field("姓名", input(obj, "name")),
          field("年齡", input(obj, "age", "text", { inputMode: "numeric", placeholder: "歲" })), field("性別", select(obj, "sex", LABEL.sex)),
          field("註記", input(obj, "note", "text", { placeholder: "例如：中低、身障中度、在監" })));
        const row = document.createElement("div");
        row.className = "gm-checks";
        [["target", "案主"], ["household", "同住"], ["caregiver", "主要照顧者"], ["deceased", "已過世"], ["ill", "疾病或身障"]].forEach(([k, t]) => row.appendChild(field(t, input(obj, k, "checkbox"))));
        panel.appendChild(row);
      } else if (kind === "partner") panel.appendChild(field("狀態", select(obj, "type", LABEL.partner)));
      else if (kind === "child") panel.appendChild(field("類型", select(obj, "type", LABEL.child)));
      else if (kind === "emotion") {
        panel.appendChild(field("關係", select(obj, "type", LABEL.emotion)));
        if (obj.type === "violence" && editable) {
          const sw = document.createElement("button");
          sw.type = "button"; sw.className = "btn small ghost"; sw.textContent = "箭頭反過來（施暴者 → 受害者）";
          sw.addEventListener("click", () => { snapshot(); [obj.a, obj.b] = [obj.b, obj.a]; draw(); });
          panel.appendChild(sw);
        }
      } else {
        panel.append(field("名稱", input(obj, "name", "text", { placeholder: "例如：國中輔導室" })), field("類別", select(obj, "cat", LABEL.cat)),
          field("關係", select(obj, "link", LABEL.link)), field("資源方向", select(obj, "flow", LABEL.flow)),
          field("資源內容", input(obj, "note", "text", { placeholder: "例如：每月低收補助" })));
      }
      if (editable) {
        const del = document.createElement("button");
        del.type = "button"; del.className = "btn small ghost mt-1"; del.textContent = "刪除";
        del.addEventListener("click", () => {
          snapshot();
          if (kind === "person") {
            const gone = new Set([sel]);
            data.partners = data.partners.filter((r) => { const k = r.a === sel || r.b === sel; if (k) gone.add(r.id); return !k; });
            data.children = data.children.filter((r) => !gone.has(r.parent) && !gone.has(r.child));
            data.emotions = data.emotions.filter((r) => !gone.has(r.a) && !gone.has(r.b));
            data.people = data.people.filter((x) => x.id !== sel);
          } else if (kind === "partner") {
            data.children = data.children.filter((r) => r.parent !== sel);
            data.partners = data.partners.filter((x) => x.id !== sel);
          } else {
            const key = { child: "children", emotion: "emotions", system: "systems" }[kind];
            data[key] = data[key].filter((x) => x.id !== sel);
          }
          sel = null; hideChips(); draw(); openPanel();
        });
        panel.appendChild(del);
      }
    }

    // ---------- 工具列
    root.querySelectorAll("[data-view]").forEach((b) => b.addEventListener("click", () => {
      finishGroup();
      view = b.dataset.view; sel = null; hideChips();
      root.querySelectorAll("[data-view]").forEach((x) => x.classList.toggle("is-on", x === b));
      draw(); openPanel();
    }));
    root.querySelectorAll("[data-tool]").forEach((b) => b.addEventListener("click", () => {
      tool = b.dataset.tool; hideChips();
      root.querySelectorAll("[data-tool]").forEach((x) => x.classList.toggle("is-on", x === b));
      svg.classList.toggle("is-move", tool === "move");
    }));
    const undoBtn = root.querySelector("[data-act='undo']");
    if (undoBtn) undoBtn.addEventListener("click", () => {
      if (!history.length) return;
      data = JSON.parse(history.pop()); sel = null; hideChips(); draw(); openPanel();
    });
    const saveBtn = root.querySelector("[data-act='save']");
    if (saveBtn) saveBtn.addEventListener("click", async () => {
      finishGroup();
      saveBtn.disabled = true;
      try {
        const r = await fetch(root.dataset.saveUrl, {
          method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": typeof csrfToken === "function" ? csrfToken() : "" },
          body: JSON.stringify(Object.assign({}, data, { photo_id: photoId })),
        });
        const j = await r.json();
        if (!j.ok) { say(j.error); saveBtn.disabled = false; return; }
        dirty = false;
        window.location = j.url;
      } catch (err) {
        say("存檔失敗，請確認網路後再試一次"); saveBtn.disabled = false;
      }
    });
    // ---------- 拍照辨識：先在手機上把照片縮小（最長邊 1600px），再交給本機 Ollama 看圖
    let photoId = "";
    const photoInput = root.querySelector("[data-act='photo']");
    function shrink(file) {
      return new Promise((resolve) => {
        const img = new Image();
        img.onload = () => {
          const k = Math.min(1, 1600 / Math.max(img.width, img.height));
          const c = document.createElement("canvas");
          c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
          c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
          URL.revokeObjectURL(img.src);
          c.toBlob((b) => resolve(b || file), "image/jpeg", 0.85);
        };
        img.onerror = () => resolve(file);
        img.src = URL.createObjectURL(file);
      });
    }
    if (photoInput) photoInput.addEventListener("change", async () => {
      const file = photoInput.files[0];
      photoInput.value = "";
      if (!file) return;
      if (data.people.length && !window.confirm("辨識結果會取代目前畫布上的圖（存檔前都可以按「復原」回來），要繼續嗎？")) return;
      const label = photoInput.closest("label");
      label.classList.add("is-busy");
      say("辨識中⋯ 本機 AI 看圖需要一點時間，請稍候");
      try {
        const fd = new FormData();
        fd.append("photo", await shrink(file), "genogram.jpg");
        const r = await fetch(photoInput.dataset.url, { method: "POST", body: fd, headers: { "X-CSRFToken": typeof csrfToken === "function" ? csrfToken() : "" } });
        const j = await r.json();
        if (!j.ok) { say(j.error); return; }
        snapshot();
        data = Object.assign({ people: [], partners: [], children: [], emotions: [], systems: [], informant: "" }, j.data);
        photoId = j.photo_id;
        sel = null; view = "geno";
        root.querySelectorAll("[data-view]").forEach((x) => x.classList.toggle("is-on", x.dataset.view === "geno"));
        const unsure = data.people.filter((p) => (p.note || "").startsWith("（請確認）")).length;
        offer(`已用${j.mode}辨識：成員 ${data.people.length} 位、外部系統 ${data.systems.length} 個${unsure ? `，有 ${unsure} 位看不清楚（註記寫「請確認」）` : ""}。AI 可能認錯，請點人物逐一確認後再存檔。`,
          [{ label: "保留辨識結果", apply: () => { data = JSON.parse(JSON.stringify(j.data)); photoId = j.photo_id; } }, { label: "不要，回到原本的圖", apply: () => { photoId = ""; } }],
          null, true);
        chips.classList.add("is-unsure");
        draw(); openPanel(); say("");
      } catch (err) {
        say("上傳失敗，請確認網路後再試一次");
      } finally {
        label.classList.remove("is-busy");
      }
    });

    window.addEventListener("beforeunload", (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });

    draw(); openPanel();
    return { get data() { return data; }, set view(v) { view = v; draw(); }, draw };
  }

  // 只顯示、不編輯的小圖（訪視紀錄最上面用）
  function renderStatic(svg, data, which) {
    svg.setAttribute("viewBox", `0 0 ${VIEW.w} ${VIEW.h}`);
    (which === "eco" ? renderEcomap : renderGenogram)(svg, Object.assign({ people: [], partners: [], children: [], emotions: [], systems: [] }, data), null);
    // 小圖只框住有畫東西的範圍，不留整張畫布的空白
    try {
      const b = svg.querySelector(".gm-layer").getBBox();
      if (b.width && b.height) svg.setAttribute("viewBox", `${b.x - 24} ${b.y - 16} ${b.width + 48} ${b.height + 32}`);
      svg.style.aspectRatio = `${b.width + 48} / ${b.height + 32}`;
    } catch (e) { /* 沒顯示在畫面上時量不到大小，就用整張畫布 */ }
  }

  window.Genogram = { Recog, mount, renderStatic, LABEL };
  document.querySelectorAll("[data-genogram]").forEach((root) => { root.genogram = mount(root); });
  document.querySelectorAll("svg[data-genogram-static]").forEach((svg) => {
    renderStatic(svg, JSON.parse(svg.dataset.genogramStatic), svg.dataset.which);
  });
})();
