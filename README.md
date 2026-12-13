# 答题助手 AnswerFloat · v1.3.2

Edge / Chromium (Manifest V3) 扩展。选中或截取网页上的题目，在可拖动悬浮窗里流式生成解答。
文字、图片、公式、化学式、代码高亮、推理模型、专家模式都支持。

**发布版默认走公网直连**：装好 → 填自己的 API Key 即可用，不需要部署任何服务。

![悬浮窗](store/screenshots/panel-light.png)

## 首次配置（约 30 秒）

1. 安装后会自动打开配置页（没打开就点扩展图标 → ⚙）
2. 连接方式保持「**直连 API**」
3. 点一个预设按钮填好地址与模型：

| 预设 | Base URL | 默认模型 |
|---|---|---|
| DeepSeek 官方 | `https://api.deepseek.com/v1` | `deepseek-chat` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` |
| 硅基流动 | `https://api.siliconflow.cn/v1` | `deepseek-ai/DeepSeek-V3` |
| 本地 Ollama | `http://127.0.0.1:11434/v1` | `qwen2.5:7b` |

4. 填 API Key → **保存直连配置** → **测试直连**（正常会返回「OK」和延迟）
5. 想确认可用模型：点 **拉取模型列表**，从下拉里选精确 id

> Key 存在 `chrome.storage.local`，只在本机；不会同步、不会上传。
> 需要「Key 不进浏览器」时，可切到「本地中继」模式并运行 `python relay/relay.py`。

## 🔑 API Key 粘贴格式（最容易踩的坑）

网关对 Key 是**逐字节比对**的，多一个引号就报 `403 API密钥不存在`：

| 粘贴内容 | 结果 |
|---|---|
| `sk-1xxxxxxxxxxxxxxxxxxxxxxxxxxxxx54` | ✅ 200 |
| `"sk-1xxxxxxxxxxxxxxxxxxxxxxxxxxxxx54"` | ❌ 403（引号被当成 Key 的一部分） |
| `'sk-…'` | ❌ 403 |
| `Bearer sk-…` | ❌ 403 |
| `sk-… `（末尾空格） | ✅ 200（服务端会 trim） |

从 **JSON 配置文件里复制**时特别容易把引号带进来。v1.1.2 起，扩展和 relay 都会自动清理：引号（含中文引号）、`Bearer ` 前缀、零宽字符、中间空白，并且会把**已存进浏览器的脏值就地修好**，不需要重新粘贴。

## 🧭 直连排错表（按 HTTP 状态码定位）

| 现象 | 原因 | 处理 |
|---|---|---|
| 401 Authentication Fails ... invalid | 用**校园网关的 Key** 打了**公网** pi.deepseek.com | Base URL 改成 https://agi.tongji.edu.cn/v1 |
| 403 API密钥不存在 | Key 带引号 / Bearer  前缀 / 中间有空格 | 重新粘贴；v1.1.2 起会自动清洗（含已存的历史脏值） |
| 403 API密钥不能为空 | 直连模式下没存 Key（可能填到了中继那张卡片） | 在「直连 API」卡片里填 Key → 保存 |
| 500 {code:500,message:model字段值不正确} | 模型名大小写/拼写不对（网关精确匹配） | 点「拉取模型列表」选精确 id；v1.1.3 起测试时会自动纠正 |
| 405 Not Allowed（nginx HTML） | Base URL 少了 /v1 | v1.1.3 起自动补 /v1 |
| 404 page not found | Base URL 多了一层（/v1/v1）或尾斜杠 | 检查地址，扩展会自动去尾斜杠 |
| Failed to fetch / 超时 | 不在校园网、没连学校 VPN、或系统代理没排除内网段 | 连校园网；ProxyOverride 要含 10.* |
| 400 Invalid model: xxx | 模型名完全不存在（不是大小写问题） | 从模型列表里选 |

> 排查顺序：**先点「拉取模型列表」**。这一步同时验证了 Base URL、Key、模型名三件事——它成功就说明前两项没问题，列表里也能直接选到正确模型 id。

## 🌐 校园网内网地址

如果上游是校内网关（例如 `agi.tongji.edu.cn` → `10.67.0.252`），它**只在校内网络可达**：

