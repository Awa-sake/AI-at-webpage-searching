// 配置页逻辑：连接方式 + 中继配置(relay/config.json) + 直连配置(本地存储) + 缓存管理
const DEFAULTS = {
  relay: "http://127.0.0.1:8787",
  model: "deepseek-chat",
  mode: "direct",
  directBase: "https://api.deepseek.com/v1",
  directModel: "deepseek-chat",
  maxChars: 6000,
  autoOpen: false,
  updateUrl: "https://awa-sake.github.io/AI-at-webpage-searching/update.json",
  updateFallbackUrl: "https://cdn.jsdelivr.net/gh/Awa-sake/AI-at-webpage-searching@main/update.json",
  autoCheckUpdate: true,
  skippedVersion: "",
  updateIntervalHours: 6,
  cache: true,
  cacheDays: 7,
  defaultMode: "auto",
  expertMode: false,
  expertMaxTokens: 16384,
  expertPrompt:
    "你是资深教师，正在给学生做「专家级精讲」。\n" +
    "输出必须严格使用下面五个二级标题，标题文字一字不改、顺序不变、不要增加或删除任何小节：" +
    "「## 一、考点解析」「## 二、知识点呈现」「## 三、详细解答」「## 四、易错点与验证」「## 五、延伸」。\n" +
    "不要用一级标题，不要在标题里加其他修饰词，每个标题下都要有实质内容，不允许空标题。\n\n" +
    "## 一、考点解析\n" +
    "列出本题涉及的考点（1-4 条），每条写成「名称：一句话说明它是什么」；" +
    "最后用一句话点明本题考查的层次（记忆/理解/应用/分析）以及为什么这样判断。\n\n" +
    "## 二、知识点呈现\n" +
    "逐个展开上一条列出的知识点：定义或公式、成立条件、常见变形或易混点，并各配一个最小例子。\n\n" +
    "## 三、详细解答\n" +
    "分步骤推导。每一步单独一行，写清「依据（用了哪个知识点或公式）」和「中间结果」；" +
    "最后一行用加粗给出最终答案。\n\n" +
    "## 四、易错点与验证\n" +
    "先列 2-3 个典型错误，逐条说明错在哪；再用另一种方法或代入数值检验答案，明确写出检验结果。\n\n" +
    "## 五、延伸\n" +
    "用一到两句话点出这道题的变式方向（改条件、换问法、加参数），不展开推导。\n\n" +
    "其他要求：公式一律用 LaTeX（行内 $...$，独立 $$...$$）；不要复述题干；" +
    "信息不足时在对应小节里直接说明缺什么，不要编造。",
  systemPrompt:
    "你是答题助手。先给最终答案，再给不超过 4 条要点。" +
    "选择题输出「答案：X」并一句话说明为什么排除其他项；判断题输出「答案：对/错」。" +
    "不要复述题干，不要长篇推理；信息不足时直接说明缺什么，不要编造。"
};

const $ = (id) => document.getElementById(id);
let MODEL_CACHE = [];

const log = (msg) => {
  const t = new Date().toLocaleTimeString();
  $("log").textContent = `[${t}] ${msg}\n` + $("log").textContent;
};

const relayBase = () => ($("relay").value.trim() || DEFAULTS.relay).replace(/\/+$/, "");
const directBase = () => ($("directBase").value.trim() || DEFAULTS.directBase).replace(/\/+$/, "");

