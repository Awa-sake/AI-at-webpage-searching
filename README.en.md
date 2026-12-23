# AnswerFloat

A Chromium/Edge extension (Manifest V3) that answers questions found on web pages, streaming the
solution into a floating panel. It handles **math, chemistry, code, image-based questions,
expert-level explanations, and custom backgrounds**.

The published build talks directly to a public OpenAI-compatible endpoint — install it, paste your
own API key, done. No server to deploy.

![Panel](store/screenshots/panel-light.png)

**v1.7.0** · 5 permissions (`storage` `contextMenus` `activeTab` `scripting` `unlimitedStorage`) · ~435 KB

[简体中文](README.md) | English

---

## Features

| Capability | Notes |
|---|---|
| Four ways to capture | selection / whole page / drag-to-capture / paste image |
| Multimodal | the cropped screenshot goes straight to a vision model — image questions, canvas, PDF, formula-heavy layouts |
| Math typesetting | KaTeX bundled locally; `$x^2$`, `\[...\]`, matrices, cases all render |
| Chemistry | mhchem — `\ce{2H2 + O2 -> 2H2O}` becomes a proper equation |
| Code highlighting | highlight.js (30+ languages), light/dark follows the system |
| Expert mode | 考点解析 → 知识点呈现 → 详细解答 → 易错点与验证 → 延伸, shown as **five switchable tabs** |
| Custom background | static image, animated GIF/WebP/APNG, or muted looping video; auto focal-crop fills the answer area and the same media is blurred around the edges |
| Result cache | repeat questions return instantly, with a "regenerate" button |
| Update check | compares versions against a mirror, offers "upgrade / ignore" — never auto-installs |

---

## Install

