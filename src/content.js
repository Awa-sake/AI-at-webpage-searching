// Content script: 采集页面/选区 + 悬浮窗 UI（Shadow DOM 隔离样式）
(() => {
  if (window.__AF_LOADED__) return;
  window.__AF_LOADED__ = true;
  document.documentElement.setAttribute("data-af-ready", "1");

  const MAX_CHARS = 6000;
  let host = null;
  let shadow = null;
  let ui = null;
  let port = null;
  let streaming = false;
  let lastAsk = null;
  let expertOn = false;

  /* ---------------- 文本采集 ---------------- */

  const DROP = "script,style,noscript,svg,canvas,iframe,nav,header,footer,aside,form,button,select";

  function cleanText(s) {
    return (s || "")
      .replace(/\r/g, "")
      .replace(/[ \t\u00a0]+/g, " ")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  function pageText() {
    const clone = document.body.cloneNode(true);
    clone.querySelectorAll(DROP).forEach((n) => n.remove());
    let text = cleanText(clone.innerText || clone.textContent || "");
    if (text.length > MAX_CHARS) {
      // 优先保留题干特征段落
      const blocks = text.split(/\n{2,}/);
      const scored = blocks.map((b, i) => ({
        b,
        i,
        s: (/[（(]?\s*[A-DＡ-Ｄ][.、．)）]/.test(b) ? 2 : 0) +
           (/[？?]|下列|以下|计算|求|简述|解释|判断|选择|填空|正确|错误/.test(b) ? 2 : 0) +
           Math.min(b.length / 400, 1)
      }));
      scored.sort((x, y) => y.s - x.s || x.i - y.i);
      let out = "";
      for (const it of scored) {
        if ((out + it.b).length > MAX_CHARS) continue;
        out += it.b + "\n\n";
      }
      text = out.trim() || text.slice(0, MAX_CHARS);
    }
    return text;
  }

  function selectionText() {
    const s = String(window.getSelection() || "").trim();
    return s.length > 1 ? cleanText(s) : "";
  }

  function title() {
    return cleanText(document.title || location.hostname).slice(0, 120);
  }

  /* ---------------- Markdown + LaTeX 渲染 ---------------- */

  const KATEX = (typeof katex !== "undefined") ? katex : null;
  const HLJS = (typeof hljs !== "undefined") ? hljs : null;
  const AF_VERSION = (() => {
    try {
      return chrome.runtime.getManifest().version;
    } catch {
      return "?";
    }
  })();

  function esc(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  /* ---------------- 分区渲染（sheet 式标签页） ---------------- */

  let activeSec = 0;          // 当前选中的分区
  let userPickedTab = false;  // 用户手动点过标签后，不再自动跟随
  let lastAnswerText = "";    // 完整答案原文，供复制/重渲染
  let activeSub = {};         // 每个分区当前选中的子项：{ key: index }
  let openMenu = null;        // 当前展开的下拉菜单：分区 key 或 null

  // 顶层只认这五个分区；模型换名字或多写小标题都不会变成顶层标签
  const SECTION_DEFS = [
    { key: "points",    label: "考点解析",     re: /考点|考查点|考什么/ },
    { key: "knowledge", label: "知识点呈现",   re: /知识点|知识呈现|知识讲解|知识梳理|核心知识|知识/ },
    { key: "solution",  label: "详细解答",     re: /详细解答|解答|解题|详解|求解过程/ },
    { key: "pitfalls",  label: "易错点与验证", re: /易错|易混|验证|检验/ },
    { key: "extension", label: "延伸",         re: /延伸|拓展|变式|举一反三/ }
  ];

  /** 去掉标题前的序号 / 强调符号：「一、」「1.」「（1）」「**」 */
  function cleanHeading(t) {
    return String(t)
      .replace(/^[\s#>*`]+|[\s*`]+$/g, "")
      .replace(/^[（(]?[一二三四五六七八九十\dA-Da-d]+[)）、.．:：]\s*/, "")
      .trim();
  }

  /** 把模型写的标题归到五个规范分区之一；认不出返回 null */
  function canonicalKey(title) {
    const t = cleanHeading(title);
    for (const d of SECTION_DEFS) if (d.re.test(t)) return d.key;
    return null;
  }

  /** 从「**名称**：正文」或「名称：正文」里拆出标题与正文 */
  function extractItemTitle(rest) {
    const r = String(rest || "").trim();
    let m = r.match(/^\*\*(.+?)\*\*\s*[:：]?\s*(.*)$/);
    if (m) return { title: cleanHeading(m[1]), body: m[2] || "" };
    m = r.match(/^([^：:，,。；;！？!?\n]{1,24})[：:]\s*(.*)$/);
    if (m) return { title: cleanHeading(m[1]), body: m[2] || "" };
    if (r.length <= 28) return { title: cleanHeading(r), body: "" };
    return { title: cleanHeading(r).slice(0, 16), body: r };
  }

  /** 子标题（### / ####）→ 子项 */
  function splitBySubHeadings(body) {
    const lines = body.split(/\r?\n/);
    const heads = [];
    for (let i = 0; i < lines.length; i++) {
      const m = lines[i].match(/^\s{0,3}(#{3,6})\s+(.+?)\s*$/);
      if (m) heads.push({ line: i, level: m[1].length, title: m[2].trim() });
    }
    if (heads.length < 2) return null;
    const minL = Math.min(...heads.map((h) => h.level));
    const top = heads.filter((h) => h.level === minL);
    if (top.length < 2) return null;
    const intro = lines.slice(0, top[0].line).join("\n").trim();
    const items = top.map((h, i) => {
      const start = h.line + 1;
      const end = i + 1 < top.length ? top[i + 1].line : lines.length;
      const info = extractItemTitle(cleanHeading(h.title));
      const rest = lines.slice(start, end).join("\n").trim();
      return { title: info.title, body: [info.body, rest].filter(Boolean).join("\n").trim() };
    });
    return { intro, items };
  }

  /** 编号 / 圈号 / 字母标号 → 子项（只取最外层缩进） */
  function splitByMarkers(body, kinds) {
    const lines = body.split(/\r?\n/);
    const res = [];
    for (const kind of kinds) {
      if (kind === "num") res.push(/^(\s{0,3})(?:\d+[.、)）](?!\d)|[（(]\d+[)）])\s*(.*)$/);
      else if (kind === "circle") res.push(/^(\s{0,3})[①②③④⑤⑥⑦⑧⑨⑩]\s*(.*)$/);
      else if (kind === "letter") res.push(/^(\s{0,3})(?:[A-Da-d][.、)）](?!\w)|[（(][A-Da-d][)）])\s*(.*)$/);
    }
    if (!res.length) return null;
    const hits = [];
    for (let i = 0; i < lines.length; i++) {
      for (const re of res) {
        const m = lines[i].match(re);
        if (m) { hits.push({ line: i, indent: m[1].length, rest: m[2] }); break; }
      }
    }
    if (hits.length < 2) return null;
    const minIndent = Math.min(...hits.map((h) => h.indent));
    const top = hits.filter((h) => h.indent === minIndent);
    if (top.length < 2) return null;
    const intro = lines.slice(0, top[0].line).join("\n").trim();
    const items = top.map((h, i) => {
      const start = h.line + 1;
      const end = i + 1 < top.length ? top[i + 1].line : lines.length;
      const info = extractItemTitle(h.rest);
      const rest = lines.slice(start, end).join("\n").trim();
      return { title: info.title, body: [info.body, rest].filter(Boolean).join("\n").trim() };
    });
    return { intro, items };
  }

  /** 知识点呈现：### 子标题 → 编号/圈号列表 → 粗体命名的无序列表 */
  function splitKnowledge(body) {
    let p = splitBySubHeadings(body);
    if (p && p.items.length >= 2) return p;
    p = splitByMarkers(body, ["num", "circle"]);
    if (p && p.items.length >= 2) return p;

    const lines = body.split(/\r?\n/);
    const hits = [];
    for (let i = 0; i < lines.length; i++) {
      const m = lines[i].match(/^(\s{0,3})[-*•]\s+\*\*(.+?)\*\*\s*[:：]?\s*(.*)$/);
      if (m) hits.push({ line: i, indent: m[1].length, title: m[2], rest: m[3] || "" });
    }
    if (hits.length < 2) return null;
    const minIndent = Math.min(...hits.map((h) => h.indent));
    const top = hits.filter((h) => h.indent === minIndent);
    if (top.length < 2) return null;
    const intro = lines.slice(0, top[0].line).join("\n").trim();
    const items = top.map((h, i) => {
      const start = h.line + 1;
      const end = i + 1 < top.length ? top[i + 1].line : lines.length;
      const rest = lines.slice(start, end).join("\n").trim();
      return { title: cleanHeading(h.title), body: [h.rest, rest].filter(Boolean).join("\n").trim() };
    });
    return { intro, items };
  }

  /** 详细解答：### 子标题 → 编号/圈号 → 字母标号（多小问） */
  function splitSolution(body) {
    let p = splitBySubHeadings(body);
    if (p && p.items.length >= 2) return p;
    p = splitByMarkers(body, ["num", "circle"]);
    if (p && p.items.length >= 2) return p;
    p = splitByMarkers(body, ["letter"]);
    if (p && p.items.length >= 2) return p;
    return null;
  }

  function splitSubItems(body, kind) {
    return kind === "knowledge" ? splitKnowledge(body) : splitSolution(body);
  }

  /**
   * 解析专家答案：
   * - 顶层只取五个规范分区，固定顺序；### 等子标题不作为顶层标签
   * - 知识点呈现 / 详细解答 内部再拆子项（知识点 / 小问）
   * 不足两个规范分区 → 返回 null（普通答案不显示标签）
   */
  function parseSections(text) {
    const lines = String(text || "").split(/\r?\n/);
    const heads = [];
    for (let i = 0; i < lines.length; i++) {
      const m = lines[i].match(/^\s{0,3}(#{1,6})\s+(.+?)\s*$/);
      if (m) heads.push({ line: i, level: m[1].length, title: m[2].trim() });
    }
    if (!heads.length) return null;

    const canon = heads.filter((h) => canonicalKey(h.title));
    if (canon.length < 2) return null;

    // 顶层：优先 1~2 级里的规范标题；若模型全用 ###，取规范标题里的最小级别
    let top = canon.filter((h) => h.level <= 2);
    if (top.length < 2) {
      const minL = Math.min(...canon.map((h) => h.level));
      top = canon.filter((h) => h.level === minL);
    }
    if (top.length < 2) return null;

    const pre = lines.slice(0, top[0].line).join("\n").trim();
    const byKey = {};
    const out = [];
    for (let i = 0; i < top.length; i++) {
      const h = top[i];
      const start = h.line + 1;
      const end = i + 1 < top.length ? top[i + 1].line : lines.length;
      const body = lines.slice(start, end).join("\n").trim();
      const key = canonicalKey(h.title);
      if (!key) continue;
      if (byKey[key]) { byKey[key].body += "\n\n" + body; continue; }
      const def = SECTION_DEFS.find((d) => d.key === key);
      const sec = { key, label: def.label, title: h.title, body, subs: [], intro: "" };
      byKey[key] = sec;
      out.push(sec);
    }
    if (out.length < 2) return null;

    out.sort((a, b) =>
      SECTION_DEFS.findIndex((d) => d.key === a.key) - SECTION_DEFS.findIndex((d) => d.key === b.key));
    if (pre) out[0].body = pre + "\n\n" + out[0].body;

    for (const s of out) {
      if (s.key !== "knowledge" && s.key !== "solution") continue;
      const parsed = splitSubItems(s.body, s.key);
      if (parsed) { s.intro = parsed.intro || ""; s.subs = parsed.items; }
    }
    return out;
  }

  function renderAnswer(text, streaming) {
    lastAnswerText = text;
    const secs = parseSections(text);
    if (!secs) {
      return mdToHtml(text) + (streaming ? `<span class="caret"></span>` : "");
    }
    // 流式时自动跟随最后一段；用户点过标签后固定在他选的那段
    if (!userPickedTab) activeSec = streaming ? secs.length - 1 : 0;
    if (activeSec >= secs.length) activeSec = secs.length - 1;
    if (activeSec < 0) activeSec = 0;
    const sec = secs[activeSec];

    const tabs = secs.map((s, i) => {
      const on = i === activeSec;
      const num = SECTION_DEFS.findIndex((d) => d.key === s.key) + 1;
      const hasSub = s.subs && s.subs.length > 1;
      const arrow = hasSub
        ? `<button class="tab-arrow${openMenu === s.key ? " open" : ""}" data-menu="${s.key}" title="展开${esc(s.label)}" aria-label="展开${esc(s.label)}">` +
          `<svg width="9" height="9" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 4l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></button>`
        : "";
      return `<span class="tabitem${on ? " on" : ""}${hasSub ? " has-arrow" : ""}">` +
        `<button class="tab${on ? " on" : ""}" data-tab="${i}" title="${esc(s.title)}">${num}. ${esc(s.label)}</button>${arrow}</span>`;
    }).join("");

    // 子项（知识点 / 小问）：默认第一个；流式时跟随最后一个
    const subs = sec.subs || [];
    let subIdx = 0;
    if (subs.length > 1) {
      subIdx = activeSub[sec.key] || 0;
      if (streaming && !userPickedTab) subIdx = subs.length - 1;
      if (subIdx >= subs.length) subIdx = subs.length - 1;
      // 注意：自动跟随不写回 activeSub，否则用户第一次点开标签会停在最后一项
    }

    let bodyHtml;
    if (subs.length > 1) {
      const sub = subs[subIdx];
      const tag = sec.key === "solution" ? String.fromCharCode(65 + subIdx) : String(subIdx + 1);
      bodyHtml = (sec.intro ? `<div class="subintro">${mdToHtml(sec.intro)}</div>` : "") +
        `<div class="subhead"><span class="subtag">${tag}</span><span>${esc(sub.title || "")}</span></div>` +
        mdToHtml(sub.body);
    } else {
      bodyHtml = mdToHtml(sec.body);
    }
    const isLast = activeSec === secs.length - 1;
    if (streaming && isLast) bodyHtml += `<span class="caret"></span>`;

    let menu = "";
    if (openMenu) {
      const ms = secs.find((s) => s.key === openMenu);
      if (ms && ms.subs && ms.subs.length > 1) {
        const items = ms.subs.map((sub, i) => {
          const tag = ms.key === "solution" ? String.fromCharCode(65 + i) : String(i + 1);
          const on = ms.key === sec.key && i === subIdx;
          return `<button class="subitem${on ? " on" : ""}" data-sub="${i}">` +
            `<span class="subtag">${tag}</span><span class="subtitle">${esc(sub.title || ("第 " + (i + 1) + " 项"))}</span></button>`;
        }).join("");
        menu = `<div class="submenu" role="menu"><div class="submenu-title">${esc(ms.label)} · 共 ${ms.subs.length} 项</div>${items}</div>`;
      }
    }

    return `<div class="tabwrap">` +
      `<div class="tabs">${tabs}</div>` +
      `<div class="tabslider" hidden><div class="thumb"></div></div>` +
      `${menu}</div>` +
      `<div class="tabpane">${bodyHtml}</div>`;
  }

  /** 更新标签条滑块（溢出时才显示） */
  function updateTabSlider(root) {
    const box = root || (ui && ui.out && ui.out.querySelector("#afanswer"));
    if (!box) return;
    const tabs = box.querySelector(".tabs");
    const slider = box.querySelector(".tabslider");
    if (!tabs || !slider) return;
    const overflow = tabs.scrollWidth - tabs.clientWidth;
    if (overflow <= 1) { slider.hidden = true; return; }
    slider.hidden = false;
    const thumb = slider.querySelector(".thumb");
    const trackW = slider.clientWidth;
    const thumbW = Math.max(22, Math.round(trackW * tabs.clientWidth / tabs.scrollWidth));
    const maxLeft = Math.max(0, trackW - thumbW);
    const ratio = tabs.scrollLeft / overflow;
    thumb.style.width = thumbW + "px";
    thumb.style.transform = `translateX(${Math.round(maxLeft * ratio)}px)`;
  }

  /** 让当前活动标签始终可见，并同步滑块 */
  function scrollActiveTabIntoView() {
    const box = ui && ui.out && ui.out.querySelector("#afanswer");
    const bar = box && box.querySelector(".tabs");
    const on = bar && bar.querySelector(".tab.on");
    if (!bar || !on) return;
    const left = on.offsetLeft;
    const right = left + on.offsetWidth;
    if (left < bar.scrollLeft) bar.scrollLeft = Math.max(0, left - 6);
    else if (right > bar.scrollLeft + bar.clientWidth) {
      bar.scrollLeft = right - bar.clientWidth + 6;
    }
    updateTabSlider(box);
  }

  /** 复制用：把**所有分区**拼成纯文本（不是只复制当前标签页） */
  function fullAnswerText() {
    if (!lastAnswerText) {
      const ans = ui.out.querySelector("#afanswer");
      return ans ? ans.innerText : ui.out.innerText;
    }
    const d = document.createElement("div");
    const secs = parseSections(lastAnswerText);
    if (!secs) {
      d.innerHTML = mdToHtml(lastAnswerText);
    } else {
      d.innerHTML = secs
        .map((s) => `<div>${esc(s.label)}</div>` + mdToHtml(s.body))
        .join("");
    }
    return d.innerText;
  }

  // 代码高亮：只在最终渲染后跑一次，避免流式期间反复重排
  function highlightCode(root) {
    if (!HLJS || !root) return;
    root.querySelectorAll("pre code").forEach((el) => {
      if (el.dataset.highlighted) return;
      try {
        HLJS.highlightElement(el);
      } catch { /* 未知语言就保持纯文本 */ }
    });
  }

  // 把 $...$ / $$...$$ / \(...\) / \[...\] / \begin{env} 换成 KaTeX HTML
  function replaceMath(s, blocks) {
    if (!KATEX) return s;
    const put = (tex, display) => {
      try {
        const html = KATEX.renderToString(tex, {
          displayMode: display,
          throwOnError: false,
          strict: "ignore",
          output: "html",
          trust: false
        });
        blocks.push(display ? `<div class="katex-block">${html}</div>` : html);
        return `\u0000M${blocks.length - 1}\u0000`;
      } catch {
        return null;
      }
    };

    // 独立公式
    s = s.replace(/\$\$([\s\S]+?)\$\$/g, (m, tex) => put(tex, true) ?? m);
    s = s.replace(/\\\[([\s\S]+?)\\\]/g, (m, tex) => put(tex, true) ?? m);
    // 行内公式
    s = s.replace(/\\\(([\s\S]+?)\\\)/g, (m, tex) => put(tex, false) ?? m);
    // 常见多行环境（模型常直接甩 \begin{aligned} 而不加定界符）
    s = s.replace(/\\begin\{([a-zA-Z*]+)\}([\s\S]+?)\\end\{\1\}/g, (m, env, body) => {
      if (/^(matrix|pmatrix|bmatrix|vmatrix|cases|aligned|gathered|split|array)$/.test(env)) {
        return put(`\\begin{${env}}${body}\\end{${env}}`, true) ?? m;
      }
      return m;
    });
    // 单个 $...$：保守判定
    // 旧规则要求含 \ ^ _ { }，会把 $2,3$、$a=1,b=2$、$x=0.1$ 这类漏掉（专家模式答案里很常见）。
    // 新规则改为「排除法」：中文/全角字符、两端空格、纯文本都排除，其余按公式处理。
    s = s.replace(/(^|[^\\$])\$([^\n$]{1,80}?)\$(?!\$)/g, (m, pre, tex) => {
      if (/[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/.test(tex)) return m; // 含中文/全角标点
      if (/^\s|\s$/.test(tex)) return m;                                   // 两端带空格
      if (!/[0-9A-Za-z\\^_{}=<>+\-*/()[\].,;:'|!]/.test(tex)) return m;     // 没有任何公式字符
      const html = put(tex, false);
      return html ? pre + html : m;
    });
    return s;
  }

  function mdToHtml(src) {
    const codeBlocks = [];
    const mathBlocks = [];

    let s = src.replace(/```(\w*)\n?([\s\S]*?)```/g, (_, lang, code) => {
      const cls = lang ? ` class="language-${esc(lang)}"` : "";
      codeBlocks.push(`<pre><code${cls}>${esc(code.replace(/\n$/, ""))}</code></pre>`);
      return `\u0000C${codeBlocks.length - 1}\u0000`;
    });

    // 公式必须在转义前处理（KaTeX 输出的是 HTML）
    s = replaceMath(s, mathBlocks);

    s = esc(s);
    s = s.replace(/`([^`\n]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>");
    s = s.replace(/^#{1,6}\s+(.+)$/gm, "<b>$1</b>");
    s = s.replace(/^\s*[-*]\s+/gm, "• ");
    s = s.replace(/^答案[:：]/gm, "<b>答案：</b>");
    s = s.replace(/\n/g, "<br>");

    s = s.replace(/\u0000C(\d+)\u0000/g, (_, i) => codeBlocks[+i]);
    s = s.replace(/\u0000M(\d+)\u0000/g, (_, i) => mathBlocks[+i]);
    return s;
  }

  /* ---------------- 图片采集：框选截图 / 粘贴 / 元素定位 ---------------- */

  function loadImage(src) {
    return new Promise((res, rej) => {
      const im = new Image();
      im.onload = () => res(im);
      im.onerror = () => rej(new Error("图片解码失败"));
      im.src = src;
    });
  }

  function captureViewport() {
    return new Promise((res, rej) => {
      chrome.runtime.sendMessage({ type: "AF_CAPTURE" }, (r) => {
        if (!r || r.error) rej(new Error(r?.error || "截图失败"));
        else res(r.dataUrl);
      });
    });
  }

  // 视口截图按 rect 裁剪 → 等比缩到 MAX_SIDE → JPEG
  async function cropToDataUrl(rect) {
    const MAX_SIDE = 1568;
    const shot = await captureViewport();
    const img = await loadImage(shot);
    const scale = img.width / Math.max(1, window.innerWidth); // 兼容 DPR 与缩放
    const sx = Math.max(0, Math.round(rect.left * scale));
    const sy = Math.max(0, Math.round(rect.top * scale));
    const sw = Math.max(1, Math.min(img.width - sx, Math.round(rect.width * scale)));
    const sh = Math.max(1, Math.min(img.height - sy, Math.round(rect.height * scale)));

    let w = sw, h = sh;
    const m = Math.max(sw, sh);
    if (m > MAX_SIDE) {
      const k = MAX_SIDE / m;
      w = Math.max(1, Math.round(sw * k));
      h = Math.max(1, Math.round(sh * k));
    }
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    c.getContext("2d").drawImage(img, sx, sy, sw, sh, 0, 0, w, h);
    return c.toDataURL("image/jpeg", 0.85);
  }

  // 覆盖层拖拽框选，返回视口坐标 rect
  function pickRegion() {
    return new Promise((resolve) => {
      const layer = document.createElement("div");
      layer.className = "shot";
      const band = document.createElement("div");
      band.className = "band";
      layer.appendChild(band);
      const tip = document.createElement("div");
      tip.className = "shot-tip";
      tip.textContent = "拖动框选题目区域 · Esc 取消";
      layer.appendChild(tip);
      shadow.appendChild(layer);

      let start = null;
      const done = (rect) => {
        layer.remove();
        document.removeEventListener("keydown", onKey, true);
        resolve(rect);
      };
      const onKey = (e) => {
        if (e.key === "Escape") done(null);
      };
      document.addEventListener("keydown", onKey, true);

      layer.addEventListener("pointerdown", (e) => {
        start = { x: e.clientX, y: e.clientY };
        band.style.display = "block";
        layer.setPointerCapture(e.pointerId);
      });
      layer.addEventListener("pointermove", (e) => {
        if (!start) return;
        const r = {
          left: Math.min(start.x, e.clientX),
          top: Math.min(start.y, e.clientY),
          width: Math.abs(e.clientX - start.x),
          height: Math.abs(e.clientY - start.y)
        };
        Object.assign(band.style, {
          left: r.left + "px", top: r.top + "px",
          width: r.width + "px", height: r.height + "px"
        });
      });
      layer.addEventListener("pointerup", (e) => {
        if (!start) return;
        const r = {
          left: Math.min(start.x, e.clientX),
          top: Math.min(start.y, e.clientY),
          width: Math.abs(e.clientX - start.x),
          height: Math.abs(e.clientY - start.y)
        };
        start = null;
        if (r.width < 12 || r.height < 12) return done(null); // 误点
        done(r);
      });
    });
  }

  async function shotAndAsk() {
    ensure();
    const rect = await pickRegion();
    if (!rect) return;
    setState("busy", "截图中…");
    try {
      const dataUrl = await cropToDataUrl(rect);
      ask("image", dataUrl);
    } catch (e) {
      setState("err", "截图失败");
      ui.out.innerHTML = `<b>截图失败</b><br><code>${esc(String(e.message || e))}</code>`;
    }
  }

  // 右键「解答这张图片」：按元素位置裁剪
  async function askImageElement(srcUrl) {
    ensure();
    const imgs = Array.from(document.images).filter(
      (i) => i.currentSrc === srcUrl || i.src === srcUrl
    );
    if (!imgs.length) {
      ui.out.innerHTML = `<span class="hint">没定位到该图片元素，请改用「截屏解题」。</span>`;
      return;
    }
    const r = imgs[0].getBoundingClientRect();
    if (r.width < 8 || r.height < 8) {
      ui.out.innerHTML = `<span class="hint">图片不在可视区域内，请滚动到图片位置或用「截屏解题」。</span>`;
      return;
    }
    const pad = 8;
    const rect = {
      left: Math.max(0, r.left - pad), top: Math.max(0, r.top - pad),
      width: r.width + pad * 2, height: r.height + pad * 2
    };
    setState("busy", "截图中…");
    try {
      const dataUrl = await cropToDataUrl(rect);
      ask("image", dataUrl);
    } catch (e) {
      setState("err", "截图失败");
      ui.out.innerHTML = `<b>截图失败</b><br><code>${esc(String(e.message || e))}</code>`;
    }
  }

  /* ---------------- 悬浮窗 ---------------- */

  const CSS = `
  :host {
    all: initial;
    --af-bg: #ffffff;
    --af-fg: #0f172a;
    --af-muted: #64748b;
    --af-line: #e2e8f0;
    --af-soft: #f6f8fb;
    --af-soft2: #eef2f7;
    --af-accent: #2563eb;
    --af-accent-2: #7c3aed;
    --af-ok: #16a34a;
    --af-warn: #d97706;
    --af-err: #dc2626;
    --af-shadow: 0 24px 64px rgba(15,23,42,.20), 0 2px 10px rgba(15,23,42,.08);
  }
  @media (prefers-color-scheme: dark) {
    :host {
      --af-bg: #171b22;
      --af-fg: #e6edf6;
      --af-muted: #94a3b8;
      --af-line: #2b323c;
      --af-soft: #1d222b;
      --af-soft2: #232a34;
      --af-accent: #60a5fa;
      --af-accent-2: #a78bfa;
      --af-ok: #34d399;
      --af-warn: #fbbf24;
      --af-err: #f87171;
      --af-shadow: 0 24px 64px rgba(0,0,0,.55), 0 2px 10px rgba(0,0,0,.4);
    }
  }

  * { box-sizing: border-box; }

  .wrap {
    position: fixed; top: 72px; right: 24px; width: 430px; height: 520px;
    display: flex; flex-direction: column; z-index: 2147483647;
    background: var(--af-bg); color: var(--af-fg);
    border: 1px solid var(--af-line); border-radius: 16px;
    box-shadow: var(--af-shadow);
    font: 13px/1.6 -apple-system, "Segoe UI", "Microsoft YaHei", system-ui, sans-serif;
    overflow: hidden; resize: both; min-width: 320px; min-height: 260px;
    animation: af-in .16s cubic-bezier(.2,.8,.3,1);
    -webkit-font-smoothing: antialiased;
  }
  /* 作者样式里的 display:flex 会盖掉 [hidden] 的 display:none，必须显式写回来 */
  .wrap[hidden] { display: none !important; }
  @keyframes af-in { from { opacity: 0; transform: translateY(-6px) scale(.985); } }

  /* ---------- 头部 ---------- */
  .bar {
    display: flex; align-items: center; gap: 9px; padding: 10px 10px 10px 12px;
    background: linear-gradient(180deg, var(--af-soft), var(--af-bg));
    border-bottom: 1px solid var(--af-line);
    cursor: grab; user-select: none;
  }
  .bar:active { cursor: grabbing; }
  .mark {
    width: 26px; height: 26px; border-radius: 8px; flex: 0 0 auto;
    background: linear-gradient(135deg, var(--af-accent), var(--af-accent-2));
    display: grid; place-items: center;
    box-shadow: 0 2px 6px rgba(37,99,235,.35);
  }
  .mark svg { width: 15px; height: 15px; display: block; }
  .headtxt { flex: 1 1 auto; min-width: 0; }
  .title {
    font-weight: 650; font-size: 13px; letter-spacing: .2px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .status {
    display: flex; align-items: center; gap: 5px;
    font-size: 11.5px; color: var(--af-muted); line-height: 1.3;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .dot {
    width: 6px; height: 6px; border-radius: 50%; background: var(--af-ok); flex: 0 0 auto;
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--af-ok) 18%, transparent);
  }
  .dot.busy { background: var(--af-warn); animation: af-pulse 1.1s ease-in-out infinite;
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--af-warn) 20%, transparent); }
  .dot.err { background: var(--af-err); box-shadow: 0 0 0 3px color-mix(in srgb, var(--af-err) 18%, transparent); }
  @keyframes af-pulse { 50% { opacity: .35; } }

  .iconbtn {
    width: 26px; height: 26px; padding: 0; flex: 0 0 auto;
    display: grid; place-items: center; border-radius: 7px;
    border: 1px solid transparent; background: transparent; color: var(--af-muted);
    cursor: pointer; transition: background .12s, color .12s, border-color .12s;
  }
  .iconbtn:hover { background: var(--af-soft2); color: var(--af-fg); border-color: var(--af-line); }
  .iconbtn svg { width: 14px; height: 14px; display: block; }

  /* 组件缺失提示条（典型场景：改了 manifest 但没点「重新加载」） */
  .warnbar {
    padding: 7px 12px; font-size: 11.5px; line-height: 1.5;
    color: #92400e; background: #fffbeb; border-bottom: 1px solid #fde68a;
  }
  .warnbar[hidden] { display: none !important; }
  @media (prefers-color-scheme: dark) {
    .warnbar { color: #fcd34d; background: #2a2113; border-bottom-color: #4a3a12; }
  }
  .warnbar code { font-family: Consolas, monospace; }

  /* 发现新版本 */
  .updatebar {
    display: flex; align-items: center; gap: 8px; padding: 7px 12px;
    font-size: 11.5px; line-height: 1.5;
    color: #1d4ed8; background: #eff6ff; border-bottom: 1px solid #bfdbfe;
  }
  .updatebar[hidden] { display: none !important; }
  .updatebar .utext b { font-weight: 650; }
  @media (prefers-color-scheme: dark) {
    .updatebar { color: #93c5fd; background: #12203a; border-bottom-color: #1e3a8a; }
  }

  /* ---------- 自定义背景 ---------- */
  .bgambient {
    position: absolute; inset: -12%; z-index: 0; pointer-events: none;
    background-size: cover; background-position: center;
    filter: blur(var(--bg-blur, 28px)) saturate(1.25);
    opacity: var(--bg-amb, .55);
    transform: scale(1.08);
  }
  .bgambient[hidden] { display: none !important; }
  .content { position: relative; flex: 1 1 auto; overflow: hidden; display: flex; }
  .bg {
    position: absolute; inset: 0; z-index: 0; pointer-events: none;
    background-size: cover;
    background-position: var(--bg-pos, 50% 50%);
  }
  .bg[hidden] { display: none !important; }
  .bg::after {
    content: ""; position: absolute; inset: 0; z-index: 1;
    background: var(--af-bg); opacity: var(--bg-scrim-a, .85);
  }
  /* 视频背景：静音、循环、无控件，cover + 焦点定位 */
  .bgvideo {
    position: absolute; inset: 0; width: 100%; height: 100%;
    object-fit: cover; object-position: var(--bg-pos, 50% 50%);
    display: block; pointer-events: none;
  }
  .bgvideo[hidden] { display: none !important; }
  /* 有背景时给正文加一点投影，进一步保证可读性 */
  .wrap[data-bg="1"] .out { text-shadow: 0 1px 2px rgba(255,255,255,.6); }
  @media (prefers-color-scheme: dark) {
    .wrap[data-bg="1"] .out { text-shadow: 0 1px 2px rgba(0,0,0,.6); }
  }
  .bar, .content, .foot, .warnbar, .updatebar { position: relative; z-index: 1; }

  /* ---------- 内容区 ---------- */
  .out {
    flex: 1 1 auto; overflow: auto; padding: 14px 14px 6px;
    word-break: break-word; overscroll-behavior: contain;
    scrollbar-width: thin;
    /* 关键：必须定位并抬到背景层之上，否则遮罩会盖住文字 */
    position: relative; z-index: 1;
  }
  .out::-webkit-scrollbar { width: 8px; }
  .out::-webkit-scrollbar-thumb { background: var(--af-line); border-radius: 8px; }
  .out::-webkit-scrollbar-thumb:hover { background: var(--af-muted); }

  /* 空状态 */
  .empty { padding: 6px 2px; }
  .empty h3 { margin: 2px 0 10px; font-size: 13px; font-weight: 650; }
  .empty ul { margin: 0; padding: 0; list-style: none; display: grid; gap: 9px; }
  .empty li {
    display: flex; gap: 9px; align-items: flex-start; font-size: 12.5px; color: var(--af-muted);
  }
  .empty .k {
    flex: 0 0 auto; margin-top: 1px; min-width: 42px; text-align: center;
    font-size: 11px; font-weight: 600; color: var(--af-accent);
    background: color-mix(in srgb, var(--af-accent) 10%, transparent);
    border: 1px solid color-mix(in srgb, var(--af-accent) 22%, transparent);
    border-radius: 6px; padding: 1px 6px;
  }
  .hint { color: var(--af-muted); }
  kbd {
    font: 11px/1.5 Consolas, ui-monospace, monospace; padding: 1px 5px;
    border: 1px solid var(--af-line); border-bottom-width: 2px; border-radius: 5px;
    background: var(--af-soft); color: var(--af-fg);
  }

  /* 思考过程 */
  .reason {
    margin: 0 0 10px; border: 1px solid var(--af-line); border-radius: 10px;
    background: var(--af-soft); overflow: hidden;
  }
  .reason[hidden] { display: none !important; }
  .rhead {
    display: flex; align-items: center; gap: 6px; padding: 6px 10px;
    font-size: 11.5px; color: var(--af-muted); cursor: pointer; user-select: none;
  }
  .rhead .chev { transition: transform .15s; display: grid; place-items: center; }
  .reason[data-collapsed="1"] .rhead .chev { transform: rotate(-90deg); }
  .rcount { margin-left: auto; font-variant-numeric: tabular-nums; opacity: .8; }
  .rbody {
    padding: 0 10px 8px; font-size: 12px; line-height: 1.62; color: var(--af-muted);
    white-space: pre-wrap; max-height: 34vh; overflow: auto;
    border-top: 1px dashed var(--af-line); margin-top: 2px; padding-top: 8px;
  }
  .reason[data-collapsed="1"] .rbody { display: none; }

  /* 正文 */
  #afanswer { font-size: 13px; line-height: 1.72; }
  #afanswer b { font-weight: 650; }
  #afanswer code {
    background: var(--af-soft2); padding: 1px 5px; border-radius: 5px;
    font-family: Consolas, ui-monospace, monospace; font-size: 12px;
  }
  #afanswer pre {
    background: var(--af-soft); border: 1px solid var(--af-line); border-radius: 8px;
    padding: 9px 11px; overflow: auto; margin: 8px 0;
  }
  #afanswer pre code { background: none; padding: 0; font-size: 12px; }
  /* highlight.js 主题自带内边距/背景，这里让它听我们的 */
  #afanswer pre code.hljs {
    background: transparent !important; padding: 0 !important;
    overflow: visible !important; display: block; font-size: 12px;
  }
  .caret {
    display: inline-block; width: 7px; height: 14px; margin-left: 2px;
    background: var(--af-accent); border-radius: 1px; vertical-align: -2px;
    animation: af-blink .9s steps(1) infinite;
  }
  @keyframes af-blink { 50% { opacity: 0; } }

  /* 分区标签（sheet 式）：顶层固定五段，子项走下拉菜单 */
  .tabwrap { position: relative; margin-bottom: 8px; border-bottom: 1px solid var(--af-line); padding-bottom: 7px; }
  .tabs {
    display: flex; gap: 6px; overflow-x: auto; padding: 2px 0 4px;
    scrollbar-width: none;
  }
  .tabs::-webkit-scrollbar { display: none; }
  .tabitem { display: inline-flex; flex: 0 0 auto; align-items: stretch; }
  .tab {
    flex: 0 0 auto; font: inherit; font-size: 11px; line-height: 1;
    padding: 5px 9px; border-radius: 999px; cursor: pointer;
    border: 1px solid var(--af-line); background: transparent; color: var(--af-muted);
    transition: color .12s, border-color .12s, background .12s;
    white-space: nowrap;
  }
  .tabitem.has-arrow .tab {
    border-top-right-radius: 0; border-bottom-right-radius: 0; border-right-width: 0;
  }
  .tab:hover { color: var(--af-fg); border-color: var(--af-accent); }
  .tab.on {
    color: #fff; font-weight: 600; border-color: transparent;
    background: linear-gradient(135deg, var(--af-accent), var(--af-accent-2));
  }
  .tab-arrow {
    display: inline-flex; align-items: center; justify-content: center;
    font: inherit; padding: 0 6px; cursor: pointer; color: var(--af-muted);
    border: 1px solid var(--af-line); border-left: 0;
    border-radius: 0 999px 999px 0; background: transparent;
    transition: color .12s, border-color .12s, background .12s;
  }
  .tab-arrow:hover, .tab-arrow.open { color: var(--af-accent); border-color: var(--af-accent); }
  .tabitem.on .tab-arrow {
    color: #fff; border-color: transparent;
    background: linear-gradient(135deg, var(--af-accent), var(--af-accent-2));
  }
  .tab-arrow svg { transition: transform .15s; }
  .tab-arrow.open svg { transform: rotate(180deg); }

  /* 标签条滑块：标签溢出时出现，可拖动 */
  .tabslider {
    position: relative; height: 5px; margin: 3px 2px 0; border-radius: 999px;
    background: var(--af-soft2); cursor: pointer; touch-action: none;
  }
  .tabslider[hidden] { display: none !important; }
  .tabslider .thumb {
    position: absolute; top: 0; left: 0; height: 5px; min-width: 22px; border-radius: 999px;
    background: linear-gradient(90deg, var(--af-accent), var(--af-accent-2)); opacity: .75;
    cursor: grab; will-change: transform;
  }
  .tabslider .thumb:active { cursor: grabbing; opacity: 1; }

  /* 子项下拉菜单（知识点 / 小问） */
  .submenu {
    position: absolute; left: 0; right: 0; top: calc(100% - 4px); z-index: 30;
    background: var(--af-bg); border: 1px solid var(--af-line); border-radius: 10px;
    box-shadow: 0 10px 28px rgba(15, 23, 42, .22); padding: 6px;
    max-height: 260px; overflow-y: auto;
  }
  .submenu-title { font-size: 10.5px; color: var(--af-muted); padding: 2px 6px 5px; }
  .subitem {
    display: flex; align-items: center; gap: 8px; width: 100%; text-align: left;
    font: inherit; font-size: 12px; line-height: 1.35; padding: 7px 8px; border-radius: 8px;
    border: 0; background: transparent; color: var(--af-fg); cursor: pointer;
  }
  .subitem:hover { background: var(--af-soft); }
  .subitem.on { background: color-mix(in srgb, var(--af-accent) 12%, transparent); color: var(--af-accent); font-weight: 600; }
  .subitem .subtitle { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .subtag {
    flex: 0 0 auto; display: inline-flex; align-items: center; justify-content: center;
    min-width: 18px; height: 18px; padding: 0 4px; border-radius: 6px;
    font-size: 10.5px; font-weight: 700; color: #fff;
    background: linear-gradient(135deg, var(--af-accent), var(--af-accent-2));
  }
  .subhead {
    display: flex; align-items: center; gap: 7px; margin: 0 0 8px;
    font-size: 13px; font-weight: 650; color: var(--af-fg);
  }
  .subintro { margin-bottom: 8px; }
  .tabpane { animation: af-fade .12s ease-out; }
  @keyframes af-fade { from { opacity: .55; } }

  .thumb {
    display: block; max-width: 100%; max-height: 150px; margin: 0 0 10px;
    border: 1px solid var(--af-line); border-radius: 8px;
  }
  /* KaTeX：宽公式横向滚动，不要撑破面板 */
  .katex-block { overflow-x: auto; overflow-y: hidden; padding: 3px 0; margin: 5px 0; }
  .katex-block::-webkit-scrollbar { height: 6px; }
  .katex { font-size: 1.03em; }
  .katex-display { margin: .5em 0; }
  .errbox {
    border: 1px solid color-mix(in srgb, var(--af-err) 40%, var(--af-line));
    background: color-mix(in srgb, var(--af-err) 8%, transparent);
    border-radius: 10px; padding: 10px 12px;
  }
  .errbox b { color: var(--af-err); }
  .errbox code { font-size: 11.5px; }
  .mini {
    font: inherit; font-size: 11px; padding: 2px 8px; margin-left: 6px;
    border: 1px solid var(--af-line); background: var(--af-bg); color: var(--af-accent);
    border-radius: 6px; cursor: pointer;
  }
  .mini:hover { border-color: var(--af-accent); }

  /* ---------- 底部 ---------- */
  .foot {
    display: flex; align-items: center; gap: 6px; padding: 9px 10px;
    background: linear-gradient(0deg, var(--af-soft), var(--af-bg));
    border-top: 1px solid var(--af-line);
  }
  .btn {
    display: inline-flex; align-items: center; gap: 5px;
    font: inherit; font-size: 12px; font-weight: 550; padding: 6px 10px;
    border-radius: 9px; cursor: pointer; white-space: nowrap;
    border: 1px solid var(--af-line); background: var(--af-bg); color: var(--af-fg);
    transition: transform .08s, box-shadow .12s, background .12s, border-color .12s, color .12s;
  }
  .btn svg { width: 13px; height: 13px; display: block; opacity: .9; }
  .btn:hover { border-color: var(--af-accent); color: var(--af-accent); }
  .btn:active { transform: translateY(1px); }
  .btn:disabled { opacity: .45; cursor: default; transform: none; }
  .btn.primary {
    color: #fff; border-color: transparent;
    background: linear-gradient(135deg, var(--af-accent), var(--af-accent-2));
    box-shadow: 0 2px 10px color-mix(in srgb, var(--af-accent) 35%, transparent);
  }
  .btn.primary:hover { color: #fff; filter: brightness(1.06); }
  .btn.ghost { background: transparent; border-color: transparent; color: var(--af-muted); }
  .btn.ghost:hover { background: var(--af-soft2); color: var(--af-fg); }
  /* 专家模式开关 */
  .btn.chip { padding: 6px 9px; }
  .btn.chip.on {
    color: var(--af-accent); font-weight: 650;
    border-color: color-mix(in srgb, var(--af-accent) 45%, transparent);
    background: color-mix(in srgb, var(--af-accent) 12%, transparent);
  }
  .grow { flex: 1 1 auto; }

  /* 框选层 */
  .shot {
    position: fixed; inset: 0; z-index: 2147483646; cursor: crosshair;
    background: rgba(15,23,42,.35); backdrop-filter: saturate(60%);
  }
  .band {
    position: fixed; display: none; border: 2px solid var(--af-accent);
    background: color-mix(in srgb, var(--af-accent) 16%, transparent);
    border-radius: 4px; pointer-events: none;
    box-shadow: 0 0 0 9999px rgba(15,23,42,.35);
  }
  .shot-tip {
    position: fixed; left: 50%; top: 16px; transform: translateX(-50%);
    background: rgba(15,23,42,.92); color: #fff; padding: 7px 14px; border-radius: 999px;
    font: 12px/1.4 "Segoe UI", "Microsoft YaHei", sans-serif; pointer-events: none;
    box-shadow: 0 6px 20px rgba(0,0,0,.3);
  }
  `;

  const ICONS = {
    bubble: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 11.5a8.4 8.4 0 0 1-8.5 8.5 9 9 0 0 1-3.8-.9L3 21l1.9-5.7A8.4 8.4 0 0 1 12.5 3 8.4 8.4 0 0 1 21 11.5z"/></svg>`,
    spark: `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l1.9 5.6L19.5 9l-5.6 1.9L12 16.5l-1.9-5.6L4.5 9l5.6-1.4L12 2zM18.5 14l.9 2.6 2.6.9-2.6.9-.9 2.6-.9-2.6-2.6-.9 2.6-.9.9-2.6z"/></svg>`,
    gear: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-2.9 1.2 2 2 0 1 1-4 0 1.7 1.7 0 0 0-2.9-1.2l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1A1.7 1.7 0 0 0 4.6 15a2 2 0 1 1 0-4 1.7 1.7 0 0 0 1.2-2.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1A1.7 1.7 0 0 0 11.5 4a2 2 0 1 1 4 0 1.7 1.7 0 0 0 2.9 1.2l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1A1.7 1.7 0 0 0 21.4 11a2 2 0 1 1 0 4z"/></svg>`,
    chev: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>`,
    x: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg>`,
    copy: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/></svg>`,
    stop: `<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2.5"/></svg>`,
    crop: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 2v14a2 2 0 0 0 2 2h14"/><path d="M18 22V8a2 2 0 0 0-2-2H2"/></svg>`,
    text: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 6h16M4 12h10M4 18h13"/></svg>`,
    page: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/></svg>`,
    book: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>`
  };

  const UI_KEY = "af_ui";

  function saveGeometry() {
    if (!ui) return;
    const r = ui.wrap.getBoundingClientRect();
    chrome.storage.local.set({
      [UI_KEY]: {
        left: Math.round(r.left), top: Math.round(r.top),
        width: Math.round(r.width), height: Math.round(r.height)
      }
    });
  }

  function restoreGeometry() {
    chrome.storage.local.get(UI_KEY, (o) => {
      const g = o && o[UI_KEY];
      if (!g || !ui) return;
      const maxW = window.innerWidth - 8;
      const maxH = window.innerHeight - 8;
      const w = Math.min(g.width || 430, maxW);
      const h = Math.min(g.height || 520, maxH);
      const l = Math.min(Math.max(0, g.left ?? window.innerWidth - w - 24), Math.max(0, maxW - w));
      const t = Math.min(Math.max(0, g.top ?? 72), Math.max(0, maxH - h));
      Object.assign(ui.wrap.style, {
        left: l + "px", top: t + "px", right: "auto",
        width: w + "px", height: h + "px"
      });
    });
  }

  // 第三方样式：KaTeX（字体路径改写）+ highlight.js 双主题
  let vendorCssDone = false;
  async function injectVendorCss() {
    if (vendorCssDone || !shadow) return;
    try {
      const get = async (rel) => (await fetch(chrome.runtime.getURL(rel))).text();

      const katexCss = await get("src/vendor/katex/katex.min.css");
      const fontBase = chrome.runtime.getURL("src/vendor/katex/fonts/");
      const st = document.createElement("style");
      st.textContent = katexCss.replace(/url\(fonts\//g, `url(${fontBase}`);
      shadow.appendChild(st);

      const [light, dark] = await Promise.all([
        get("src/vendor/hljs/theme-light.css"),
        get("src/vendor/hljs/theme-dark.css")
      ]);
      const st2 = document.createElement("style");
      st2.textContent =
        `@media (prefers-color-scheme: light) { ${light} }\n` +
        `@media (prefers-color-scheme: dark) { ${dark} }`;
      shadow.appendChild(st2);

      vendorCssDone = true;
    } catch (e) {
      console.warn("[AnswerFloat] 第三方样式加载失败：", e);
    }
  }

  function build() {
    host = document.createElement("div");
    host.id = "__af_host__";
    host.style.cssText = "all:initial;position:fixed;inset:0 auto auto 0;width:0;height:0;z-index:2147483647;";
    shadow = host.attachShadow({ mode: "open" });
    shadow.innerHTML = `
      <style>${CSS}</style>
      <style>
        .wrap[data-min="1"] { height: auto !important; min-height: 0 !important; }
        .wrap[data-min="1"] .out, .wrap[data-min="1"] .foot { display: none !important; }
        .wrap[data-min="1"] #btnMin svg { transform: rotate(180deg); }
      </style>
      <div class="wrap" id="wrap" hidden tabindex="-1">
        <div class="bar" id="bar">
          <div class="mark">${ICONS.bubble}</div>
          <div class="headtxt">
            <div class="title" id="ptitle">答题助手</div>
            <div class="status"><span class="dot" id="dot"></span><span id="status">就绪</span></div>
          </div>
          <button class="iconbtn" id="btnCfg" title="设置">${ICONS.gear}</button>
          <button class="iconbtn" id="btnMin" title="收起 / 展开">${ICONS.chev}</button>
          <button class="iconbtn" id="btnClose" title="关闭（Esc）">${ICONS.x}</button>
        </div>
        <div class="warnbar" id="afwarn" hidden></div>
        <div class="updatebar" id="afupdate" hidden></div>
        <div class="bgambient" id="afbgamb" hidden><video class="bgvideo" id="afbgambvideo" muted loop playsinline preload="auto"></video></div>
        <div class="content">
          <div class="bg" id="afbg" hidden><video class="bgvideo" id="afbgvideo" muted loop playsinline preload="auto"></video></div>
          <div class="out" id="out">
            <div class="empty" id="empty">
              <h3>把题目交给我</h3>
              <ul>
                <li><span class="k">选区</span><span>框选题干后点「选区」，最准也最省 token</span></li>
                <li><span class="k">截屏</span><span>图片题 / Canvas / PDF 用「截屏」框一下</span></li>
                <li><span class="k">本页</span><span>直接点「本页」，自动挑出题干段落</span></li>
                <li><span class="k">粘贴</span><span>Win+Shift+S 截图后，在面板里 <kbd>Ctrl</kbd>+<kbd>V</kbd></span></li>
              </ul>
            </div>
          </div>
        </div>
        <div class="foot" id="foot">
          <button class="btn primary" id="btnAuto" title="有选区用选区，有图截屏，否则整页">${ICONS.spark}<span>一键解题</span></button>
          <button class="btn" id="btnSel" title="只解答选中文字">${ICONS.text}<span>选区</span></button>
          <button class="btn" id="btnPage" title="抓取整页正文">${ICONS.page}<span>本页</span></button>
          <button class="btn" id="btnShot" title="拖框截取题目图片">${ICONS.crop}<span>截屏</span></button>
          <button class="btn chip" id="btnExpert" title="专家模式：考点分析 + 知识点讲解 + 详细解答">${ICONS.book}<span>专家</span></button>
          <span class="grow"></span>
          <button class="btn ghost" id="btnCopy" title="复制答案">${ICONS.copy}</button>
          <button class="btn ghost" id="btnStop" title="停止生成" disabled>${ICONS.stop}</button>
        </div>
      </div>`;
    document.documentElement.appendChild(host);

    ui = {
      wrap: shadow.getElementById("wrap"),
      bar: shadow.getElementById("bar"),
      out: shadow.getElementById("out"),
      dot: shadow.getElementById("dot"),
      title: shadow.getElementById("ptitle"),
      status: shadow.getElementById("status"),
      empty: shadow.getElementById("empty"),
      btnSel: shadow.getElementById("btnSel"),
      btnPage: shadow.getElementById("btnPage"),
      btnShot: shadow.getElementById("btnShot"),
      btnExpert: shadow.getElementById("btnExpert"),
      btnAuto: shadow.getElementById("btnAuto"),
      btnCopy: shadow.getElementById("btnCopy"),
      btnStop: shadow.getElementById("btnStop"),
      btnCfg: shadow.getElementById("btnCfg"),
      btnMin: shadow.getElementById("btnMin"),
      btnClose: shadow.getElementById("btnClose"),
      warn: shadow.getElementById("afwarn"),
      update: shadow.getElementById("afupdate"),
      bg: shadow.getElementById("afbg"),
      bgamb: shadow.getElementById("afbgamb"),
      bgvideo: shadow.getElementById("afbgvideo"),
      bgambvideo: shadow.getElementById("afbgambvideo")
    };

    // 渲染组件自检：缺组件时直接告诉用户要重新加载，而不是让公式悄悄变成源码
    const missing = [];
    if (!KATEX) missing.push("公式（KaTeX）");
    if (!HLJS) missing.push("代码高亮（highlight.js）");
    if (missing.length) {
      ui.warn.hidden = false;
      ui.warn.innerHTML =
        `渲染组件未加载：${missing.join("、")}。<br>` +
        `请在 <code>edge://extensions</code> 点一次「重新加载」，然后刷新本页（当前 v${AF_VERSION}）。`;
    }

    // 拖动 + 贴边吸附 + 位置记忆
    let drag = null;
    ui.bar.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button")) return;
      const r = ui.wrap.getBoundingClientRect();
      drag = { dx: e.clientX - r.left, dy: e.clientY - r.top };
      ui.bar.setPointerCapture(e.pointerId);
    });
    ui.bar.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const w = ui.wrap.offsetWidth;
      let x = Math.max(0, Math.min(window.innerWidth - w, e.clientX - drag.dx));
      let y = Math.max(0, Math.min(window.innerHeight - 40, e.clientY - drag.dy));
      if (x < 16) x = 8;                                  // 贴左边
      if (x + w > window.innerWidth - 16) x = window.innerWidth - w - 8; // 贴右边
      if (y < 16) y = 8;
      Object.assign(ui.wrap.style, { left: x + "px", top: y + "px", right: "auto" });
    });
    ui.bar.addEventListener("pointerup", () => {
      if (!drag) return;
      drag = null;
      saveGeometry();
    });

    // 尺寸记忆
    let rt = null;
    if (window.ResizeObserver) {
      new ResizeObserver(() => {
        clearTimeout(rt);
        rt = setTimeout(saveGeometry, 400);
      }).observe(ui.wrap);
    }

    ui.btnSel.addEventListener("click", () => ask("selection"));
    ui.btnPage.addEventListener("click", () => ask("page"));
    ui.btnShot.addEventListener("click", () => shotAndAsk());

    // 专家模式开关：考点定位 + 知识点讲解 + 分步详解 + 易错点与验证
    ui.btnExpert.addEventListener("click", async () => {
      expertOn = !expertOn;
      ui.btnExpert.classList.toggle("on", expertOn);
      try {
        await chrome.storage.sync.set({ expertMode: expertOn });
      } catch { /* ignore */ }
      setState(streaming ? "busy" : "idle", expertOn ? "专家模式已开启" : "专家模式已关闭");
    });
    chrome.storage.sync.get({ expertMode: false }, (c) => {
      expertOn = !!c.expertMode;
      ui.btnExpert.classList.toggle("on", expertOn);
    });
    ui.btnAuto.addEventListener("click", () => autoAsk());

    // 分区标签：切换 / 子项菜单 / 滑块 / 重新生成
    const rerenderTabs = (scrollTop) => {
      const box = ui.out.querySelector("#afanswer");
      if (!box || !lastAnswerText) return;
      box.innerHTML = renderAnswer(lastAnswerText, streaming);
      highlightCode(box);
      scrollActiveTabIntoView();
      if (scrollTop) ui.out.scrollTop = 0;
    };

    ui.out.addEventListener("click", (e) => {
      const arrow = e.target.closest("[data-menu]");
      if (arrow) {
        const key = arrow.dataset.menu;
        openMenu = openMenu === key ? null : key;
        userPickedTab = true;
        const secs = parseSections(lastAnswerText);
        const idx = secs ? secs.findIndex((s) => s.key === key) : -1;
        if (idx >= 0) activeSec = idx;
        rerenderTabs(false);
        return;
      }
      const tab = e.target.closest("[data-tab]");
      if (tab) {
        activeSec = Number(tab.dataset.tab) || 0;
        userPickedTab = true;
        openMenu = null;
        rerenderTabs(true);
        return;
      }
      const sub = e.target.closest("[data-sub]");
      if (sub) {
        const secs = parseSections(lastAnswerText);
        const sec = secs && secs[activeSec];
        if (sec && sec.subs && sec.subs.length) {
          activeSub[sec.key] = Number(sub.dataset.sub) || 0;
          userPickedTab = true;
          openMenu = null;
          rerenderTabs(true);
        }
        return;
      }
      const t = e.target.closest("[data-regen]");
      if (t && lastAsk) ask(lastAsk.mode, lastAsk.image, true);
    });

    // 点菜单外面收起下拉
    shadow.addEventListener("click", (e) => {
      if (!openMenu) return;
      if (e.target.closest && e.target.closest(".tabwrap")) return;
      openMenu = null;
      rerenderTabs(false);
    }, true);

    // 标签条滑块：拖动 / 点击轨道
    ui.out.addEventListener("pointerdown", (e) => {
      const slider = e.target.closest(".tabslider");
      if (!slider) return;
      const tabs = slider.parentElement && slider.parentElement.querySelector(".tabs");
      if (!tabs) return;
      const overflow = tabs.scrollWidth - tabs.clientWidth;
      if (overflow <= 1) return;
      const rect = slider.getBoundingClientRect();
      const thumb = slider.querySelector(".thumb");
      const thumbW = thumb ? thumb.getBoundingClientRect().width : 22;
      const maxLeft = Math.max(1, rect.width - thumbW);
      const startX = e.clientX;
      let startRatio = tabs.scrollLeft / overflow;
      if (!e.target.closest(".thumb")) {
        const x = e.clientX - rect.left - thumbW / 2;
        startRatio = Math.max(0, Math.min(1, x / maxLeft));
        tabs.scrollLeft = startRatio * overflow;
        updateTabSlider();
      }
      const move = (ev) => {
        const ratio = Math.max(0, Math.min(1, startRatio + (ev.clientX - startX) / maxLeft));
        tabs.scrollLeft = ratio * overflow;
        updateTabSlider();
      };
      const up = () => {
        window.removeEventListener("pointermove", move, true);
        window.removeEventListener("pointerup", up, true);
        window.removeEventListener("pointercancel", up, true);
      };
      window.addEventListener("pointermove", move, true);
      window.addEventListener("pointerup", up, true);
      window.addEventListener("pointercancel", up, true);
      e.preventDefault();
    });

    // 标签条滚轮横向滚动
    ui.out.addEventListener("wheel", (e) => {
      const tabs = e.target.closest && e.target.closest(".tabs");
      if (!tabs || tabs.scrollWidth <= tabs.clientWidth) return;
      if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
        tabs.scrollLeft += e.deltaY;
        updateTabSlider();
        e.preventDefault();
      }
    }, { passive: false });

    // 标签条滚动时同步滑块
    ui.out.addEventListener("scroll", (e) => {
      if (e.target && e.target.classList && e.target.classList.contains("tabs")) updateTabSlider();
    }, true);

    // 粘贴截图（Win+Shift+S 后 Ctrl+V），以及拖入图片文件
    ui.wrap.addEventListener("pointerdown", () => ui.wrap.focus());
    ui.wrap.addEventListener("paste", (e) => {
      const items = Array.from(e.clipboardData?.items || []);
      const item = items.find((i) => i.type.startsWith("image/"));
      if (!item) {
        ui.out.innerHTML = `<div class="empty"><h3>剪贴板里没有图片</h3><p class="hint">先用 <kbd>Win</kbd>+<kbd>Shift</kbd>+<kbd>S</kbd> 截图，再点一下面板按 <kbd>Ctrl</kbd>+<kbd>V</kbd>。</p></div>`;
        return;
      }
      e.preventDefault();
      const file = item.getAsFile();
      const fr = new FileReader();
      fr.onload = () => ask("image", String(fr.result));
      fr.readAsDataURL(file);
    });
    ui.wrap.addEventListener("dragover", (e) => e.preventDefault());
    ui.wrap.addEventListener("drop", (e) => {
      const f = e.dataTransfer?.files?.[0];
      if (!f || !f.type.startsWith("image/")) return;
      e.preventDefault();
      const fr = new FileReader();
      fr.onload = () => ask("image", String(fr.result));
      fr.readAsDataURL(f);
    });

    ui.btnStop.addEventListener("click", stop);
    ui.btnCopy.addEventListener("click", async () => {
      try {
        // 复制全部五个分区，而不是当前标签页
        await navigator.clipboard.writeText(fullAnswerText());
        ui.btnCopy.title = "已复制";
        ui.btnCopy.style.color = "var(--af-ok)";
        setTimeout(() => {
          ui.btnCopy.title = "复制答案";
          ui.btnCopy.style.color = "";
        }, 1200);
      } catch { /* ignore */ }
    });
    ui.btnCfg.addEventListener("click", () => chrome.runtime.sendMessage({ type: "AF_OPEN_OPTIONS" }));
    ui.btnMin.addEventListener("click", () => {
      const min = ui.wrap.dataset.min === "1";
      if (min) delete ui.wrap.dataset.min;
      else ui.wrap.dataset.min = "1";
    });
    ui.btnClose.addEventListener("click", () => {
      ui.wrap.hidden = true;
    });

    // Esc 关闭（仅在面板可见时）
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      if (!ui || ui.wrap.hidden) return;
      ui.wrap.hidden = true;
    }, true);

    restoreGeometry();
    injectVendorCss();
  }

  /* ---------------- 更新提示条 ---------------- */

  function renderUpdateBar(info) {
    const bar = ui && ui.update;
    if (!bar) return;
    if (!info || !info.version) {
      bar.hidden = true;
      bar.textContent = "";
      return;
    }
    const cur = AF_VERSION;
    bar.hidden = false;
    bar.innerHTML =
      `<span class="utext">发现新版本 <b>v${esc(info.version)}</b>（当前 v${esc(cur)}）</span>` +
      `<span class="grow"></span>` +
      `<button class="mini" data-upd="go">升级</button>` +
      `<button class="mini" data-upd="skip">忽略</button>`;
    const go = bar.querySelector('[data-upd="go"]');
    const skip = bar.querySelector('[data-upd="skip"]');
    if (go) {
      go.addEventListener("click", () => {
        if (info.url) chrome.runtime.sendMessage({ type: "AF_OPEN_URL", url: info.url });
        else chrome.runtime.sendMessage({ type: "AF_OPEN_OPTIONS" });
      });
    }
    if (skip) {
      skip.addEventListener("click", async () => {
        try {
          await chrome.runtime.sendMessage({ type: "AF_SKIP_VERSION", version: info.version });
        } catch { /* ignore */ }
        bar.hidden = true;
      });
    }
  }

  /** 先显示缓存里的结果，再让后台做一次（受节流）检查 */
  async function refreshUpdate() {
    try {
      const st = await chrome.runtime.sendMessage({ type: "AF_UPDATE_STATE" });
      renderUpdateBar(st && st.update);
      const r = await chrome.runtime.sendMessage({ type: "AF_CHECK_UPDATE" });
      if (r && r.update) renderUpdateBar(r.update);
    } catch { /* 后台可能刚被回收 */ }
  }

  /* ---------------- 自定义背景 ---------------- */

  const BG_KEY = "af_bg";

  /** 停掉并清空背景视频（切回图片 / 停用 / 移除时调用） */
  function stopBgVideos() {
    for (const v of [ui && ui.bgvideo, ui && ui.bgambvideo]) {
      if (!v) continue;
      try { v.pause(); } catch { /* ignore */ }
      if (v.getAttribute("src")) { v.removeAttribute("src"); v.load(); }
      v.hidden = true;
    }
  }

  /**
   * 把 storage 里的背景配置应用到面板：
   * - image / animated：CSS background-image（GIF/WebP/APNG 自动播放动画）
   * - video：两个静音循环的 <video>（清晰层 + 虚化氛围层），无控件、无声音
   */
  async function applyBg() {
    if (!ui || !ui.wrap) return;
    let bg = null;
    try {
      const o = await chrome.storage.local.get(BG_KEY);
      bg = o[BG_KEY];
    } catch { /* ignore */ }

    const wrap = ui.wrap;
    const layer = ui.bg;
    const amb = ui.bgamb;
    const hasMedia = !!(bg && (bg.video || bg.image));
    if (!bg || !bg.enabled || !hasMedia) {
      wrap.dataset.bg = "0";
      if (layer) { layer.hidden = true; layer.style.backgroundImage = ""; }
      if (amb) { amb.hidden = true; amb.style.backgroundImage = ""; }
      stopBgVideos();
      return;
    }

    const x = bg.focal && Number.isFinite(bg.focal.x) ? bg.focal.x : 50;
    const y = bg.focal && Number.isFinite(bg.focal.y) ? bg.focal.y : 50;
    wrap.dataset.bg = "1";
    wrap.style.setProperty("--bg-pos", `${x}% ${y}%`);
    wrap.style.setProperty("--bg-blur", `${bg.blur == null ? 28 : bg.blur}px`);
    wrap.style.setProperty("--bg-amb", String(bg.ambient == null ? 0.55 : bg.ambient));
    wrap.style.setProperty("--bg-scrim-a", String(bg.scrim == null ? 0.85 : bg.scrim));

    const isVideo = !!(bg.video && (bg.kind === "video" || !bg.image));
    if (isVideo) {
      for (const v of [ui.bgvideo, ui.bgambvideo]) {
        if (!v) continue;
        v.hidden = false;
        // 强制静音：muted 属性 + 属性值 + volume=0，且不渲染任何控件
        v.muted = true;
        v.defaultMuted = true;
        v.volume = 0;
        v.loop = true;
        v.playsInline = true;
        v.setAttribute("muted", "");
        v.setAttribute("playsinline", "");
        v.setAttribute("loop", "");
        v.removeAttribute("controls");
        if (v.getAttribute("src") !== bg.video) {
          v.src = bg.video;
          v.load();
        }
        const p = v.play();
        if (p && p.catch) p.catch(() => { /* 自动播放被拦截时保持首帧 */ });
      }
      if (layer) { layer.hidden = false; layer.style.backgroundImage = ""; }
      if (amb) { amb.hidden = false; amb.style.backgroundImage = ""; }
      return;
    }

    stopBgVideos();
    const url = `url("${bg.image}")`;
    if (layer) { layer.hidden = false; layer.style.backgroundImage = url; }
    if (amb) { amb.hidden = false; amb.style.backgroundImage = url; }
  }

  // 设置页改完背景，已打开的面板即时生效
  try {
    chrome.storage.onChanged.addListener((changes, area) => {
      if (area === "local" && changes[BG_KEY]) applyBg();
    });
  } catch { /* ignore */ }

  function ensure() {
    // 宿主节点被页面脚本移除、或从未创建时都要重建，否则面板会"消失且唤不回"
    if (!host || !host.isConnected) build();
    ui.wrap.hidden = false;
    applyBg();
    refreshUpdate();
  }

  function setState(state, text) {
    ui.dot.className = "dot" + (state === "busy" ? " busy" : state === "err" ? " err" : "");
    if (text) ui.status.textContent = text;
    const busy = state === "busy";
    ui.btnStop.disabled = !busy;
    ui.btnSel.disabled = busy;
    ui.btnPage.disabled = busy;
    ui.btnShot.disabled = busy;
    ui.btnAuto.disabled = busy;
    ui.btnExpert.disabled = busy;
  }

  function stop() {
    if (port) port.postMessage({ type: "abort" });
    streaming = false;
    setState("idle", "已停止");
  }

  // 一键解题：按设置策略；auto = 选区优先 → 可视区大图（框选截屏）→ 正文兜底
  async function autoAsk() {
    const cfg = await new Promise((r) => chrome.storage.sync.get({ defaultMode: "auto" }, r));
    const mode = cfg.defaultMode || "auto";

    if (mode === "shot") return shotAndAsk();
    if (mode === "page") return ask("page");
    if (mode === "selection") {
      ensure();
      if (!selectionText()) {
        ui.out.innerHTML = `<div class="empty"><h3>没有选中文字</h3><p class="hint">在页面上框选题干后重试，或把「一键解题」策略改回 auto。</p></div>`;
        return;
      }
      return ask("selection");
    }

    const sel = selectionText();
    if (sel) return ask("selection");

    const imgs = Array.from(document.images).filter((i) => {
      const r = i.getBoundingClientRect();
      return r.width >= 240 && r.height >= 120 && r.bottom > 0 && r.top < window.innerHeight;
    });
    if (imgs.length) return shotAndAsk();

    return ask("page");
  }

  function checkConfigured() {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage({ type: "AF_STATE" }, (st) => resolve(st || { configured: true }));
      } catch {
        resolve({ configured: true });
      }
    });
  }

  function showSetup(detail) {
    ui.out.innerHTML =
      `<div class="empty"><h3>还没配置模型</h3>` +
      `<p class="hint">${esc(detail || "先选一种连接方式并填好 Key。")}</p>` +
      `<ul>` +
      `<li><span class="k">直连</span><span>填 Base URL + 模型 + API Key（DeepSeek、通义、硅基流动、Ollama 都有预设）</span></li>` +
      `<li><span class="k">中继</span><span>本机运行 <code>python relay/relay.py</code>，Key 不进浏览器</span></li>` +
      `</ul>` +
      `<div style="margin-top:12px"><button class="btn primary" data-open-cfg="1">打开设置</button></div></div>`;
    setState("err", "未配置");
    const btn = ui.out.querySelector("[data-open-cfg]");
    if (btn) btn.addEventListener("click", () => chrome.runtime.sendMessage({ type: "AF_OPEN_OPTIONS" }));
  }

  async function ask(mode, image, noCache) {
    if (streaming) stop();
    ensure();
    lastAsk = { mode, image };
    // 新一次提问：重置分区状态
    activeSec = 0;
    userPickedTab = false;
    lastAnswerText = "";
    activeSub = {};
    openMenu = null;

    const st = await checkConfigured();
    if (!st.configured) {
      showSetup(st.detail);
      return;
    }

    let body = "";
    let prompt = "";

    if (mode === "image") {
      const extra = selectionText();
      prompt =
        `【页面】${title()}\n【来源】${location.href.slice(0, 200)}\n` +
        `【模式】图片题：直接识别图片中的题干与选项并作答。` +
        `看不清或信息不足时明确说明缺什么，不要编造。\n` +
        (extra ? `【附加上下文】${extra.slice(0, 800)}\n` : "");
    } else {
      if (mode === "selection") {
        body = selectionText();
        if (!body) {
          ui.out.innerHTML = `<div class="empty"><h3>没有选中文字</h3><p class="hint">先框选题干，再点「选区」。</p></div>`;
          return;
        }
      } else {
        body = pageText();
        if (!body) {
          ui.out.innerHTML = `<div class="empty"><h3>没能提取到正文</h3><p class="hint">可能是 PDF / Canvas / 图片题，改用「截屏」或「选区」。</p></div>`;
          return;
        }
      }
      prompt =
        `【页面】${title()}\n【来源】${location.href.slice(0, 200)}\n` +
        `【模式】${mode === "selection" ? "仅解答选中内容" : "从页面正文中找出题目并解答"}\n\n` +
        `----- 内容开始 -----\n${body}\n----- 内容结束 -----`;
    }

    ui.out.innerHTML =
      (image ? `<img class="thumb" src="${image}" alt="题目截图">` : "") +
      `<div class="reason" id="afreason" hidden data-collapsed="0">
         <div class="rhead" id="afrhead">
           <span class="chev"><svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span>
           <span>思考过程</span>
           <span class="rcount" id="afrcount"></span>
         </div>
         <div class="rbody" id="afrbody"></div>
       </div>` +
      `<div id="afanswer"><span class="hint">${image ? "已附带截图，识别中…" : "正在读取题目…"}</span></div>`;
    setState("busy", image ? "识别图片中…" : "生成中…");
    streaming = true;

    // 思考过程折叠开关
    const rhead = ui.out.querySelector("#afrhead");
    if (rhead) {
      rhead.addEventListener("click", () => {
        const r = ui.out.querySelector("#afreason");
        if (!r) return;
        r.dataset.collapsed = r.dataset.collapsed === "1" ? "0" : "1";
      });
    }

    port = chrome.runtime.connect({ name: "af-ask" });
    let acc = "";
    let accR = "";

    // MV3 的 service worker 空闲约 30s 会被回收，推理模型经常要跑几十秒：
    // 每 15s 发一次心跳，重置 SW 的空闲计时，避免中途断开。
    let keepAlive = setInterval(() => {
      try {
        port.postMessage({ type: "ping" });
      } catch { /* 端口已断 */ }
    }, 15000);
    const stopKeepAlive = () => {
      if (keepAlive) {
        clearInterval(keepAlive);
        keepAlive = null;
      }
    };

    port.onMessage.addListener((m) => {
      const box = ui.out.querySelector("#afanswer") || ui.out;
      const rwrap = ui.out.querySelector("#afreason");
      const rbody = ui.out.querySelector("#afrbody");
      const rcount = ui.out.querySelector("#afrcount");

      if (m.type === "reasoning") {
        if (rwrap) {
          rwrap.hidden = false;
          accR += m.text;
          if (rbody) rbody.textContent = accR;
          if (rcount) rcount.textContent = `${accR.length} 字`;
          if (!acc) setState("busy", `思考中…（${accR.length} 字）`);
          if (rbody) rbody.scrollTop = rbody.scrollHeight;
        }
        return;
      }

      if (m.type === "delta") {
        if (!acc && rwrap && !rwrap.hidden) rwrap.dataset.collapsed = "1"; // 答案开始输出→折叠思考
        acc += m.text;
        box.innerHTML = renderAnswer(acc, true);
        scrollActiveTabIntoView();
        ui.out.scrollTop = ui.out.scrollHeight;
      } else if (m.type === "done") {
        streaming = false;
        stopKeepAlive();
        setState("idle", m.cached ? "缓存命中" : m.aborted ? "已停止" : "完成");
        if (!acc) {
          box.innerHTML =
            `<div class="errbox"><b>没有收到内容</b><br>` +
            `<span class="hint">检查本地中继是否在运行，或模型是否把 token 用在了推理上。</span></div>`;
        } else if (m.cached) {
          if (!userPickedTab) activeSec = 0;
          box.innerHTML =
            `<div class="status" style="margin-bottom:6px">来自缓存<button class="mini" data-regen="1">重新生成</button></div>` +
            renderAnswer(acc, false);
          highlightCode(box);
          scrollActiveTabIntoView();
        } else {
          // 流式期间自动跟随最后一段；结束后回到第 1 段，符合「sheet1 先看」的直觉
          if (!userPickedTab) activeSec = 0;
          box.innerHTML = renderAnswer(acc, false);
          highlightCode(box);
          scrollActiveTabIntoView();
          // 兜底：内容里有公式语法但一个公式都没渲染出来 → 说明引擎没加载
          const looksMath = /\\\(|\\\[|\$\$|\$[^$\n]+\$/.test(acc);
          if (!KATEX && looksMath) {
            box.insertAdjacentHTML("beforeend",
              `<div class="errbox" style="margin-top:8px"><b>公式没有渲染</b><br>` +
              `<span class="hint">这个页面上跑的扩展版本（v${AF_VERSION}）没有公式引擎。` +
              `到 <code>edge://extensions</code> 点「重新加载」，再刷新本页。</span></div>`);
          }
        }
      } else if (m.type === "error") {
        streaming = false;
        stopKeepAlive();
        setState("err", "出错了");
        // 区分「连不上」与「上游返回了错误」：两者该给的提示完全不同
        const tail = m.kind === "network"
          ? `<span class="hint">连不上目标地址：确认中继已启动（python relay/relay.py），或到设置里检查 Base URL / 网络。</span>`
          : `<span class="hint">上游已经返回响应，按上面的提示处理；点「重试」可重新请求。</span>`;
        box.innerHTML =
          `<div class="errbox"><b>请求失败</b><br><code>${esc(m.message)}</code><br>` + tail +
          `<div style="margin-top:8px"><button class="mini" data-regen="1">重试</button></div></div>`;
      }
    });

    port.onDisconnect.addListener(() => {
      if (!streaming) return; // 已完成的请求不该被"断开"覆盖状态
      streaming = false;
      stopKeepAlive();
      setState("idle", "连接已断开");
    });

    port.postMessage({ type: "ask", prompt, image: image || null, noCache: !!noCache, expert: expertOn });
  }

  /* ---------------- 外部指令 ---------------- */

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg?.type === "AF_PING") {
      let mhchem = false;
      try {
        if (KATEX) {
          KATEX.renderToString("\\ce{H2O}", { throwOnError: true, strict: "ignore" });
          mhchem = true;
        }
      } catch { mhchem = false; }
      sendResponse({
        ok: true,
        version: AF_VERSION,
        katex: !!KATEX,
        hljs: !!HLJS,
        mhchem
      });
      return false;
    }
    // 调试钩子：只接受来自扩展页（options 等）的调用，网页无法触发
    if (msg?.type === "AF_DEBUG_RENDER" && !_sender?.tab) {
      const html = mdToHtml(String(msg.text || ""));
      const tmp = document.createElement("div");
      tmp.innerHTML = html;
      highlightCode(tmp);
      let mhchem = false;
      try {
        if (KATEX) {
          KATEX.renderToString("\\ce{H2O}", { throwOnError: true, strict: "ignore" });
          mhchem = true;
        }
      } catch { mhchem = false; }
      sendResponse({ html, htmlHl: tmp.innerHTML, katex: !!KATEX, hljs: !!HLJS, mhchem });
      return false;
    }
    if (msg?.type === "AF_TOGGLE") {
      // 先判断当前是否真的开着，再决定开还是关；否则刚重建的面板会被立刻关掉
      const isOpen = !!host && host.isConnected && !!ui && !ui.wrap.hidden;
      if (isOpen) {
        ui.wrap.hidden = true;
      } else {
        ensure();
      }
      sendResponse({ ok: true });
    } else if (msg?.type === "AF_ASK") {
      ensure();
      ask(msg.mode === "selection" ? "selection" : "page");
      sendResponse({ ok: true });
    } else if (msg?.type === "AF_ASK_IMAGE") {
      askImageElement(msg.srcUrl || "");
      sendResponse({ ok: true });
    }
    return false;
  });

  // 页面加载后按设置自动展开
  chrome.storage.sync.get({ autoOpen: false }, (cfg) => {
    if (cfg.autoOpen) ensure();
  });
})();