/** 与 background.js 保持一致：去掉引号 / Bearer 前缀 / 零宽字符 / 内部空白 */
function cleanKey(raw) {
  let k = String(raw || "");
  k = k.replace(/[\u200B-\u200D\uFEFF]/g, "").trim();
  k = k.replace(/^Bearer\s+/i, "").trim();
  k = k.replace(/^["'`\u201c\u201d\u2018\u2019]+/, "");
  k = k.replace(/["'`\u201c\u201d\u2018\u2019]+$/, "");
  return k.replace(/\s+/g, "");
}

/**
 * 规范化 Base URL：去尾斜杠、去掉误粘的 /chat/completions、缺 /v1 时补上。
 * 网关对路径很敏感：少 /v1 返回 405，多一层返回 404，很难从报错看出来。
 */
function normalizeBase(raw) {
  let b = String(raw || "").trim().replace(/\/+$/, "");
  b = b.replace(/\/chat\/completions$/i, "");
  if (!/\/v\d+[a-z]*$/i.test(b)) b += "/v1";
  return b;
}

/** 用 /models 校验并纠正模型名（大小写、空格、拼写） */
async function fetchModelList(direct, base, key) {
  const url = direct ? base + "/models" : relayBase() + "/v1/models";
  const headers = direct && key ? { Authorization: "Bearer " + key } : {};
  const r = await fetch(url, { headers, cache: "no-store" });
  const text = await r.text();
  let ids = [];
  try {
    const j = JSON.parse(text);
    ids = (j.data || j.models || []).map((m) => m.id || m.name || m).filter(Boolean);
  } catch { /* 非 JSON */ }
  return { ok: r.ok, status: r.status, url, ids, raw: text.slice(0, 200) };
}

function pickModel(ids, wanted) {
  if (!ids.length) return { exact: false, guess: "" };
  const w = String(wanted || "").trim();
  if (ids.includes(w)) return { exact: true, guess: w };
  const low = w.toLowerCase().replace(/\s+/g, "");
  const hit = ids.find((i) => i.toLowerCase().replace(/\s+/g, "") === low);
  return { exact: false, guess: hit || "" };
}

/* ---------------- 连接方式 ---------------- */

function applyMode(mode) {
  const direct = mode === "direct";
  $("cardDirect").hidden = !direct;
  $("cardRelay").hidden = direct;
  $("connHint").innerHTML = direct
    ? "直连模式：不需要中继，扩展直接用浏览器请求上游。"
    : "中继模式需要本机运行 <code>python relay/relay.py</code>，Key 不进浏览器。";
  $("relayBadge").textContent = direct ? "模式：直连 API" : "中继：检测中…";
  $("relayBadge").className = "badge";
  if (!direct) loadRelayConfig();
  else {
    $("demoBadge").textContent = "模式：直连";
    $("demoBadge").className = "badge on";
  }
}

/* ---------------- 中继配置 ---------------- */

async function loadRelayConfig() {
  const base = relayBase();
  try {
    const r = await fetch(base + "/config", { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const c = await r.json();
    $("upstream").value = c.upstream_base_url || "";
    $("model").value = c.model || "";
    $("temperature").value = c.temperature ?? 0.2;
    $("maxTokens").value = c.max_tokens ?? 4096;
    $("timeout").value = c.timeout ?? 120;
    $("vision").checked = !!c.vision;
    $("keyHint").textContent = c.api_key_set
      ? `当前：${c.api_key_masked}（已设置，留空不修改）`
      : "当前：未设置 → 走 demo 模式";

    $("relayBadge").textContent = "中继：在线";
    $("relayBadge").className = "badge on";
    $("demoBadge").textContent = c.demo ? "模式：demo" : "模式：真实模型";
    $("demoBadge").className = "badge " + (c.demo ? "off" : "on");
    log(`已读取中继配置 · 模型 ${c.model} · ${c.demo ? "demo" : "真实调用"}`);
    return c;
  } catch (e) {
    $("relayBadge").textContent = "中继：离线";
    $("relayBadge").className = "badge off";
    $("demoBadge").textContent = "模式：—";
    $("demoBadge").className = "badge";
    log(`读取中继失败：${e.message}（先运行 python relay/relay.py，或切到直连模式）`);
    return null;
  }
}

async function saveRelayConfig() {
  const patch = {
    upstream_base_url: $("upstream").value.trim(),
    model: $("model").value.trim(),
    temperature: Number($("temperature").value) || 0.2,
    max_tokens: Number($("maxTokens").value) || 4096,
    timeout: Number($("timeout").value) || 120,
    vision: $("vision").checked
  };
  const key = cleanKey($("apiKey").value);
  if (key) patch.api_key = key;
  if ($("apiKey").value.trim() && cleanKey($("apiKey").value) !== $("apiKey").value.trim()) {
    log("已自动去掉 Key 里的引号 / 空格 / Bearer 前缀");
  }

  try {
    const r = await fetch(relayBase() + "/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch)
    });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || "HTTP " + r.status);
    $("apiKey").value = "";
    log(`已写入 relay/config.json · 模型 ${j.config.model}`);
    await loadRelayConfig();
    await chrome.storage.sync.set({ model: j.config.model });
  } catch (e) {
    log(`保存失败：${e.message}`);
  }
}

async function testRelay() {
  $("btnTest").disabled = true;
  log("正在测试中继上游…");
  try {
    const r = await fetch(relayBase() + "/config/test", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}"
    });
    const j = await r.json();
    if (j.demo) log("demo 模式：未配置 api_key，未真正请求上游。");
    else if (j.ok) log(`连通正常 · ${j.latency_ms}ms · 模型 ${j.model || "?"} · 回包「${(j.reply || "").slice(0, 40)}」`);
    else log(`连通失败 · ${j.status || "?"} · ${(j.detail || "").slice(0, 160)}`);
  } catch (e) {
    log(`测试失败：${e.message}`);
  } finally {
    $("btnTest").disabled = false;
  }
}

/* ---------------- 直连配置 ---------------- */

async function loadDirect() {
  const st = await chrome.runtime.sendMessage({ type: "AF_DIRECT_KEY_STATE" });
  $("directKeyHint").textContent = st?.has
    ? `当前：${st.masked}（已设置，留空不修改）`
    : "当前：未设置";
  if (st?.dirty) {
    $("directKeyHint").textContent = `当前：${st.masked}（已自动去掉多余的引号/空格/Bearer 前缀）`;
    log("检测到存储里的 API Key 带引号或前缀，已自动清理，无需重新粘贴。");
  }
}

async function saveDirect() {
  const base = normalizeBase(directBase());
  $("directBase").value = base;   // 回显规范化结果，避免以为填的是另一个地址
  const model = $("directModel").value.trim() || DEFAULTS.directModel;
  await chrome.storage.sync.set({ mode: "direct", directBase: base, directModel: model });

  const raw = $("directKey").value;
  const key = cleanKey(raw);
  if (key) {
    await chrome.runtime.sendMessage({ type: "AF_SET_DIRECT_KEY", key });
    $("directKey").value = "";
    if (raw.trim() !== key) log("已自动去掉 Key 里的引号 / 空格 / Bearer 前缀");
  }
  await loadDirect();
  log(`已保存直连配置 · ${base} · 模型 ${model}`);

  // 顺手校验模型名（不阻塞保存）
  const res = await loadModelList(true);
  if (res?.ids?.length) await fixModelField("directModel", true);
}

/** 拉取网关的模型列表（直连走 /models，中继走 /v1/models） */
async function loadModelList(silent) {
  const direct = $("connMode").value === "direct";
  const base = direct ? normalizeBase(directBase()) : relayBase();
  let key = "";
  if (direct) {
    const o = await chrome.storage.local.get("af_direct_key");
    key = cleanKey(o.af_direct_key);
  }
  let res;
  try {
    res = await fetchModelList(direct, base, key);
  } catch (e) {
    if (!silent) log(`拉取模型列表失败：${e.message}`);
    return null;
  }
  const dl = $("modelList");
  if (dl) dl.innerHTML = res.ids.map((id) => `<option value="${id}"></option>`).join("");
  if (!res.ok) {
    if (!silent) {
      log(`拉取模型列表失败 · HTTP ${res.status} · ${res.raw}`);
      if (res.status === 401 || res.status === 403) {
        log("这个 Base URL 不认这把 Key。校园网关请填 https://agi.tongji.edu.cn/v1（公网 api.deepseek.com 不认校内 Key）。");
      }
    }
    return null;
  }
  if (!silent) {
    log(`模型列表 ${res.ids.length} 个：${res.ids.slice(0, 8).join(" / ")}${res.ids.length > 8 ? " …" : ""}`);
  }
  MODEL_CACHE = res.ids;
  return res;
}

/** 模型名大小写/空格纠错：网关对 id 精确匹配，错一个字母就是 500 */
async function fixModelField(inputId, silent) {
  let ids = MODEL_CACHE;
  if (!ids.length) {
    const res = await loadModelList(true);
    ids = res?.ids || [];
  }
  if (!ids.length) return false;
  const cur = $(inputId).value.trim();
  const { exact, guess } = pickModel(ids, cur);
  if (exact) return true;
  if (guess) {
    $(inputId).value = guess;
    if (!silent) log(`模型名已自动纠正：${cur || "(空)"} → ${guess}`);
    return true;
  }
  if (!silent) log(`模型名「${cur}」不在网关列表里，可用：${ids.slice(0, 8).join(" / ")}`);
  return false;
}

async function testDirect() {
  $("btnTestDirect").disabled = true;
  const base = normalizeBase(directBase());
  $("directBase").value = base;

  // 先按网关列表纠正模型名，避免 500「model字段值不正确」
  await fixModelField("directModel", true);
  const model = $("directModel").value.trim() || DEFAULTS.directModel;

  const o = await chrome.storage.local.get("af_direct_key");
  const key = cleanKey(o.af_direct_key);

  log(`直连测试 → ${base}/chat/completions · 模型 ${model}${key ? "" : "（未设置 Key）"}`);
  const t0 = performance.now();
  try {
    const r = await fetch(base + "/chat/completions", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(key ? { Authorization: "Bearer " + key } : {})
      },
      body: JSON.stringify({
        model, stream: false, max_tokens: 64,
        messages: [{ role: "user", content: "ping, reply OK" }]
      })
    });
    const ms = Math.round(performance.now() - t0);
    const text = await r.text();
    if (!r.ok) {
      log(`直连失败 · HTTP ${r.status} · ${text.slice(0, 200)}`);
      if (/model/i.test(text)) {
        await fixModelField("directModel", false);
        log("已按网关列表校正模型名，请再点一次「测试直连」。");
      } else if (r.status === 401 || r.status === 403) {
        log("Key 与地址不匹配：校园网关用 https://agi.tongji.edu.cn/v1；公网 DeepSeek 不认校内 Key。");
      } else if (r.status === 404 || r.status === 405) {
        log("路径不对：Base URL 应是 https://<域名>/v1。");
      }
      return;
    }
    let reply = "";
    try {
      const j = JSON.parse(text);
      reply = j.choices?.[0]?.message?.content || "";
    } catch { /* ignore */ }
    log(`直连正常 · ${ms}ms · 模型 ${model} · 回包「${reply.slice(0, 40)}」` + (key ? "" : "（未设置 Key）"));
  } catch (e) {
    log(`直连失败：${e.message} —— 检查 Base URL、校园网/VPN、以及是否被代理拦截`);
  } finally {
    $("btnTestDirect").disabled = false;
  }
}

