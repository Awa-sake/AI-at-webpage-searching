# 答题助手 AnswerFloat

Edge / Chromium 扩展（Manifest V3）。在网页上选中或框选一道题，面板里流式生成解答：
**公式、化学式、代码、图片题、专家级精讲、自定义背景** 都支持。

发布版走公网直连——装好填自己的 API Key 就能用，不需要部署任何服务。

![悬浮窗](store/screenshots/panel-light.png)

**当前版本 v1.7.0** · [English](README.en.md) · 权限 5 项（`storage` `contextMenus` `activeTab` `scripting` `unlimitedStorage`）· 包体约 435 KB

---

## 功能一览

| 能力 | 说明 |
|---|---|
| 四种取题 | 选区 / 整页 / 框选截屏 / 粘贴图片 |
| 多模态 | 截图直接交给视觉模型，图片题、Canvas、PDF、公式混排都能答 |
| 公式排版 | KaTeX 本地内置，`$x^2$`、`\[...\]`、矩阵、分段函数都渲染成真符号 |
| 化学式 | mhchem，`\ce{2H2 + O2 -> 2H2O}` 渲染成标准方程式 |
| 代码高亮 | highlight.js（30+ 语言），深浅主题跟随系统 |
| 专家模式 | 考点解析 → 知识点呈现 → 详细解答 → 易错点与验证 → 延伸，**五个分区标签切换** |
| 自定义背景 | 支持静态图、GIF/WebP/APNG 动图与静音循环视频；自动找焦点裁切铺满答案区，四周同素材虚化做氛围光 |
| 结果缓存 | 同题命中缓存秒回，带「重新生成」 |
| 更新自检 | 从镜像源比对版本，面板提示「升级 / 忽略」，只提示不自动安装 |

---

## 安装