- 不在校园网（或没连学校 VPN）时，表现为网络层失败（`Failed to fetch` / 超时），而不是 403
- 判断方法：`nslookup <域名>` 看是否解析到 `10.x` / `172.16-31.x` / `192.168.x`；`Test-NetConnection <域名> -Port 443` 看端口通不通
- 系统代理如果开着且没排除内网段，也会导致失败（`ProxyOverride` 要含 `10.*`）

## 🎨 自定义背景

配置页 →「外观 · 自定义背景」上传一张图，面板会把答案区做成沉浸式：

| 处理 | 做法 |
|---|---|
| 智能裁切 | 缩到 48×48 用亮度梯度（Sobel 近似）算显著区重心，作为 ackground-position 焦点，避免把主体裁掉 |
| 铺满 | ackground-size: cover + 焦点定位，居中并填满答案区（截图以下的部分） |
| 边缘虚化 | 同一张图放大 8%、lur() + 提饱和，铺在面板底层；因 .wrap 有 overflow:hidden，四周自然形成氛围光 |
| 可读性 | 图上盖一层遮罩（默认 0.85，可调 0–1），正文再加轻微 	ext-shadow |
| 体积 | 长边压到 ≤1600px、JPEG 0.82，超过 2.5MB 自动降质量；存 chrome.storage.local，不上传 |

![自定义背景](store/screenshots/panel-bg.png)

可调参数：边缘虚化（0–80px）、氛围强度（0–1）、文字遮罩（0–1）。改完点「保存背景设置」，已打开的面板通过 chrome.storage.onChanged 即时生效。

## 🔄 更新自检

扩展会定期从你指定的地址读取一个 `update.json`，比当前版本新就在面板顶部弹提示条：**「发现新版本 vX.Y.Z（当前 vA.B.C） 升级 / 忽略」**。

![更新提示](store/screenshots/panel-update.png)

### 1. 准备 update.json

放在仓库根目录即可（`update.json` 已附带模板）：

```json
{
  "version": "1.3.2",
  "date": "2026-12-01",
  "notes": "新增更新自检……",
  "url": "https://github.com/Awa-sake/AI-at-webpage-searching/releases/latest"
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `version` | ✅ | `x.y.z`，只比较前三段 |
| `notes` | | 一句话更新说明（≤500 字符） |
| `url` | | 点「升级」时打开的地址 |
| `date` | | 展示用 |

### 2. 填更新源

配置页 →「更新自检」→ 更新源填 `update.json` 的可访问地址，例如：

```
https://cdn.jsdelivr.net/gh/Awa-sake/AI-at-webpage-searching@main/update.json
```

保存后点 **立即检查更新** 验证。

> **国内网络注意**：
aw.githubusercontent.com 与 github.com/.../raw/... 常被墙（实测 15s 超时），
> 用 jsDelivr 镜像最稳：https://cdn.jsdelivr.net/gh/<用户>/<仓库>@main/update.json（实测 ~0.6s）。
> 扩展默认就用这个地址。jsDelivr 对 @main 有缓存（通常数小时），发版后客户端可能延迟看到，属正常。

### 3. 行为与安全边界

| 项 | 说明 |
|---|---|
| 触发时机 | 安装/更新后自动一次；打开面板时检查（默认 6 小时节流）；配置页可手动强制 |
| 协议 | **只接受 https**（本机 `127.0.0.1` 允许 http，方便调试） |
| 超时 | 8 秒；响应体截断 20 KB |
| 读取内容 | 只解析 `version/notes/url/date`，**不执行任何远程代码** |
| 升级方式 | 只弹提示 + 打开下载页；**不会自动安装**（解压加载的扩展也没有自动更新能力） |
| 忽略 | 「忽略」会把该版本写入 `skippedVersion`，同版本不再打扰；配置页可清除 |
| 关闭 | 更新源留空 = 完全关闭 |

> 如果你后续上架商店，把 `updateUrl` 留空即可 —— 商店渠道自带更新机制，两者不要同时提示。

## 🎓 专家模式

面板底部有一个「专家」开关（也可以到配置页设默认开启）。开启后，答案会按固定结构展开：

> **展示方式**：五段不再堆在一页里，而是拆成**标签页**（1.考点定位 / 2.知识点讲解 / 3.详细解答 / 4.易错点与验证 / 5.延伸），点标签切换。
> 流式输出时自动跟随正在写的段落，写完后回到第 1 段；「复制」复制的是**全部五段**，不是当前标签。

| 小节 | 内容 |
|---|---|
| 一、考点定位 | 1-4 个知识点（名称 + 一句话说明），并指出本题考查层次（记忆/理解/应用/分析） |
| 二、知识点讲解 | 每个知识点的定义/公式、成立条件、常见变形或易混点、一个最小例子 |
| 三、详细解答 | 分步骤推导，每步写清「依据」与「中间结果」，最终答案加粗 |
| 四、易错点与验证 | 2-3 个典型错误及错在哪，再用另一种方法或代入检验 |
| 五、延伸 | 一句话点出变式方向 |

实现要点：

- 专家模式用独立的 expertPrompt（可在配置页改），普通模式仍用 systemPrompt；
- 专家模式默认 max_tokens = 16384（网关实测支持到 32768）。推理模型会先花大量 token 思考，8192 容易只出思考不出答案；
- 缓存键里带 E/N 标记，专家与普通答案不会互相串味；
- 面板开关即时生效（请求里直接带 expert 字段，不依赖 storage 写入时序）。

![专家模式](store/screenshots/panel-expert.png)

## ⚠️ 公式显示成 `\(x^2\)` 源码？

**99% 是没重新加载扩展。** manifest 里的 `content_scripts` 只在加载时读一次，文件更新了但没点「重新加载」，页面里跑的仍是旧代码——旧版没有 KaTeX，公式自然原样输出。

现在扩展会自己报告这个问题：

| 位置 | 表现 |
|---|---|
| 面板顶部 | 琥珀色提示条：`渲染组件未加载：公式（KaTeX）…请在 edge://extensions 点一次「重新加载」` |
| 答案末尾 | 红框：`公式没有渲染 · 这个页面上跑的扩展版本（vX.Y.Z）没有公式引擎` |
| 配置页 | 「检测渲染组件」按钮 → 显示 `v1.1.4 · KaTeX ✓ · mhchem ✓ · highlight.js ✓` |

