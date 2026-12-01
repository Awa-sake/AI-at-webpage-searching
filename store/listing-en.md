# AnswerFloat — Store Listing (English)

## Basics

| Field | Value |
|---|---|
| Name | 答题助手 AnswerFloat |
| Short name | AnswerFloat |
| Version | 1.0.0 |
| Category | Productivity / Education |

## Short description (≤132 chars)

> Select or capture a question on any page and get a streaming answer in a floating panel. Text, images, formulas.

## Detailed description

**Stuck on a question in a web page? Just select it.**

AnswerFloat opens a draggable, resizable panel on the right side of the page and sends your question — as text or as an image — to an LLM, streaming the answer back as it is written.

### Four ways to ask

- **Selection** — highlight the question, click "选区". Only that snippet is sent: most accurate, cheapest.
- **Capture** — click "截屏" and drag a box. The cropped region is sent as an image, so image-based questions, canvas-rendered quizzes, PDF viewers and formula layouts all work.
- **Whole page** — click "本页" to auto-extract question blocks from the page body.
- **Paste** — `Win+Shift+S`, then `Ctrl+V` inside the panel.

### What it feels like

- One button decides the strategy: selection → image → page body.
- Streaming output. Reasoning models show their thinking above the answer, collapsible, with a live character counter — no blank wait.
- **Math typesetting: KaTeX is bundled locally (no network). `$x^2$`, `\(...\)`, `$$...$$`, `\[...\]`, `\begin{cases}` and friends render as real symbols — integrals, fractions, matrices, limits.**
- **Chemistry: mhchem is bundled, so `\ce{2H2 + O2 -> 2H2O}` and `\ce{SO4^2-}` render as proper equations with arrow conditions, sub/superscripts, charges and precipitate marks.**
- **Code highlighting: highlight.js (30+ languages) with light/dark themes that follow the system setting.**
- Result cache: asking the same question again is instant, marked "cache hit", with a "regenerate" button.
- Dark mode follows the system theme.
- The panel remembers its position and size.

### Models

Any OpenAI-compatible endpoint works:

- **Direct mode** — set base URL, model and API key; the extension calls your provider directly (DeepSeek, Qwen, Kimi, local Ollama / vLLM…).
- **Relay mode** — send requests to a local `relay.py` so the key never enters the browser. Handy on shared machines.

Image questions require a vision-capable model. Text-only models will only fail the image path.

### Privacy

- No telemetry, no analytics, no accounts.
- Page text and screenshots are sent only to the API endpoint you configure.
- API keys stay in local browser storage (direct mode) or in `relay/config.json` (relay mode).

### Note

A general reading aid for understanding questions on web pages. Follow the rules of the sites you use.

## Permission justification

| Permission | Why |
|---|---|
| `storage` | Settings, panel geometry, answer cache |
| `contextMenus` | Right-click "answer selection / this image" |
| `activeTab` | Inject the panel into the current tab on user action |
| `scripting` | Re-inject the content script into tabs opened before install |
| `host_permissions <all_urls>` | Show the panel on any page, read the current page text, crop a user-selected region via `captureVisibleTab`, and reach the user-supplied API endpoint in direct mode |
| `host_permissions 127.0.0.1:8787` | Optional local relay |