1. 从 [Releases](https://github.com/Awa-sake/AI-at-webpage-searching/releases/latest) 下载 `answerfloat-x.y.z.zip` 并解压
   （或直接用仓库里的 `dist/unpacked/`，两者内容一致）
2. `edge://extensions` → 打开右上角「开发人员模式」
3. 「加载解压缩的扩展」→ 选**解压出来的那一层**（里面有 `manifest.json`）
4. 打开任意网页，`Ctrl+Shift+Y` 或点工具栏图标

> **改了代码或升级后必须点一次「重新加载」**。`content_scripts` 只在扩展加载时读取，
> 不重载的话页面里跑的仍是旧脚本——最典型的表现就是公式显示成 `\(x^2\)` 源码（面板会给出提示条）。

---

## 配置

点面板右下 ⚙ 打开配置页。默认已是「直连 API」，只需三步：

### 1. 选服务商（点一下自动填地址与模型）

| 预设 | Base URL | 模型 |
|---|---|---|
| DeepSeek 官方 | `https://api.deepseek.com/v1` | `deepseek-chat` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` |
| 硅基流动 | `https://api.siliconflow.cn/v1` | `deepseek-ai/DeepSeek-V3` |
| 本地 Ollama | `http://127.0.0.1:11434/v1` | `qwen2.5:7b` |

任何 OpenAI 兼容端点都能接。

### 2. 填 API Key

**直接粘贴 `sk-...` 即可**。网关是逐字节比对，多一个字符就报错：

| 粘贴内容 | 结果 |
|---|---|
| `sk-1xxx…54` | ✅ 200 |
| `"sk-1xxx…54"` | ❌ 403（引号被当成 Key 的一部分） |
| `'sk-1xxx…54'` | ❌ 403 |
| `Bearer sk-1xxx…54` | ❌ 403 |

从 JSON 配置里复制最容易把引号带进来。v1.1.2 起扩展与中继都会**自动清洗**（引号 / `Bearer ` 前缀 / 零宽字符 / 空白），并且会把已存的脏值就地修好。

### 3. 验证

- **测试直连**：发一条 `ping`，返回延迟与回包
- **拉取模型列表**：读网关 `/models`，从下拉选精确 id（模型名大小写敏感，错一个字母会 500）

> 点「拉取模型列表」是**一键三验**：能列出模型，就说明 Base URL、Key、模型名都对。

### 可选：本地中继模式

想把 Key 留在浏览器之外（多人共用电脑、统一出口）：

```powershell
cd answer-float-ext
python relay/relay.py          # http://127.0.0.1:8787
```

配置页把「连接方式」切成「本地中继」，在中继卡片里填上游与 Key →「保存到中继」。

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/health` | 存活与 demo 状态 |
| GET | `/config` | 读配置（Key 只回显掩码） |
| POST | `/config` | 写白名单字段并热更新 |
| POST | `/config/test` | 探测上游，返回延迟与回包 |
| GET | `/v1/models` | 透传上游模型列表 |
| POST | `/v1/chat` | SSE 流式转发（含 `reasoning` 字段） |

---

## 用法

| 操作 | 说明 |
|---|---|
| **一键解题** | 有选区用选区 → 可视区有大图则框选截屏 → 否则抓正文 |
| 选区 | 只把选中文字发给模型，最准最省 token |
| 本页 | 按题号/选项/疑问词打分，从正文里挑出题干段落 |
| 截屏 | 拖框 → 视口截图裁剪 → 缩到 ≤1568px JPEG → 交视觉模型 |
| `Ctrl+V` / 拖入 | 面板内粘贴截图（Win+Shift+S 之后）或拖入图片文件 |
| 右键菜单 | 选中文字「用悬浮窗解答选中内容」；右键图片「解答这张图片」 |
| **专家** | 底部开关，切换五段式精讲（状态会记住） |
| `Esc` | 关闭面板 |

面板支持拖动、缩放、贴边吸附、位置尺寸记忆、深浅色自适应、`—` 收起。

---

## 渲染与展示

三个库全部本地打包（MV3 禁止远程代码），不联网、无 CDN：

| 能力 | 库 | 触发 |
|---|---|---|
| 数学公式 | KaTeX 0.16.11 | `$x^2$`、`\(...\)`、`$$...$$`、`\[...\]`、`\begin{cases}` |
| 化学式 | KaTeX contrib/mhchem | `$\ce{2H2 + O2 -> 2H2O}$` |
| 代码高亮 | highlight.js 11.9.0 | ` ```python ` / ` ```js ` … |

几个实现细节：

- 公式在**转义之前**处理（占位符保护），再走轻量 Markdown，最后回填；
- 行内 `$...$` 用**排除法**判定：含中文/全角标点、两端带空格、无公式字符 → 不当公式，所以「这本书 $5 元」不会被误渲染；
- 代码高亮只在流式结束后跑一次；highlight.js 打了补丁去掉自动 `highlightAll`，避免污染宿主页面；
- 推理模型的**思考过程**实时显示在答案上方，可折叠，带字数。

![数学题](store/screenshots/panel-math.png)
![化学式](store/screenshots/panel-chem.png)

---

## 专家模式

开启后答案按固定五段输出，**顶层永远只有这五个标签**（模型多写的小标题不会变成新标签）：

| 标签 | 内容 | 二级菜单 |
|---|---|---|
| 1. 考点解析 | 1-4 个考点（名称 + 一句话说明），并点明考查层次 | — |
| 2. 知识点呈现 | 每个知识点的定义/公式、成立条件、易混点、最小例子 | 有多个知识点时出现小箭头，展开后逐个点看 |
| 3. 详细解答 | 分步推导，每步写「依据」与「中间结果」 | 多小问时出现小箭头，展开 A/B/C/D 逐个点看 |
| 4. 易错点与验证 | 2-3 个典型错误 + 另一种方法或代入检验 | — |
| 5. 延伸 | 一句话点出变式方向 | — |

交互细节：

- **知识点呈现 / 详细解答** 的标签右侧带小箭头，点开弹出该项的列表（知识点 / 小问 A、B、C、D），点进去只看这一项
- 标签条可横向滚动，底部带**可拖动滑块**；活动标签会自动滚入视野
- 流式时自动跟随正在写的段，写完后回到第 1 段；手动点过标签后不再自动跳
- 复制按钮复制**全部五段**（包含所有知识点与小问），不是当前标签
- 提示词可在配置页整段替换；默认 max_tokens = 16384（推理模型要留够思考预算）

![专家模式 · 知识点下拉](store/screenshots/panel-expert.png)
![专家模式 · 小问下拉](store/screenshots/panel-expert-solution.png)

## 自定义背景

配置页 →「外观 · 自定义背景」可上传**图片、动图或视频**：

| 素材 | 处理方式 |
|---|---|
| 静态图（JPG/PNG/…） | 长边压到 ≤1600px、JPEG 0.82；超 2.5 MB 自动降质量 |
| 动图（GIF / WebP / APNG） | **原样保存**（不转码，保留动画），CSS `background-image` 自动循环播放 |
| 视频（MP4 / WebM，Chromium 支持的编码） | **原样保存**；面板用两个 `<video>`（清晰层 + 虚化氛围层）播放，`autoplay` + `loop` + `muted` + `playsinline`，无控件、**强制静音（muted + volume=0），不会出声** |

其他处理：

| 项 | 做法 |
|---|---|
| 智能裁切 | 静态图 / 动图 / 视频首帧缩到 48×48，用亮度梯度算显著区重心作为焦点；`cover` 铺满 |
| 边缘虚化 | 同素材放大 8% + `blur()` + 提饱和铺底，`.wrap` 的 `overflow:hidden` 形成氛围光 |
| 可读性 | 素材上盖遮罩（默认 0.85，可调）+ 正文轻微 `text-shadow` |
| 存储 | 只存本机 `chrome.storage.local`；动图 ≤12 MB、视频 ≤15 MB、静态图 ≤25 MB；为此申请了 `unlimitedStorage` |

可调：边缘虚化（0–80px）、氛围强度（0–1）、文字遮罩（0–1）。保存后已打开的面板即时生效；停用或移除时视频会暂停并释放。

![自定义背景](store/screenshots/panel-bg.png)

---

## 更新自检

扩展定期读取一个 `update.json`，发现更高版本就在面板顶部提示：

![更新提示](store/screenshots/panel-update.png)

### update.json 格式

```json
{
  "version": "1.5.0",
  "date": "2026-12-13",
  "notes": "一句话更新说明",
  "url": "https://github.com/<你>/<仓库>/releases/latest"
}
```

### 触发与节流

| 时机 | 说明 |
|---|---|
| 安装/更新后 | 自动检查一次 |
| 打开面板 | 检查一次，默认 6 小时节流（可调 1–168） |
| 配置页「立即检查更新」 | 强制绕过节流 |
| 更新源留空 | 完全关闭 |

### 主源与兜底

默认主源 `https://awa-sake.github.io/AI-at-webpage-searching/update.json`，兜底 `https://cdn.jsdelivr.net/gh/Awa-sake/AI-at-webpage-searching@main/update.json`。

> **国内网络注意**：`raw.githubusercontent.com` 与 `github.com/.../raw/...` 实测 15 秒超时，不可用。
> jsDelivr 的 `@main` 有小时级缓存（发版后可能延迟），所以主源用 GitHub Pages（约 1 分钟生效），jsDelivr 只作兜底。

### 安全边界

| 项 | 做法 |
|---|---|
| 协议 | 只接受 https（本机 `127.0.0.1` 允许 http，便于调试） |
| 超时/体积 | 8 秒超时，响应体截断 20 KB |
| 读取内容 | 只解析 `version/notes/url/date`，**不执行任何远程代码** |
| 升级动作 | 只弹提示 + 打开下载页，**不自动安装** |

---

## 架构

```
answer-float-ext/
├─ manifest.json              # MV3 声明（v1.5.0）
├─ src/
│  ├─ background.js           # 唯一网络出口：SSE 解析、直连/中继、缓存、更新自检、保活
│  ├─ content.js              # 采集 + Shadow DOM 面板 + 渲染（公式/化学/代码/分区标签/背景）
│  ├─ options.html / .js      # 配置页：连接方式、模型、专家、外观、更新、缓存
│  └─ vendor/                 # KaTeX + mhchem + highlight.js（27 个文件 / 703 KB）
├─ icons/                     # 16 / 32 / 48 / 128
├─ relay/relay.py             # 可选本地中继（纯标准库 + requests）
├─ tools/                     # 构建、版本、审计、截图、mock 上游
├─ test/                      # CDP 端到端测试
├─ store/                     # 商店物料：文案、隐私政策、截图、300×300 图标
└─ dist/                      # 构建产物（zip + unpacked）
```

数据流：

```
选区/正文/截图 → content.js 打分截断 → Port 消息 → background.js fetch
→ 中继或直连上游 → SSE 逐行 → background 解 delta/reasoning → Port 回推 → 面板增量渲染
```

---

## 开发

```powershell
python tools/build.py            # → dist/answerfloat-<version>.zip + dist/unpacked/
python tools/bump_version.py     # 版本递增：patch（默认）/ minor / major / --set 1.2.3
python tools/release-audit.py    # 发布前审计：manifest/权限/密钥/产物/文档/截图/流水线
python tools/screenshot.py <扩展ID>            # 重新生成商店截图（--options-only 只拍配置页）
python tools/shot-expert.py <扩展ID>           # 专家模式截图
python tools/shot-bg.py <扩展ID>               # 自定义背景截图
python tools/shot-update.py <扩展ID>           # 更新提示截图
python tools/mock-openai.py                    # 本地假上游（无 Key 也能跑通全链路）
```

`build.py` 会先校验：manifest 必填字段、`description ≤ 132`、`name ≤ 45`、所有被引用的图标/脚本是否存在。

### 测试

测试都用 CDP 驱动 headless Edge，跑在**打包产物**上。前置：`http.server 8899`（`test/` 目录）+ 带扩展的 headless Edge（`--remote-debugging-port=9333`）。

| 脚本 | 覆盖 |
|---|---|
| `e2e_check.py` | 注入 → 面板挂载 → 流式回答 |
| `public_e2e.py` | 发布版直连链路（mock 上游，无需真 Key）+ 未配置引导 |
| `shot_e2e.py` | 框选截图 → 裁剪 → 多模态 |
| `math_e2e.py` | LaTeX / 化学式 / 代码高亮（12 组单测 + 真机） |
| `dollar_check.py` | `$...$` 判定边界（货币不误渲染） |
| `tabs_e2e.py` | 专家模式分区标签（5 标签 / 切换 / 复制全量） |
| `bg_e2e.py` | 自定义背景（上传 → 裁切 → 渲染 → 停用 → 移除） |
| `update_e2e.py` | 更新自检（新版/同版/忽略/非 https） |
| `key_sanitize.py` | Key 清洗（引号 / Bearer / 空格） |
| `model_fix.py` | base URL 规范化 + 模型名纠错 + 500 提示 |
| `config_e2e.py` / `bug_close.py` / `final_check.py` / `expert_e2e.py` | 配置页、关闭与兜底注入、发布前终检、专家请求体 |

---

## GitHub Actions

| 工作流 | 触发 | 做什么 |
|---|---|---|
| `ci.yml` | push 到 main / PR / 手动 | manifest 校验 → JS `node --check` → 确认 vendor 补丁 → Python 编译 → 打包 → 校验 zip → 上传 artifact |
| `release.yml` | 手动（选 patch/minor/major）或推 `v*` tag | 递增版本（手动时）→ 同步 `update.json` → 打包 → 打 tag → 发 Release 附 zip |

**发版两种方式**

```powershell
# A. 推 tag（版本号自己定，推荐）
git tag v1.5.0 && git push origin v1.5.0

# B. 网页点：Actions → Release → Run workflow → patch
```

tag 触发会校验 tag 与 `manifest.json` 版本一致，不一致直接失败。

### 版本与 tag 约定

| 类型 | 格式 | 来源 |
|---|---|---|
| 自动发布 | `vX.Y.Z`（小写） | `release.yml` 生成 |
| 历史发布 | `V1.0.0` / `V1.1.0` / `V1.3.0`（大写） | 早期手工上传，保留不动 |

`/releases/latest` 始终指向最新发布，所以 `update.json` 里的下载地址不用随版本改。

---

## 排错

### 直连状态码

| 现象 | 原因 | 处理 |
|---|---|---|
| `401 Authentication Fails` | 用校园网关的 Key 打了公网 `api.deepseek.com` | 换成配套的 Base URL |
| `403 API密钥不存在` | Key 带引号 / `Bearer ` / 空格 | 重新粘贴（扩展会自动清洗） |
| `403 API密钥不能为空` | 直连模式没存 Key | 在「直连 API」卡片里填 |
| `403 当前网络环境不支持` | 上游网关限制网络环境（校园网/VPN） | 连校园网或学校 VPN |
| `500 model字段值不正确` | 模型名大小写/拼写不对 | 点「拉取模型列表」选精确 id |
| `405 Not Allowed`（nginx） | Base URL 少了 `/v1` | 扩展会自动补 |
| `404 page not found` | Base URL 多了一层 | 检查地址 |
| `Failed to fetch` | 连不上（断网/代理/内网限制） | 看面板提示的「连不上目标地址」并检查网络 |

### 其他

| 现象 | 原因 | 处理 |
|---|---|---|
| 公式显示成 `\(x^2\)` | content script 是旧版 | `edge://extensions` 点「重新加载」再刷新页面 |
| 面板顶部有黄色提示条 | 渲染组件未加载 | 同上；配置页「检测渲染组件」可确认 |
| 页面里按快捷键没反应 | 装扩展前就开着的标签页 | 刷新页面，或直接点图标（后台会兜底注入） |
| 更新检查 `http-404` | Pages 还没构建完 / 更新源填错 | 等 1 分钟重试，或核对 URL |
| 中继模式 `Failed to fetch` | `relay.py` 没启动 | `python relay/relay.py` |

---

## 已知边界

- `file://` 页面需在扩展详情页勾选「允许访问文件 URL」
- `edge://`、扩展商店、PDF 内置阅读器无法注入（图标会闪红叉）
- MV3 service worker 空闲约 30s 回收；流式期间每 15s 心跳保活，超长思考仍可能断
- 推理模型把内容放在 `delta.reasoning`，会先吃掉大量 token；专家模式默认 16384
- 远端 CDN 脚本被 MV3 CSP 禁止，所有第三方库必须本地打包
- 图片题需要视觉模型；纯文本模型只会让图片路径 400

---

## 隐私

- **不收集任何数据**：没有后端、没有统计、没有账号
- 页面文字与截图只发往**你自己填写的 API 地址**
- Key 存在 `chrome.storage.local`（直连）或 `relay/config.json`（中继），不上传
- 背景图只存本机，不联网

完整政策见 [`store/privacy.md`](store/privacy.md)。

## 许可

第三方库：KaTeX（MIT）、mhchem（同属 KaTeX 发行包）、highlight.js（BSD-3-Clause）。详见 [`src/vendor/README.md`](src/vendor/README.md)。