修复动作：`edge://extensions` → 该扩展卡片点「重新加载」→ 刷新网页（`F5`）。

> 为什么不能自动修：content script 的注入清单由浏览器在扩展加载时固化，扩展自己无法替换正在运行的脚本，只能提示用户重载。

## LaTeX / 化学式 / 代码高亮

三个库全部本地打包（MV3 禁止远程代码），不联网、无 CDN：

| 能力 | 库 | 触发方式 |
|---|---|---|
| 数学公式 | KaTeX 0.16.11 | `$x^2$`、`\(...\)`、`$$...$$`、`\[...\]`、`\begin{cases}` 等 |
| 化学式 | KaTeX contrib/mhchem | `$\ce{2H2 + O2 -> 2H2O}$`、`$\ce{SO4^2-}$`（含箭头条件、上下标、电荷） |
| 代码高亮 | highlight.js 11.9.0（common 版，内置 30+ 语言） | ```python / ```js / ```cpp … 代码块 |

实现要点：

- `katex.min.js`、`mhchem.min.js`、`highlight.min.js` 通过 `content_scripts` 加载到隔离世界，全局可用；
- `katex.min.css` 运行时 fetch 后把 `url(fonts/...)` 改写成 `chrome-extension://` 绝对地址再注入 shadow root，20 个 woff2 字体走 `web_accessible_resources`；
- highlight.js 的浅色/深色主题各自包在 `@media (prefers-color-scheme: …)` 里注入，跟随系统切换；
- **代码高亮只在流式结束后跑一次**，避免每个 delta 都重排；
- **highlight.js 打了补丁**：移除它自带的 `DOMContentLoaded → highlightAll`，否则它会顺手把宿主页面自己的代码块也改掉（`tools/patch_vendor.py`，CI 会校验补丁是否还在）；
- 渲染顺序：抠代码块 → 渲染公式（占位符保护）→ 转义 + 轻量 Markdown → 回填 → 代码高亮。

![化学式](store/screenshots/panel-chem.png)
![代码高亮](store/screenshots/panel-code.png)

---

## 目录结构