1. Download `answerfloat-x.y.z.zip` from [Releases](https://github.com/Awa-sake/AI-at-webpage-searching/releases/latest) and unzip
   (or use `dist/unpacked/` in this repo — same content)
2. Open `edge://extensions`, enable **Developer mode**
3. **Load unpacked** → pick the folder that contains `manifest.json`
4. On any page press `Ctrl+Shift+Y`, or click the toolbar icon

> **After updating the code or the extension, click "Reload" once.** `content_scripts` is read only
> when the extension loads; without a reload the page keeps running the old script — the classic
> symptom is formulas showing up as raw `\(x^2\)` (the panel shows a warning bar for this).

---

## Configuration

Click ⚙ in the panel. The default mode is **Direct API**; three steps:

### 1. Pick a provider (one click fills URL + model)

| Preset | Base URL | Model |
|---|---|---|
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |
| Qwen (DashScope) | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` |
| SiliconFlow | `https://api.siliconflow.cn/v1` | `deepseek-ai/DeepSeek-V3` |
| Local Ollama | `http://127.0.0.1:11434/v1` | `qwen2.5:7b` |

Any OpenAI-compatible endpoint works.

### 2. Paste your API key

Paste `sk-...` as-is. Gateways compare byte for byte:

| Pasted value | Result |
|---|---|
| `sk-1xxx…54` | ✅ 200 |
| `"sk-1xxx…54"` | ❌ 403 (quotes become part of the key) |
| `'sk-1xxx…54'` | ❌ 403 |
| `Bearer sk-1xxx…54` | ❌ 403 |

Copying from a JSON config is the usual culprit. Since v1.1.2 both the extension and the relay
**sanitize** the key (quotes / `Bearer ` prefix / zero-width chars / whitespace) and repair values
already stored in the browser.

### 3. Verify

- **Test connection** — sends a `ping`, reports latency and reply
- **Fetch model list** — reads `/models`, pick the exact id (model names are case-sensitive; one
  wrong letter yields HTTP 500)

> "Fetch model list" is a three-in-one check: if it lists models, the base URL, the key and the model
> name are all correct.

### Optional: local relay

Keep the key out of the browser (shared machines, single egress point):

```powershell
cd answer-float-ext
python relay/relay.py          # http://127.0.0.1:8787
```

Switch "Connection" to **Local relay** and fill the upstream + key in the relay card.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | liveness + demo mode |
| GET | `/config` | read config (key masked) |
| POST | `/config` | write whitelisted fields, hot-reload |
| POST | `/config/test` | probe upstream, return latency + reply |
| GET | `/v1/models` | passthrough model list |
| POST | `/v1/chat` | streaming SSE relay (keeps `reasoning`) |

---

## Usage

| Action | What it does |
|---|---|
| **One-click** | selection → capture if a large image is visible → otherwise page text |
| Selection | sends only the highlighted text: most accurate, cheapest |
| Page | scores paragraphs by question markers and picks the question block |
| Capture | drag a box → viewport screenshot cropped → ≤1568px JPEG → vision model |
| `Ctrl+V` / drop | paste a screenshot (after Win+Shift+S) or drop an image file |
| Context menu | "answer selection" / "answer this image" |
| **Expert** | footer toggle for the five-section deep dive (state is remembered) |
| `Esc` | close the panel |

The panel is draggable, resizable, snaps to edges, remembers position/size, follows the system theme,
collapses with `—`.

---

## Rendering

All three libraries are bundled locally (MV3 forbids remote code):

| Capability | Library | Trigger |
|---|---|---|
| Math | KaTeX 0.16.11 | `$x^2$`, `\(...\)`, `$$...$$`, `\[...\]`, `\begin{cases}` |
| Chemistry | KaTeX contrib/mhchem | `$\ce{2H2 + O2 -> 2H2O}$` |
| Code | highlight.js 11.9.0 | ` ```python ` / ` ```js ` … |

Implementation notes:

- math is rendered **before** HTML escaping (placeholder-protected), then light Markdown, then restored;
- inline `$...$` uses an **exclusion** rule: CJK or full-width punctuation, spaces next to the
  delimiters, or no math characters at all → not a formula, so "costs $5" stays text;
- code highlighting runs once when streaming ends; highlight.js is patched to drop its automatic
  `highlightAll` so it never touches the host page;
- reasoning models: the thinking process streams above the answer, collapsible, with a live counter.

![Math](store/screenshots/panel-math.png)
![Chemistry](store/screenshots/panel-chem.png)

---

## Expert mode

The answer always has **five top-level tabs**; extra sub-headings never become tabs:

| Tab | Content | Sub-menu |
|---|---|---|
| 1. 考点解析 (exam points) | 1–4 points + the cognitive level | — |
| 2. 知识点呈现 (knowledge) | definition/formula, conditions, variants, example | arrow opens the knowledge-point list |
| 3. 详细解答 (solution) | step-by-step, each step states the basis and the result | arrow opens sub-questions A/B/C/D |
| 4. 易错点与验证 (pitfalls) | typical mistakes + an independent verification | — |
| 5. 延伸 (extension) | one or two sentences on variations | — |

- the arrow on **知识点呈现 / 详细解答** opens a dropdown listing the knowledge points / sub-questions; pick one to view it
- the tab bar scrolls horizontally and has a **draggable slider**; the active tab scrolls into view automatically
- during streaming it follows the section being written, then returns to tab 1
- the copy button copies **all five sections**, including every knowledge point and sub-question
- the prompt is editable; default max_tokens = 16384

![Expert mode · knowledge dropdown](store/screenshots/panel-expert.png)
![Expert mode · sub-questions dropdown](store/screenshots/panel-expert-solution.png)

## Custom background

Settings → **Appearance · Custom background** accepts an image, an animated image, or a video:

| Media | Handling |
|---|---|
| Static image (JPG/PNG/…) | long side ≤1600px, JPEG 0.82, auto-degrades above 2.5 MB |
| Animated image (GIF / WebP / APNG) | **stored as-is** (no re-encode, animation preserved), played by CSS `background-image` |
| Video (MP4 / WebM, Chromium-supported codecs) | **stored as-is**; two `<video>` elements (sharp layer + blurred ambient layer), `autoplay` + `loop` + `muted` + `playsinline`, no controls, **forced mute (muted + volume=0), never any sound** |

Other processing:

| Step | Implementation |
|---|---|
| Smart crop | first frame / image downscaled to 48×48, luminance-gradient centroid used as the focal point; `cover` fills the area |
| Edge blur | same media scaled 8% + `blur()` + saturation boost behind the panel; `overflow:hidden` produces the ambient glow |
| Readability | scrim over the media (default 0.85, adjustable) plus a subtle `text-shadow` |
| Storage | local `chrome.storage.local` only; animated ≤12 MB, video ≤15 MB, static ≤25 MB; `unlimitedStorage` permission added for this |

Adjustable: blur (0–80px), ambient strength (0–1), scrim (0–1). Changes apply live to open panels; disabling or removing pauses and releases the videos.

![Custom background](store/screenshots/panel-bg.png)

---

## Update check

The extension periodically reads an `update.json`; a higher version shows a banner:

![Update banner](store/screenshots/panel-update.png)

### Format

```json
{
  "version": "1.5.0",
  "date": "2026-12-13",
  "notes": "one-line summary",
  "url": "https://github.com/<you>/<repo>/releases/latest"
}
```

### Schedule

| Trigger | Notes |
|---|---|
| install / update | one check |
| panel open | one check, 6-hour throttle by default (1–168 adjustable) |
| "Check now" | bypasses the throttle |
| empty URL | disabled entirely |

### Primary and fallback

Primary: `https://awa-sake.github.io/AI-at-webpage-searching/update.json`
Fallback: `https://cdn.jsdelivr.net/gh/Awa-sake/AI-at-webpage-searching@main/update.json`

> **China networking**: `raw.githubusercontent.com` and `github.com/.../raw/...` time out (15s in our
> tests). jsDelivr caches `@main` for hours, so GitHub Pages is primary (~1 min propagation) and
> jsDelivr is only the fallback.

### Safety

| Item | Behaviour |
|---|---|
| Protocol | https only (`127.0.0.1` allows http for local testing) |
| Timeout / size | 8s timeout, 20 KB body cap |
| Parsed fields | `version/notes/url/date` only — **no remote code is executed** |
| Upgrade | opens the download page; **never installs automatically** |

---

## Architecture

```
answer-float-ext/
├─ manifest.json              # MV3 (v1.5.0)
├─ src/
│  ├─ background.js           # the only network egress: SSE parsing, direct/relay, cache, updates, keep-alive
│  ├─ content.js              # capture + Shadow DOM panel + rendering (math/chem/code/tabs/background)
│  ├─ options.html / .js      # settings: connection, model, expert, appearance, updates, cache
│  └─ vendor/                 # KaTeX + mhchem + highlight.js (27 files / 703 KB)
├─ icons/                     # 16 / 32 / 48 / 128
├─ relay/relay.py             # optional local relay (stdlib + requests)
├─ tools/                     # build, version, audit, screenshots, mock upstream
├─ test/                      # CDP end-to-end tests
├─ store/                     # listing copy, privacy policy, screenshots, 300×300 icon
└─ dist/                      # build output (zip + unpacked)
```

Data flow:

```
selection / page text / screenshot → content.js (score + truncate) → Port message → background.js fetch
→ relay or direct upstream → SSE lines → parse delta/reasoning → Port → incremental render
```

---

## Development

```powershell
python tools/build.py            # → dist/answerfloat-<version>.zip + dist/unpacked/
python tools/bump_version.py     # patch (default) / minor / major / --set 1.2.3
python tools/release-audit.py    # pre-release audit: manifest/permissions/secrets/artifacts/docs/screenshots/CI
python tools/screenshot.py <EXT_ID>            # regenerate store screenshots (--options-only for settings)
python tools/shot-expert.py <EXT_ID>           # expert-mode screenshot
python tools/shot-bg.py <EXT_ID>               # custom-background screenshot
python tools/shot-update.py <EXT_ID>           # update-banner screenshot
python tools/mock-openai.py                    # local fake upstream (run the whole chain without a key)
```

`build.py` validates manifest fields, `description ≤ 132`, `name ≤ 45`, and that every referenced
icon/script exists.

### Tests

All tests drive headless Edge over CDP and run against the **packaged build**. Prerequisites:
`http.server 8899` serving `test/`, and headless Edge with `--remote-debugging-port=9333`.

| Script | Coverage |
|---|---|
| `e2e_check.py` | injection → panel mount → streaming |
| `public_e2e.py` | published direct path (mock upstream, no real key) + first-run guidance |
| `shot_e2e.py` | drag-capture → crop → multimodal |
| `math_e2e.py` | LaTeX / chemistry / code highlighting (12 unit cases + live) |
| `dollar_check.py` | `$...$` boundary cases (currency not rendered) |
| `tabs_e2e.py` | expert tabs (5 tabs / switching / full-copy) |
| `bg_e2e.py` | custom background (upload → crop → render → disable → remove) |
| `update_e2e.py` | update check (newer / same / ignore / non-https) |
| `key_sanitize.py` | key sanitizing (quotes / Bearer / spaces) |
| `model_fix.py` | base-URL normalization + model-name correction + 500 hint |
| `config_e2e.py` / `bug_close.py` / `final_check.py` / `expert_e2e.py` | settings page, close & fallback injection, pre-release check, expert request body |

---

## GitHub Actions

| Workflow | Trigger | What it does |
|---|---|---|
| `ci.yml` | push to main / PR / manual | manifest check → `node --check` all JS → verify vendor patch → compile Python → build → validate zip → upload artifact |
| `release.yml` | manual (patch/minor/major) or `v*` tag | bump version (manual only) → sync `update.json` → build → tag → create Release with the zip |

**Two ways to release**

```powershell
# A. push a tag (you control the number — recommended)
git tag v1.5.0 && git push origin v1.5.0

# B. UI: Actions → Release → Run workflow → patch
```

Tag-triggered runs verify that the tag matches `manifest.json`, and fail otherwise.

### Version / tag convention

| Type | Format | Source |
|---|---|---|
| Automated releases | `vX.Y.Z` (lowercase) | created by `release.yml` |
| Legacy releases | `V1.0.0` / `V1.1.0` / `V1.3.0` (uppercase) | early manual uploads, left as-is |

`/releases/latest` always points at the newest release, so the download URL in `update.json` never
needs to change.

---

## Troubleshooting

### Direct-mode status codes

| Symptom | Cause | Fix |
|---|---|---|
| `401 Authentication Fails` | a campus-gateway key sent to public `api.deepseek.com` | use the matching base URL |
| `403 API密钥不存在` | key carries quotes / `Bearer ` / spaces | paste again (sanitized automatically) |
| `403 API密钥不能为空` | no key stored in direct mode | fill it in the "Direct API" card |
| `403 当前网络环境不支持` | gateway restricts the network | use the campus network / VPN |
| `500 model字段值不正确` | model name case/spelling | use "Fetch model list" |
| `405 Not Allowed` (nginx) | base URL missing `/v1` | added automatically |
| `404 page not found` | base URL has an extra path segment | check the URL |
| `Failed to fetch` | unreachable (offline / proxy / network restriction) | follow the panel's "cannot reach target" hint |

### Others

| Symptom | Cause | Fix |
|---|---|---|
| Formulas show as `\(x^2\)` | content script is stale | click "Reload" in `edge://extensions`, refresh the page |
| Yellow banner at the top | rendering libraries not loaded | same as above; "Detect render components" in settings confirms it |
| Shortcut does nothing on a page | tab was open before install | refresh the page, or click the icon (background injects as fallback) |
| Update check returns `http-404` | Pages not built yet / wrong URL | retry after a minute |
| Relay mode `Failed to fetch` | `relay.py` not running | `python relay/relay.py` |

---

## Known limits

- `file://` pages require "Allow access to file URLs" in the extension details
- `edge://`, the extension store and the built-in PDF viewer cannot be injected (the icon flashes a red ×)
- MV3 service workers are recycled after ~30s idle; a 15s heartbeat keeps streams alive, very long
  reasoning may still drop
- reasoning models put output in `delta.reasoning` and burn tokens before answering; expert mode
  defaults to 16384
- remote CDN scripts are blocked by MV3 CSP — every third-party library must be bundled
- image questions need a vision model; text-only models just fail the image path with 400

---

## Privacy

- **No data collection**: no backend, no analytics, no accounts
- page text and screenshots go only to the API endpoint **you** configure
- the key lives in `chrome.storage.local` (direct) or `relay/config.json` (relay) — never uploaded
- background images stay on this machine

Full policy: [`store/privacy.md`](store/privacy.md).

## License

Third-party: KaTeX (MIT), mhchem (same KaTeX distribution), highlight.js (BSD-3-Clause).
See [`src/vendor/README.md`](src/vendor/README.md).