/* ---------------- 浏览器设置 ---------------- */

async function loadBrowser() {
  const cfg = { ...DEFAULTS, ...(await chrome.storage.sync.get(DEFAULTS)) };
  $("relay").value = cfg.relay;
  $("maxChars").value = cfg.maxChars;
  $("cacheDays").value = cfg.cacheDays;
  $("defaultMode").value = cfg.defaultMode;
  $("autoOpen").checked = !!cfg.autoOpen;
  $("cache").checked = !!cfg.cache;
  $("systemPrompt").value = cfg.systemPrompt;
  $("connMode").value = cfg.mode || "relay";
  $("directBase").value = cfg.directBase || DEFAULTS.directBase;
  $("directModel").value = cfg.directModel || DEFAULTS.directModel;
  $("expertMode").checked = !!cfg.expertMode;
  $("expertMaxTokens").value = cfg.expertMaxTokens || DEFAULTS.expertMaxTokens;
  $("expertPrompt").value = cfg.expertPrompt || DEFAULTS.expertPrompt;
  $("updateUrl").value = cfg.updateUrl || "";
  $("updateFallbackUrl").value = cfg.updateFallbackUrl || "";
  $("autoCheckUpdate").checked = cfg.autoCheckUpdate !== false;
  $("updateIntervalHours").value = cfg.updateIntervalHours || 6;
  $("updateBadge").textContent = `当前 v${chrome.runtime.getManifest().version}` +
    (cfg.skippedVersion ? `（已忽略 v${cfg.skippedVersion}）` : "");
  return cfg;
}