```
answer-float-ext/
├─ manifest.json              # MV3 声明（v1.1.3）
├─ src/
│  ├─ background.js           # 网络出口：SSE 解析、结果缓存、直连/中继、保活心跳
│  ├─ content.js              # 采集 + Shadow DOM 悬浮窗 + 流式渲染
│  ├─ options.html / .js      # 配置页：连接方式、模型、缓存
├─ icons/                     # 16 / 32 / 48 / 128
├─ src/vendor/katex/          # KaTeX + mhchem + 20 个 woff2 字体（约 580 KB）
├─ src/vendor/hljs/           # highlight.js + 双主题（约 125 KB）
├─ relay/                     # 可选的本地中继（Python 标准库）
│  ├─ relay.py
│  ├─ config.json             # 你的 api_key / upstream（不进浏览器）
│  └─ config.example.json
├─ tools/
│  ├─ build.py                # 打包 → dist/
│  ├─ screenshot.py           # 生成商店截图 1280×800
│  ├─ gen-icons.py            # 生成图标（含 300×300 商店图）
│  ├─ check-installed.py      # 检查是否已装进 Edge 配置
│  └─ *.cmd                   # 打开扩展页 / 检查 / 带扩展启动
├─ store/                     # 发布物料：文案、隐私政策、截图、图标
├─ dist/                      # 打包产物（zip + unpacked）
└─ test/                      # CDP 端到端测试
```

## 1. 安装

1. `edge://extensions` → 打开「开发人员模式」
2. 「加载解压缩的扩展」→ 选 **`dist/unpacked`**（或仓库根目录，两者等价）
3. 任意网页按 `Ctrl+Shift+Y`，或点工具栏图标

## 2. 配置模型（二选一）

打开面板右下 ⚙ 或 `edge://extensions` → 详细信息 → 扩展选项。

### A. 直连 API（发布版默认推荐）

- 连接方式选「直连 API」
- Base URL：`https://api.deepseek.com/v1`（或任意 OpenAI 兼容端点）
- 模型：`DeepSeek-V4.1-Flash` 等
- API Key：存在 `chrome.storage.local`，只在本机

点「测试直连」会发一条 `ping` 请求验证 Key 与网络。

### B. 本地中继（Key 不进浏览器）

```powershell
cd answer-float-ext
python relay/relay.py        # http://127.0.0.1:8787
```

连接方式选「本地中继」，在配置页填上游地址 / 模型 / Key →「保存到中继」→「测试连通」。

