// Service worker: 唯一负责网络请求的地方（扩展源，不受页面 CORS 限制）
const DEFAULTS = {
  relay: "http://127.0.0.1:8787",
  // 发布版默认走公网直连：不依赖本机中继，用户填自己的 Key 即可
  model: "deepseek-chat",
  mode: "direct",
  directBase: "https://api.deepseek.com/v1",
  directModel: "deepseek-chat",
  maxChars: 6000,
  systemPrompt:
    "你是答题助手。先给最终答案，再给不超过 4 条要点。" +
    "选择题输出「答案：X」并一句话说明为什么排除其他项；判断题输出「答案：对/错」。" +
    "不要复述题干，不要长篇推理；信息不足时直接说明缺什么，不要编造。",

  // ---- 专家模式：定位考点 → 讲知识点 → 分步详解 → 易错点与验证 ----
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
  autoOpen: false,
  // ---- 更新自检 ----
  // 默认指向 jsDelivr 镜像（国内可直连；raw.githubusercontent.com 常被墙）
  updateUrl: "https://awa-sake.github.io/AI-at-webpage-searching/update.json",
  updateFallbackUrl: "https://cdn.jsdelivr.net/gh/Awa-sake/AI-at-webpage-searching@main/update.json",
  autoCheckUpdate: true,
  skippedVersion: "",
  updateIntervalHours: 6,
  cache: true,
  cacheDays: 7,
  defaultMode: "auto" // auto | selection | page | shot
};

const CACHE_PREFIX = "afc:";
const CACHE_MAX = 200;
const DIRECT_KEY = "af_direct_key";
const UPDATE_KEY = "af_update_info";
const UPDATE_CHECKED_AT = "af_update_checked_at";

/* ---------------- 版本比较 / 更新自检 ---------------- */

function parseVer(v) {
  const m = String(v || "").trim().match(/^v?(\d+)\.(\d+)\.(\d+)/);
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
}

/** 返回 1 / 0 / -1（a 比 b 新 / 相同 / 旧） */
function cmpVer(a, b) {
  const pa = parseVer(a), pb = parseVer(b);
  if (!pa || !pb) return 0;
  for (let i = 0; i < 3; i++) {
    if (pa[i] !== pb[i]) return pa[i] > pb[i] ? 1 : -1;
  }
  return 0;
}

/**
 * 检查更新。
 * - 只在 https（或本机 http）上拉取，8s 超时，限制响应体大小
 * - 只读 JSON 里的 version/notes/url，绝不执行任何远程代码、绝不自动安装
 */
async function checkUpdate(force) {
  const cfg = await getCfg();
  const current = chrome.runtime.getManifest().version;
  const isSafe = (u) =>
    /^https:\/\//i.test(u) || /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?\//i.test(u);
  // 主源 + 兜底源（jsDelivr 的 @main 有小时级缓存，Pages 更快）
  const urls = [cfg.updateUrl, cfg.updateFallbackUrl]
    .map((s) => String(s || "").trim())
    .filter((u) => u && isSafe(u));
  if (!urls.length) {
    const anyUrl = String(cfg.updateUrl || "").trim() || String(cfg.updateFallbackUrl || "").trim();
    return { ok: false, reason: anyUrl ? "insecure-url" : "no-url", current };
  }

  // 节流：非强制时，intervalHours 内不重复请求
  if (!force) {
    const o = await chrome.storage.local.get(UPDATE_CHECKED_AT);
    const last = Number(o[UPDATE_CHECKED_AT] || 0);
    const gap = (Number(cfg.updateIntervalHours) || 6) * 3600 * 1000;
    if (Date.now() - last < gap) {
      const cached = await chrome.storage.local.get(UPDATE_KEY);
      return { ok: true, throttled: true, current, update: cached[UPDATE_KEY] || null };
    }
  }

  // 依次尝试主源与兜底源；任一成功即返回
  let lastReason = "";
  for (const url of urls) {
    try {
      const ctl = new AbortController();
      const timer = setTimeout(() => ctl.abort(), 8000);
      const r = await fetch(url, { cache: "no-store", signal: ctl.signal });
      clearTimeout(timer);
      if (!r.ok) { lastReason = `http-${r.status}`; continue; }
      const text = (await r.text()).slice(0, 20000);
      const j = JSON.parse(text);
      const latest = String(j.version || "").trim();
      if (!parseVer(latest)) { lastReason = "bad-manifest"; continue; }

      await chrome.storage.local.set({ [UPDATE_CHECKED_AT]: Date.now() });

      if (cmpVer(latest, current) <= 0 || latest === String(cfg.skippedVersion || "")) {
        await chrome.storage.local.remove(UPDATE_KEY);
        return { ok: true, current, latest, update: null, source: url };
      }

      const info = {
        version: latest,
        notes: String(j.notes || "").slice(0, 500),
        url: String(j.url || "").slice(0, 500),
        date: String(j.date || "").slice(0, 40),
        ts: Date.now()
      };
      await chrome.storage.local.set({ [UPDATE_KEY]: info });
      return { ok: true, current, latest, update: info, source: url };
    } catch (e) {
      lastReason = e.name === "AbortError" ? "timeout" : String(e.message || e);
    }
  }
  return { ok: false, current, reason: lastReason || "all-failed" };
}