async function saveBrowser() {
  await chrome.storage.sync.set({
    relay: $("relay").value.trim() || DEFAULTS.relay,
    maxChars: Math.max(500, Math.min(30000, Number($("maxChars").value) || DEFAULTS.maxChars)),
    cacheDays: Math.max(0, Math.min(90, Number($("cacheDays").value) || DEFAULTS.cacheDays)),
    defaultMode: $("defaultMode").value,
    autoOpen: $("autoOpen").checked,
    cache: $("cache").checked,
    systemPrompt: $("systemPrompt").value.trim() || DEFAULTS.systemPrompt,
    mode: $("connMode").value,
    directBase: directBase(),
    directModel: $("directModel").value.trim() || DEFAULTS.directModel,
    expertMode: $("expertMode").checked,
    expertMaxTokens: Math.max(1024, Math.min(32768, Number($("expertMaxTokens").value) || DEFAULTS.expertMaxTokens)),
    expertPrompt: $("expertPrompt").value.trim() || DEFAULTS.expertPrompt,
    updateUrl: $("updateUrl").value.trim(),
    updateFallbackUrl: $("updateFallbackUrl").value.trim(),
    autoCheckUpdate: $("autoCheckUpdate").checked,
    updateIntervalHours: Math.max(1, Math.min(168, Number($("updateIntervalHours").value) || 6))
  });
  log("已保存浏览器设置");
}

/* ---------------- 更新自检 ---------------- */

async function saveUpdate() {
  await chrome.storage.sync.set({
    updateUrl: $("updateUrl").value.trim(),
    updateFallbackUrl: $("updateFallbackUrl").value.trim(),
    autoCheckUpdate: $("autoCheckUpdate").checked,
    updateIntervalHours: Math.max(1, Math.min(168, Number($("updateIntervalHours").value) || 6))
  });
  log(`已保存更新设置 · ${$("updateUrl").value.trim() || "(未配置更新源)"}`);
}