中继接口：

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/config` | 读配置，Key 只回显掩码 |
| POST | `/config` | 写白名单字段并热更新 |
| POST | `/config/test` | 16 token 探测上游，返回延迟与回包 |
| GET | `/health` | 存活与 demo 状态 |

## 3. 用法

| 操作 | 说明 |
|---|---|
| **一键解题** | 有选区用选区 → 可视区有大图则框选截屏 → 否则抓正文 |
| 选区 | 只把选中文字发给模型，最准最省 |
| 本页 | 按题号/选项/疑问词打分，从正文里挑出题干段落 |
| 截屏 | 拖框 → 视口截图裁剪 → 缩到 ≤1568px JPEG → 交视觉模型 |
| `Ctrl+V` / 拖入 | 面板内粘贴截图（Win+Shift+S 之后）或拖入图片文件 |
| 右键菜单 | 选中文字「用悬浮窗解答选中内容」；右键图片「解答这张图片」 |
| `Esc` | 关闭面板 |

面板特性：可拖动、可缩放、贴边吸附、位置与尺寸记忆、深浅色自适应、`—` 收起、思考过程可折叠、缓存命中可「重新生成」、`Ctrl+C` 前可点复制按钮只复制答案正文。

## 4. 打包发布

```powershell
python tools/build.py            # → dist/answerfloat-<version>.zip + dist/unpacked/
python tools/bump_version.py     # 版本递增：patch（默认）/ minor / major / --set 1.2.3
```

产出：

- `dist/answerfloat-<version>.zip` —— 商店上传包（manifest + src + icons + vendor，约 413 KB）
- `dist/unpacked/` —— 同内容目录，用于本地加载验收

打包前会校验：manifest 必填字段、`description ≤ 132`、`name ≤ 45`、所有被引用的图标/脚本是否存在。

## 4.1 GitHub Actions

| 工作流 | 触发 | 做什么 |
|---|---|---|
| `.github/workflows/ci.yml` | push 到 main / PR / 手动 | manifest 校验 → JS `node --check` → **确认 hljs 补丁还在** → Python 编译 → 打包 → 校验 zip 里有 manifest/JS/字体 → 上传 artifact |
| `.github/workflows/release.yml` | 手动（选 patch/minor/major）或推 `v*` tag | 递增版本并提交（`[skip ci]`）→ **同步 update.json 版本** → 打包 → 建 GitHub Release 附 zip |

手动发布流程：

```
Actions → Release → Run workflow → bump 选 patch/minor/major → 运行
```

它会自动：改 `manifest.json` 版本 → 同步 `update.json` → `chore(release): v1.3.3 [skip ci]` 提交 → 打 `v1.3.3` tag → 发 Release（带安装说明和 zip）。
推 tag 触发时会校验 tag 与 manifest 版本是否一致，不一致直接失败。

### 版本与 tag 约定

| 类型 | 格式 | 来源 |
|---|---|---|
| 自动发布 | `vX.Y.Z`（小写） | `release.yml` 生成，如 `v1.3.3` |
| 历史发布 | `V1.0.0` / `V1.1.0` / `V1.3.0`（大写） | 早期手工上传，保留不动 |

Git tag 大小写敏感，两套可共存；`/releases/latest` 始终指向最新一次发布，所以 `update.json` 里的下载地址不用随版本改。

> 注意：`relay/config.json`（含真实 API Key）已在 `.gitignore` 里，不会进仓库；提交前请确认 `git status` 里没有它。

商店物料在 `store/`：`listing-zh.md`、`listing-en.md`、`privacy.md`、`icon300.png`、`screenshots/*.png`（1280×800）。
提交步骤见 `store/README.md`。

重新生成截图：

```powershell
python tools/screenshot.py <扩展ID>
```

## 5. 测试

```powershell
# 终端 A：静态站点
cd test; python -m http.server 8899 --bind 127.0.0.1
# 终端 B：带扩展的 headless Edge
msedge --headless=new --remote-debugging-port=9333 `
       --user-data-dir="$env:TEMP\af_prof" `
       --load-extension="<绝对路径>\dist\unpacked" `
       --disable-extensions-except="<绝对路径>\dist\unpacked" about:blank
# 终端 C
python test/e2e_check.py <扩展ID>     # 注入 → 悬浮窗 → 流式
python test/shot_e2e.py <扩展ID>      # 框选截图 → 裁剪 → 多模态
python test/math_e2e.py <扩展ID>      # LaTeX / 化学式 / 代码高亮（12 组单测 + 真机冒烟）
python test/stale_check.py            # 组件缺失自检（需 9333 正常版 + 9334 旧版两个实例）
python test/config_e2e.py <扩展ID>    # 配置页 → 写配置 → 测连通 → 缓存命中
python test/bug_close.py <扩展ID>     # 关闭按钮 / 宿主自愈 / 兜底注入
python test/final_check.py <扩展ID>   # 真实答案 + 未配置引导
```

`config_e2e.py` 支持 `AF_RELAY_LOG` 传入中继 stderr 路径，用来断言「缓存命中时不重复请求」。

## 6. 已知边界

- `file://` 需在扩展详情页勾选「允许访问文件 URL」。
- `edge://`、扩展商店、PDF 内置阅读器：无法注入，图标会闪红叉 ×。
- 装扩展之前就开着的标签页没有内容脚本：刷新一次，或直接点图标（后台用 `chrome.scripting` 兜底注入）。
- MV3 service worker 空闲约 30s 回收：流式期间每 15s 发心跳保活；超长思考仍可能断，UI 会提示。
- **推理模型**（如 DeepSeek-V4.1-Flash）把思考放在 `delta.reasoning`，会先吃掉大量 token。中继默认 `max_tokens: 8192`，思考过程实时显示并可折叠；只有思考没有答案时会明确提示调大预算。
- 远端 CDN 脚本被 MV3 CSP 禁止：KaTeX、tesseract.js 等需本地打包（当前未内置）。
- 图片题需要视觉模型；纯文本模型只会让图片路径 400。
- 缓存键含连接方式 + 模型名，换模型不命中旧缓存；`cacheDays: 0` 等于关闭。