/**
 * 清洗 API Key：用户经常把 JSON 里的 "sk-xxx"（带引号）或 "Bearer sk-xxx"
 * 整个粘进来，网关会直接 403「密钥不存在」。这里统一处理。
 */
function cleanKey(raw) {
  let k = String(raw || "");
  k = k.replace(/[\u200B-\u200D\uFEFF]/g, "");   // 零宽字符 / BOM
  k = k.trim();
  k = k.replace(/^Bearer\s+/i, "").trim();        // 误带的前缀
  k = k.replace(/^["'`\u201c\u201d\u2018\u2019]+/, "");  // 起始引号（含中文引号）
  k = k.replace(/["'`\u201c\u201d\u2018\u2019]+$/, "");  // 结尾引号
  k = k.replace(/\s+/g, "");                      // 中间混入的空格/换行
  return k;
}

async function getDirectKey() {
  const o = await chrome.storage.local.get(DIRECT_KEY);
  const raw = String(o[DIRECT_KEY] || "");
  const k = cleanKey(raw);
  // 自愈：把历史遗留的脏值（带引号/Bearer）就地改写，用户不用重新粘贴
  if (raw && raw !== k) {
    await chrome.storage.local.set({ [DIRECT_KEY]: k });
    console.warn("[AnswerFloat] 已自动清理存储里的 API Key（含引号/空格/Bearer）");
  }
  return k;
}

/** 规范化 Base URL：去尾斜杠、去掉误粘的 /chat/completions、缺 /v1 时补上 */
function normalizeBase(raw) {
  let b = String(raw || "").trim().replace(/\/+$/, "");
  b = b.replace(/\/chat\/completions$/i, "");
  if (!/\/v\d+[a-z]*$/i.test(b)) b += "/v1";
  return b;
}

function hashKey(s) {
  let h = 5381;
  for (let i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) | 0;
  return (h >>> 0).toString(36);
}

async function cacheGet(key, days) {
  const got = await chrome.storage.local.get(key);
  const v = got[key];
  if (!v || typeof v.text !== "string") return null;
  if (Date.now() - v.t > days * 86400000) {
    chrome.storage.local.remove(key);
    return null;
  }
  return v.text;
}

async function cachePut(key, text) {
  await chrome.storage.local.set({ [key]: { t: Date.now(), text } });
  const all = await chrome.storage.local.get(null);
  const keys = Object.keys(all).filter((k) => k.startsWith(CACHE_PREFIX));
  if (keys.length > CACHE_MAX) {
    keys.sort((a, b) => (all[a]?.t || 0) - (all[b]?.t || 0));
    await chrome.storage.local.remove(keys.slice(0, keys.length - CACHE_MAX));
  }
}

async function cacheStats() {
  const all = await chrome.storage.local.get(null);
  const keys = Object.keys(all).filter((k) => k.startsWith(CACHE_PREFIX));
  return { count: keys.length, bytes: JSON.stringify(
    keys.reduce((o, k) => ((o[k] = all[k]), o), {})).length };
}

async function cacheClear() {
  const all = await chrome.storage.local.get(null);
  const keys = Object.keys(all).filter((k) => k.startsWith(CACHE_PREFIX));
  if (keys.length) await chrome.storage.local.remove(keys);
  return { removed: keys.length };
}

async function getCfg() {
  const got = await chrome.storage.sync.get(DEFAULTS);
  return { ...DEFAULTS, ...got };
}

/* ---------- 内容脚本兜底注入：解决"扩展装好前就开着的标签页呼不出来" ---------- */

async function pingContent(tabId) {
  try {
    const r = await chrome.tabs.sendMessage(tabId, { type: "AF_PING" });
    return !!r?.ok;
  } catch {
    return false;
  }
}

async function ensureContent(tabId) {
  if (await pingContent(tabId)) return true;
  try {
    await chrome.scripting.executeScript({
      target: { tabId },
      files: ["src/content.js"]
    });
    await new Promise((r) => setTimeout(r, 120));
    return await pingContent(tabId);
  } catch (e) {
    console.warn("[AnswerFloat] 兜底注入失败（受限页面？）:", e.message);
    return false;
  }
}

async function togglePanel(tabId) {
  if (!tabId) return { ok: false, reason: "no-tab" };
  if (!(await ensureContent(tabId))) {
    // 受限页面（edge:// / 应用商店 / PDF 阅读器）——在图标上闪一个红叉
    try {
      await chrome.action.setBadgeBackgroundColor({ tabId, color: "#dc2626" });
      await chrome.action.setBadgeText({ tabId, text: "×" });
      setTimeout(() => chrome.action.setBadgeText({ tabId, text: "" }).catch(() => {}), 3000);
    } catch { /* ignore */ }
    return { ok: false, reason: "unsupported-page" };
  }
  try {
    await chrome.tabs.sendMessage(tabId, { type: "AF_TOGGLE" });
    return { ok: true };
  } catch (e) {
    return { ok: false, reason: String(e.message || e) };
  }
}

chrome.runtime.onInstalled.addListener(async (details) => {
  const cfg = await getCfg();
  await chrome.storage.sync.set(cfg);
  // 首次安装直接打开配置页：否则用户点开面板只会看到"还没配置模型"，不知道去哪填
  if (details && details.reason === "install") {
    chrome.runtime.openOptionsPage().catch(() => {});
  }
  // 安装/更新后做一次更新自检（受节流控制）
  checkUpdate(false).catch(() => {});
  chrome.contextMenus.create({
    id: "af-ask-selection",
    title: "用悬浮窗解答选中内容",
    contexts: ["selection"]
  });
  chrome.contextMenus.create({
    id: "af-ask-image",
    title: "用悬浮窗解答这张图片",
    contexts: ["image"]
  });
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (!tab?.id) return;
  if (info.menuItemId === "af-ask-selection") {
    try {
      if (!(await ensureContent(tab.id))) return;
      await chrome.tabs.sendMessage(tab.id, {
        type: "AF_ASK",
        mode: "selection",
        text: info.selectionText || ""
      });
    } catch (e) {
      console.warn("[AnswerFloat] 无法投递到该页面:", e.message);
    }
  } else if (info.menuItemId === "af-ask-image") {
    try {
      if (!(await ensureContent(tab.id))) return;
      await chrome.tabs.sendMessage(tab.id, {
        type: "AF_ASK_IMAGE",
        srcUrl: info.srcUrl || ""
      });
    } catch (e) {
      console.warn("[AnswerFloat] 图片指令投递失败:", e.message);
    }
  }
});

chrome.commands.onCommand.addListener(async (cmd, tab) => {
  if (cmd !== "toggle-panel") return;
  // commands 回调自带 tab，比 query 可靠（多窗口/SW 无焦点窗口时 query 会拿空）
  let id = tab?.id;
  if (!id) {
    const [t] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    id = t?.id;
  }
  await togglePanel(id);
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg?.type === "AF_TOGGLE_TAB") {
    (async () => {
      let id = msg.tabId;
      if (!id) {
        const [t] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
        id = t?.id;
      }
      sendResponse(await togglePanel(id));
    })();
    return true;
  }
  if (msg?.type === "AF_OPEN_OPTIONS") {
    chrome.runtime.openOptionsPage();
    sendResponse({ ok: true });
    return false;
  }
  if (msg?.type === "AF_CAPTURE") {
    // 截取当前可见视口；content script 侧按 rect 裁剪
    const winId = sender?.tab?.windowId;
    chrome.tabs.captureVisibleTab(
      winId ?? chrome.windows.WINDOW_ID_CURRENT,
      { format: "png" },
      (dataUrl) => {
        if (chrome.runtime.lastError) {
          sendResponse({ error: chrome.runtime.lastError.message });
        } else {
          sendResponse({ dataUrl });
        }
      }
    );
    return true; // 异步响应
  }
  if (msg?.type === "AF_STATE") {
    (async () => {
      const cfg = await getCfg();
      const direct = (cfg.mode || "relay") === "direct";
      let configured = false;
      let detail = "";
      if (direct) {
        const key = await getDirectKey();
        configured = !!key && !!String(cfg.directBase || "").trim();
        detail = configured ? "" : "直连模式还没填 API Key";
      } else {
        try {
          const r = await fetch(String(cfg.relay || "").replace(/\/+$/, "") + "/health", {
            signal: AbortSignal.timeout(1500)
          });
          configured = r.ok;
          detail = configured ? "" : "本地中继没有响应";
        } catch {
          configured = false;
          detail = "本地中继没有响应";
        }
      }
      sendResponse({ mode: direct ? "direct" : "relay", configured, detail });
    })();
    return true;
  }
  if (msg?.type === "AF_DIRECT_KEY_STATE") {
    (async () => {
      const o = await chrome.storage.local.get(DIRECT_KEY);
      const raw = String(o[DIRECT_KEY] || "");
      const clean = cleanKey(raw);
      if (raw && raw !== clean) {
        await chrome.storage.local.set({ [DIRECT_KEY]: clean });
      }
      sendResponse({
        has: !!clean,
        masked: clean ? "*".repeat(Math.max(0, clean.length - 4)) + clean.slice(-4) : "",
        dirty: !!raw && raw !== clean
      });
    })();
    return true;
  }
  if (msg?.type === "AF_SET_DIRECT_KEY") {
    (async () => {
      const k = cleanKey(msg.key);
      if (k) await chrome.storage.local.set({ [DIRECT_KEY]: k });
      else await chrome.storage.local.remove(DIRECT_KEY);
      sendResponse({ ok: true, has: !!k, cleaned: String(msg.key || "") !== k });
    })();
    return true;
  }

  if (msg?.type === "AF_CHECK_UPDATE") {
    checkUpdate(!!msg.force).then(sendResponse);
    return true;
  }
  if (msg?.type === "AF_UPDATE_STATE") {
    (async () => {
      const o = await chrome.storage.local.get(UPDATE_KEY);
      sendResponse({
        current: chrome.runtime.getManifest().version,
        update: o[UPDATE_KEY] || null
      });
    })();
    return true;
  }
  if (msg?.type === "AF_SKIP_VERSION") {
    (async () => {
      await chrome.storage.sync.set({ skippedVersion: String(msg.version || "") });
      await chrome.storage.local.remove(UPDATE_KEY);
      sendResponse({ ok: true });
    })();
    return true;
  }
  if (msg?.type === "AF_OPEN_URL") {
    const u = String(msg.url || "");
    // 只允许 https / http，避免 javascript: 之类
    if (/^https?:\/\//i.test(u)) {
      chrome.tabs.create({ url: u }).catch(() => {});
      sendResponse({ ok: true });
    } else {
      sendResponse({ ok: false, reason: "bad-url" });
    }
    return false;
  }

  if (msg?.type === "AF_CACHE_STATS") {
    cacheStats().then(sendResponse);
    return true;
  }
  if (msg?.type === "AF_CACHE_CLEAR") {
    cacheClear().then(sendResponse);
    return true;
  }
  return false;
});

chrome.action.onClicked.addListener(async (tab) => {
  await togglePanel(tab?.id);
});

// 流式对话：port 常连，delta 逐块回推
chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "af-ask") return;
  let aborter = null;

  port.onMessage.addListener(async (msg) => {
    if (msg.type === "ping") return; // 保活心跳：消息本身会重置 SW 空闲计时
    if (msg.type === "abort") {
      aborter?.abort();
      return;
    }
    if (msg.type !== "ask") return;

    const cfg = await getCfg();
    aborter = new AbortController();
    const relay = (msg.relay || cfg.relay).replace(/\/+$/, "");
    const direct = (cfg.mode || "relay") === "direct";
    const base = normalizeBase(cfg.directBase);
    const model = direct ? (cfg.directModel || cfg.model) : cfg.model;
    const endpoint = direct ? `${base}/chat/completions` : `${relay}/v1/chat`;
    const headers = { "Content-Type": "application/json" };
    if (direct) {
      const key = await getDirectKey();
      if (key) headers["Authorization"] = "Bearer " + key;
    }

    // 专家模式：面板可以显式传 expert（避免刚切开关、storage 还没写完的竞态）
    const expert = msg.expert !== undefined ? !!msg.expert : !!cfg.expertMode;
    const sysPrompt = expert
      ? (cfg.expertPrompt || DEFAULTS.expertPrompt)
      : cfg.systemPrompt;
    const maxTokens = expert ? (Number(cfg.expertMaxTokens) || 8192) : 0;

    // ---- 结果缓存：题干+图片指纹命中则直接回放，不发请求 ----
    // 专家模式与普通模式答案不同，必须分开做键
    const ckey = CACHE_PREFIX + hashKey(
      (direct ? "direct:" : "relay:") + model + "|" + (expert ? "E|" : "N|") + msg.prompt +
      (msg.image ? "|" + msg.image.length + msg.image.slice(0, 2048) : "")
    );
    if (cfg.cache && !msg.noCache) {
      const hit = await cacheGet(ckey, cfg.cacheDays || 7);
      if (hit) {
        port.postMessage({ type: "delta", text: hit });
        port.postMessage({ type: "done", cached: true });
        return;
      }
    }

    // 有图 → OpenAI 兼容的多模态 content 数组；无图 → 纯字符串
    const userContent = msg.image
      ? [
          { type: "text", text: msg.prompt },
          { type: "image_url", image_url: { url: msg.image, detail: msg.detail || "high" } }
        ]
      : msg.prompt;

    let acc = "";
    let accR = "";
    try {
      // 上游偶发 200 + 立即 [DONE]（限流/网关抖动）→ 空回答。自动重试一次。
      for (let attempt = 1; attempt <= 2; attempt++) {
        aborter = new AbortController();
        const resp = await fetch(endpoint, {
          method: "POST",
          headers,
          body: JSON.stringify({
            model,
            stream: true,
            ...(maxTokens ? { max_tokens: maxTokens } : {}),
            messages: [
              { role: "system", content: sysPrompt },
              { role: "user", content: userContent }
            ]
          }),
          signal: aborter.signal
        });

        if (!resp.ok || !resp.body) {
          const t = await resp.text().catch(() => "");
          let msg = `${direct ? "直连" : "中继"} ${resp.status} ${t.slice(0, 300)}`;
          if (/网络环境|network environment|IP.*(not allowed|restricted)/i.test(t)) {
            // 校内网关常见：不在允许的网段/VPN 内，跟 Key 无关
            msg += " · 上游网关拒绝了当前网络环境（需校园网或学校 VPN），不是 Key 的问题";
          } else if (resp.status === 401 || resp.status === 403) {
            msg += direct
              ? " · 检查 API Key 是否含多余引号、空格或 Bearer 前缀（重新粘贴一次即可）"
              : " · 检查 relay/config.json 里的 api_key";
          } else if ((resp.status === 400 || resp.status === 500) && /model/i.test(t)) {
            msg += direct
              ? ` · 模型名与网关不匹配（大小写敏感）。当前「${model}」，到设置里点「拉取模型列表」选精确 id`
              : " · 模型名与网关不匹配，改 relay/config.json 里的 model（大小写敏感）";
          }
          port.postMessage({ type: "error", message: msg, kind: "http" });
          return;
        }

        acc = "";
        accR = "";
        const reader = resp.body.getReader();
        const dec = new TextDecoder();
        let buf = "";
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          const lines = buf.split("\n");
          buf = lines.pop() || "";
          for (const line of lines) {
            const s = line.trim();
            if (!s.startsWith("data:")) continue;
            const payload = s.slice(5).trim();
            if (!payload || payload === "[DONE]") continue;
            try {
              const j = JSON.parse(payload);
              const d = j?.choices?.[0]?.delta ?? j?.delta ?? {};
              const c = typeof d === "string" ? d : d.content || "";
              // 推理模型把思考过程放在 reasoning / reasoning_content
              const rz = typeof d === "string" ? "" : d.reasoning || d.reasoning_content || "";
              if (c) {
                acc += c;
                port.postMessage({ type: "delta", text: c });
              }
              if (rz) {
                accR += rz;
                port.postMessage({ type: "reasoning", text: rz });
              }
            } catch {
              /* 忽略半包 */
            }
          }
        }

        if (acc.trim()) break;

        // 有思考、没答案 → token 预算被推理吃光，重试也没用
        if (accR.trim()) {
          port.postMessage({
            type: "error",
            message:
              "模型把全部 token 用在了推理过程（reasoning），没有产出答案。" +
              (expert
                ? `专家模式当前 max_tokens=${maxTokens}，到设置里「专家模式」调大后重试。`
                : "把 relay/config.json 的 max_tokens 调大后重试。")
          });
          return;
        }

        if (attempt === 1) {
          port.postMessage({ type: "delta", text: "\n\n_（上游返回空内容，自动重试一次…）_\n\n" });
        }
      }

      if (cfg.cache && acc.length > 20) {
        cachePut(ckey, acc).catch(() => {});
      }
      port.postMessage({ type: "done" });
    } catch (e) {
      if (e.name === "AbortError") {
        port.postMessage({ type: "done", aborted: true });
      } else {
        const hint = direct
          ? ` · 目标 ${endpoint} · 到设置里点「测试直连」定位问题`
          : ` · 目标 ${endpoint} · 确认中继已启动（python relay/relay.py）`;
        port.postMessage({ type: "error", message: `${e.message || e}${hint}` });
      }
    }
  });

  port.onDisconnect.addListener(() => aborter?.abort());
});