async function doCheckUpdate() {
  $("btnCheckUpdate").disabled = true;
  const box = $("updateResult");
  box.textContent = "正在检查…";
  try {
    const r = await chrome.runtime.sendMessage({ type: "AF_CHECK_UPDATE", force: true });
    if (!r) {
      box.textContent = "检查失败：后台无响应（再点一次即可）";
      return;
    }
    if (!r.ok) {
      const map = {
        "no-url": "还没有填更新源 URL",
        "insecure-url": "更新源必须是 https（本机 127.0.0.1 可用 http）",
        "bad-manifest": "update.json 格式不对（至少要有 version 字段）",
        "timeout": "请求超时（8s）",
      };
      box.textContent = "检查失败：" + (map[r.reason] || r.reason) + `（当前 v${r.current}）`;
      return;
    }
    if (r.update) {
      box.innerHTML =
        `<b>发现新版本 v${r.update.version}</b>（当前 v${r.current}）` +
        (r.update.date ? ` · ${r.update.date}` : "") +
        (r.update.notes ? `<br>${r.update.notes.replace(/</g, "&lt;")}` : "") +
        (r.update.url ? ` <button class="preset" id="btnGotoUpdate">去下载</button>` : "");
      const go = $("btnGotoUpdate");
      if (go) go.addEventListener("click", () =>
        chrome.runtime.sendMessage({ type: "AF_OPEN_URL", url: r.update.url }));
      log(`发现新版本 v${r.update.version}（当前 v${r.current}）`);
    } else {
      box.textContent = `已是最新版本（v${r.current}${r.latest ? `，源上 v${r.latest}` : ""}）`;
      log("已是最新版本");
    }
  } catch (e) {
    box.textContent = "检查失败：" + e.message;
  } finally {
    $("btnCheckUpdate").disabled = false;
  }
}

/** 只保存专家模式相关的三项，方便单独调 */
async function saveExpert() {
  await chrome.storage.sync.set({
    expertMode: $("expertMode").checked,
    expertMaxTokens: Math.max(1024, Math.min(32768, Number($("expertMaxTokens").value) || DEFAULTS.expertMaxTokens)),
    expertPrompt: $("expertPrompt").value.trim() || DEFAULTS.expertPrompt
  });
  log(`已保存专家模式：${$("expertMode").checked ? "默认开启" : "默认关闭"} · max_tokens ${$("expertMaxTokens").value}`);
}

/* ---------------- 自定义背景 ---------------- */

const BG_KEY = "af_bg";
const BG_DEFAULTS = { enabled: true, blur: 28, ambient: 0.55, scrim: 0.85 };

function loadImageEl(src) {
  return new Promise((res, rej) => {
    const im = new Image();
    im.onload = () => res(im);
    im.onerror = () => rej(new Error("图片解码失败"));
    im.src = src;
  });
}

function readAsDataUrl(file) {
  return new Promise((res, rej) => {
    const fr = new FileReader();
    fr.onload = () => res(String(fr.result || ""));
    fr.onerror = () => rej(new Error("文件读取失败"));
    fr.readAsDataURL(file);
  });
}

/** 背景素材类型：video（视频）/ animated（GIF/WebP/APNG 动图）/ image（静态图） */
function bgKindOf(file) {
  const t = String(file.type || "").toLowerCase();
  const n = String(file.name || "").toLowerCase();
  if (t.startsWith("video/") || /\.(mp4|webm|ogv|mov|m4v)$/.test(n)) return "video";
  if (t === "image/gif" || t === "image/apng" || t === "image/webp" || /\.(gif|apng|webp)$/.test(n)) return "animated";
  return "image";
}

/** 从 48×48 的像素里算显著区重心（亮度梯度 Sobel 近似） */
function focalFromData(d, S) {
  const lum = (i) => 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];

  let sx = 0, sy = 0, sw = 0;
  for (let y = 1; y < S - 1; y++) {
    for (let x = 1; x < S - 1; x++) {
      const i = (y * S + x) * 4;
      const gx = lum(i + 4) - lum(i - 4);
      const gy = lum(i + S * 4) - lum(i - S * 4);
      const e = Math.sqrt(gx * gx + gy * gy);
      if (e > 24) { sx += x * e; sy += y * e; sw += e; }
    }
  }
  if (!sw) return { x: 50, y: 50 };
  const x = Math.min(85, Math.max(15, Math.round((sx / sw) / S * 100)));
  const y = Math.min(85, Math.max(15, Math.round((sy / sw) / S * 100)));
  return { x, y };
}

/** 智能裁切：缩到 48×48 用亮度梯度算显著区重心，作为 background-position 焦点 */
function computeFocal(img) {
  const S = 48;
  const c = document.createElement("canvas");
  c.width = S; c.height = S;
  const ctx = c.getContext("2d");
  ctx.drawImage(img, 0, 0, S, S);
  return focalFromData(ctx.getImageData(0, 0, S, S).data, S);
}

/** 视频：读首帧尺寸 + 用首帧算焦点（解码失败则回退居中） */
async function videoMeta(dataUrl) {
  const v = document.createElement("video");
  v.muted = true;
  v.playsInline = true;
  v.preload = "auto";
  try {
    await new Promise((res, rej) => {
      let settled = false;
      const done = () => { if (!settled) { settled = true; res(); } };
      v.onloadedmetadata = done;
      v.onloadeddata = done;
      v.onerror = () => { if (!settled) { settled = true; rej(new Error("视频解码失败（格式或编码不受支持）")); } };
      setTimeout(done, 5000);
      v.src = dataUrl;
      v.load();
    });
    const w = v.videoWidth || 0;
    const h = v.videoHeight || 0;
    if (!w || !h) return { focal: { x: 50, y: 50 }, w: 0, h: 0 };
    let focal = { x: 50, y: 50 };
    if (v.readyState < 2) {
      await new Promise((res) => {
        let done = false;
        const finish = () => { if (!done) { done = true; res(); } };
        v.addEventListener("loadeddata", finish, { once: true });
        setTimeout(finish, 1500);
      });
    }
    if (v.readyState >= 2) {
      try {
        const S = 48;
        const c = document.createElement("canvas");
        c.width = S; c.height = S;
        const ctx = c.getContext("2d");
        ctx.drawImage(v, 0, 0, S, S);
        focal = focalFromData(ctx.getImageData(0, 0, S, S).data, S);
      } catch { /* 取帧失败就用居中 */ }
    }
    return { focal, w, h };
  } finally {
    v.removeAttribute("src");
    v.load();
  }
}

const BG_MAX_ANIMATED = 12 * 1024 * 1024; // 动图原样保存（保留动画），上限 12MB
const BG_MAX_VIDEO = 15 * 1024 * 1024;    // 视频原样保存，上限 15MB
const BG_MAX_STATIC = 25 * 1024 * 1024;   // 静态图会压到长边 ≤1600 / JPEG

async function processBgFile(file) {
  const kind = bgKindOf(file);
  const prev = (await chrome.storage.local.get(BG_KEY))[BG_KEY] || {};
  const base = { ...BG_DEFAULTS, ...prev, enabled: true, ts: Date.now() };

  if (kind === "video") {
    if (file.size > BG_MAX_VIDEO) {
      throw new Error(`视频过大（${(file.size / 1048576).toFixed(1)} MB），请压到 ${BG_MAX_VIDEO / 1048576} MB 以内`);
    }
    const dataUrl = await readAsDataUrl(file);
    const meta = await videoMeta(dataUrl);
    const bg = {
      ...base,
      kind: "video",
      video: dataUrl,
      mime: file.type || "video/mp4",
      image: "",
      focal: meta.focal,
      w: meta.w,
      h: meta.h,
      bytes: Math.round(dataUrl.length * 0.75)
    };
    await chrome.storage.local.set({ [BG_KEY]: bg });
    return bg;
  }

  if (kind === "animated") {
    if (file.size > BG_MAX_ANIMATED) {
      throw new Error(`动图过大（${(file.size / 1048576).toFixed(1)} MB），请压到 ${BG_MAX_ANIMATED / 1048576} MB 以内`);
    }
    const dataUrl = await readAsDataUrl(file);
    const img = await loadImageEl(dataUrl);
    const bg = {
      ...base,
      kind: "animated",
      image: dataUrl,
      mime: file.type || "image/gif",
      video: "",
      focal: computeFocal(img),
      w: img.naturalWidth || img.width,
      h: img.naturalHeight || img.height,
      bytes: Math.round(dataUrl.length * 0.75)
    };
    await chrome.storage.local.set({ [BG_KEY]: bg });
    return bg;
  }

  // 静态图：压缩成 JPEG
  if (file.size > BG_MAX_STATIC) {
    throw new Error(`图片过大（${(file.size / 1048576).toFixed(1)} MB），请压到 ${BG_MAX_STATIC / 1048576} MB 以内`);
  }
  const url = URL.createObjectURL(file);
  try {
    const img = await loadImageEl(url);
    const maxSide = 1600;
    const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
    const w = Math.max(1, Math.round(img.width * scale));
    const h = Math.max(1, Math.round(img.height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    canvas.getContext("2d").drawImage(img, 0, 0, w, h);

    const focal = computeFocal(img);
    let q = 0.82;
    let dataUrl = canvas.toDataURL("image/jpeg", q);
    while (dataUrl.length > 2.5 * 1024 * 1024 * 1.34 && q > 0.5) {
      q -= 0.1;
      dataUrl = canvas.toDataURL("image/jpeg", q);
    }
    const bg = {
      ...base,
      kind: "image",
      image: dataUrl,
      mime: "image/jpeg",
      video: "",
      focal,
      w, h,
      bytes: Math.round(dataUrl.length * 0.75)
    };
    await chrome.storage.local.set({ [BG_KEY]: bg });
    return bg;
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function loadBg() {
  const bg = (await chrome.storage.local.get(BG_KEY))[BG_KEY] || null;
  $("bgEnabled").checked = !bg || bg.enabled !== false;
  $("bgBlur").value = bg?.blur ?? BG_DEFAULTS.blur;
  $("bgAmbient").value = bg?.ambient ?? BG_DEFAULTS.ambient;
  $("bgScrim").value = bg?.scrim ?? BG_DEFAULTS.scrim;
  const prev = $("bgPreview");
  prev.innerHTML = "";
  prev.style.backgroundImage = "";
  const kind = bg?.kind || "image";
  if (bg && (bg.video || bg.image)) {
    const pos = `${bg.focal?.x ?? 50}% ${bg.focal?.y ?? 50}%`;
    prev.style.backgroundPosition = pos;
    const size = `${bg.w || "?"}×${bg.h || "?"}`;
    const kb = Math.round((bg.bytes || 0) / 1024);
    if (kind === "video" && bg.video) {
      const v = document.createElement("video");
      v.muted = true;
      v.defaultMuted = true;
      v.loop = true;
      v.autoplay = true;
      v.playsInline = true;
      v.setAttribute("muted", "");
      v.setAttribute("playsinline", "");
      v.preload = "auto";
      v.src = bg.video;
      v.style.cssText = `display:block;width:100%;height:100%;object-fit:cover;object-position:${pos};border-radius:9px;pointer-events:none`;
      prev.appendChild(v);
      v.play().catch(() => {});
      $("bgHint").textContent = `已设置 · 视频 ${size} · 约 ${kb} KB · 静音循环播放`;
    } else {
      prev.style.backgroundImage = `url("${bg.image}")`;
      const label = kind === "animated" ? "动图" : "图片";
      $("bgHint").textContent = `已设置 · ${label} ${size} · 约 ${kb} KB · 焦点 ${bg.focal?.x ?? 50}%/${bg.focal?.y ?? 50}%`;
    }
  } else {
    $("bgHint").textContent = "未设置背景（支持图片 / 动图 / 视频）";
  }
  return bg;
}

async function saveBg() {
  const cur = (await chrome.storage.local.get(BG_KEY))[BG_KEY] || {};
  if (!cur.image && !cur.video) {
    log("还没有选择素材，先点「选择图片 / 视频」上传一个。");
    return;
  }
  const bg = {
    ...cur,
    enabled: $("bgEnabled").checked,
    blur: Math.max(0, Math.min(80, Number($("bgBlur").value) || 0)),
    ambient: Math.max(0, Math.min(1, Number($("bgAmbient").value) || 0)),
    scrim: Math.max(0, Math.min(1, Number($("bgScrim").value) || 0))
  };
  await chrome.storage.local.set({ [BG_KEY]: bg });
  const kindLabel = { video: "视频（静音循环）", animated: "动图", image: "图片" }[bg.kind || "image"] || "图片";
  log(`背景设置已保存 · ${kindLabel} · 模糊 ${bg.blur}px · 氛围 ${bg.ambient} · 遮罩 ${bg.scrim}${bg.enabled ? "" : "（已停用）"}`);
}

/* ---------------- 缓存 ---------------- */

async function refreshCacheStat() {
  const s = await chrome.runtime.sendMessage({ type: "AF_CACHE_STATS" });
  if (!s) {
    $("cacheStat").textContent = "缓存：service worker 未响应";
    return;
  }
  const kb = s.bytes / 1024;
  $("cacheStat").textContent =
    `缓存：${s.count} 条 · 约 ${kb < 10 ? kb.toFixed(1) : Math.round(kb)} KB`;
}

/* ---------------- 绑定 ---------------- */

$("connMode").addEventListener("change", async () => {
  const mode = $("connMode").value;
  await chrome.storage.sync.set({ mode });
  applyMode(mode);
});

$("btnSaveRelay").addEventListener("click", saveRelayConfig);
$("btnTest").addEventListener("click", testRelay);
$("btnReload").addEventListener("click", loadRelayConfig);
$("btnSaveDirect").addEventListener("click", saveDirect);
// 常见服务预设：一键填 Base URL + 模型，用户只需要再贴 Key
document.querySelectorAll("button.preset").forEach((btn) => {
  btn.addEventListener("click", () => {
    $("directBase").value = btn.dataset.base;
    $("directModel").value = btn.dataset.model;
    log(`已填入预设：${btn.textContent} → ${btn.dataset.base} · ${btn.dataset.model}（还需要填 API Key 并保存）`);
  });
});
$("btnTestDirect").addEventListener("click", testDirect);
$("btnFetchModels").addEventListener("click", async () => {
  $("btnFetchModels").disabled = true;
  try {
    const res = await loadModelList(false);
    if (res?.ids?.length) {
      // 顺手把当前模型名纠到列表里的精确写法
      await fixModelField($("connMode").value === "direct" ? "directModel" : "model", false);
    }
  } finally {
    $("btnFetchModels").disabled = false;
  }
});
$("btnClearDirectKey").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: "AF_SET_DIRECT_KEY", key: "" });
  await loadDirect();
  log("已清除直连 Key");
});

// 检测当前网页标签页里 content script 的渲染组件状态
$("btnProbeRender").addEventListener("click", async () => {
  const tabs = await chrome.tabs.query({ currentWindow: true });
  const target = tabs.filter((t) => /^https?:\/\//.test(t.url || "")).pop();
  const badge = $("renderBadge");
  if (!target) {
    badge.textContent = "渲染组件：当前窗口没有网页标签页";
    badge.className = "badge off";
    log("先打开一个 http/https 网页，再点检测。");
    return;
  }
  try {
    const st = await chrome.tabs.sendMessage(target.id, { type: "AF_PING" });
    const parts = [
      `v${st?.version || "?"}`,
      st?.katex ? "KaTeX ✓" : "KaTeX ✗",
      st?.mhchem ? "mhchem ✓" : "mhchem ✗",
      st?.hljs ? "highlight.js ✓" : "highlight.js ✗"
    ];
    const allOk = st?.katex && st?.hljs;
    badge.textContent = parts.join(" · ");
    badge.className = "badge " + (allOk ? "on" : "off");
    log(allOk
      ? `渲染组件正常：${parts.join(" · ")}`
      : `渲染组件缺失（${parts.join(" · ")}）：到 edge://extensions 点「重新加载」，然后刷新该网页。`);
  } catch {
    badge.textContent = "渲染组件：该标签页未注入脚本";
    badge.className = "badge off";
    log("该标签页没有 content script（扩展装好之前就开着？）。刷新一次，或先点「呼出悬浮窗」。");
  }
});

$("btnSaveBrowser").addEventListener("click", saveBrowser);

// 自定义背景
$("bgFile").addEventListener("change", async (e) => {
  const f = e.target.files && e.target.files[0];
  if (!f) return;
  $("bgHint").textContent = "处理中…";
  try {
    const bg = await processBgFile(f);
    await loadBg();
    log(`背景已设置 · ${({ video: "视频（静音循环）", animated: "动图", image: "图片" }[bg.kind || "image"])} · ${bg.w}×${bg.h} · 约 ${Math.round(bg.bytes / 1024)} KB · 焦点 ${bg.focal.x}%/${bg.focal.y}%`);
  } catch (err) {
    $("bgHint").textContent = "处理失败";
    log(`背景处理失败：${err.message}`);
  }
});
$("btnSaveBg").addEventListener("click", saveBg);
$("btnRemoveBg").addEventListener("click", async () => {
  await chrome.storage.local.remove(BG_KEY);
  await loadBg();
  log("已移除背景");
});
$("btnSaveUpdate").addEventListener("click", saveUpdate);
$("btnCheckUpdate").addEventListener("click", doCheckUpdate);
$("btnClearSkip").addEventListener("click", async () => {
  await chrome.storage.sync.set({ skippedVersion: "" });
  await loadBrowser();
  log("已清除「忽略的版本」");
});
$("btnSaveExpert").addEventListener("click", saveExpert);
$("btnExpertDefault").addEventListener("click", async () => {
  $("expertPrompt").value = DEFAULTS.expertPrompt;
  await chrome.storage.sync.set({ expertPrompt: DEFAULTS.expertPrompt });
  log("专家模式提示词已恢复默认");
});
$("btnDefaults").addEventListener("click", async () => {
  await chrome.storage.sync.set(DEFAULTS);
  await loadBrowser();
  applyMode(DEFAULTS.mode);
  log("浏览器设置已恢复默认");
});
$("btnCacheClear").addEventListener("click", async () => {
  const r = await chrome.runtime.sendMessage({ type: "AF_CACHE_CLEAR" });
  log(`已清空缓存：${r?.removed ?? 0} 条`);
  refreshCacheStat();
});
$("btnCacheStat").addEventListener("click", refreshCacheStat);
$("relay").addEventListener("change", loadRelayConfig);

// 在本窗口里挑一个普通网页标签页，直接注入并呼出悬浮窗
$("btnToggleTab").addEventListener("click", async () => {
  const tabs = await chrome.tabs.query({ currentWindow: true });
  const target = tabs.filter((t) => /^https?:\/\//.test(t.url || "")).pop();
  if (!target) {
    log("当前窗口没有 http/https 网页标签页，先打开一个网页再试。");
    return;
  }
  const r = await chrome.runtime.sendMessage({ type: "AF_TOGGLE_TAB", tabId: target.id });
  if (r?.ok) log(`已在该标签页呼出/收起悬浮窗：${(target.url || "").slice(0, 70)}`);
  else log(`呼出失败（${r?.reason || "未知"}）——edge:// 等受限页面不支持注入`);
});

(async () => {
  const cfg = await loadBrowser();
  applyMode(cfg.mode || "relay");
  await loadDirect();
  await refreshCacheStat();
})();
