# 发布清单

```
store/
├─ icon300.png              商店图标 300×300
├─ listing-zh.md            中文文案（名称/简述/详述/权限说明）
├─ listing-en.md            英文文案
├─ privacy.md               隐私政策（中英双语）
└─ screenshots/
   ├─ panel-light.png       1280×800 悬浮窗·浅色·完整解答
   ├─ panel-math.png        1280×800 数学题·LaTeX 渲染
   ├─ panel-expert.png      1280×800 专家模式·知识点下拉
   ├─ panel-expert-solution.png 1280×800 专家模式·小问下拉
   ├─ panel-update.png      1280×800 发现新版本提示条
   ├─ panel-bg.png          1280×800 自定义背景
   ├─ panel-chem.png        1280×800 化学题·化学方程式
   ├─ panel-code.png        1280×800 编程题·代码高亮
   ├─ panel-dark.png        1280×800 悬浮窗·深色·思考过程折叠
   ├─ panel-thinking.png    1280×800 流式思考中（字数实时跳动）
   ├─ options-light.png     1280×800 配置页·浅色
   └─ options-dark.png      1280×800 配置页·深色
```

上传产物在 `dist/`：

- `dist/answerfloat-1.6.0.zip` —— 商店上传包（manifest + src + icons + vendor），约 429 KB
- `dist/unpacked/` —— 同内容的目录版，用于本地「加载解压缩的扩展」验收

## 提交步骤（Edge 加载项）

1. 打开 <https://partner.microsoft.com/dashboard/microsoftedge/>
2. 「新建扩展」→ 上传 `dist/answerfloat-1.6.0.zip`
3. 填写 `listing-zh.md` 里的名称 / 简短说明 / 详细说明
4. 上传 `icon300.png` 与 `screenshots/` 里的 1280×800 截图
5. 隐私：把 `privacy.md` 托管到任意可公开访问的地址（GitHub Pages / Gist raw 均可），把 URL 填进「隐私政策 URL」
6. 权限说明：粘贴 `listing-zh.md` 里的「权限用途说明」表格
7. 提交审核（通常 1–7 个工作日）

## Chrome 应用商店（可选）

1. <https://chrome.google.com/webstore/devconsole> → 新建条目 → 上传同一个 zip
2. 其余同上；Chrome 要求截图 1280×800 或 640×400，已满足

## 提交前自查

- [x] `manifest.json` 版本号 1.6.0，`description` ≤ 132 字符
- [x] 图标齐全（16/32/48/128），无缺文件
- [x] 无远程代码：KaTeX / mhchem / highlight.js 全部本地打包，不加载任何 CDN
- [x] highlight.js 已打补丁（不会影响宿主页面）
- [x] 无 `eval` / `new Function` / 远程脚本注入
- [x] 隐私政策写明「不收集数据 + 目的地由用户配置」
- [x] 已用 `dist/unpacked` 实测：注入、悬浮窗、流式、图片链路、公式、化学式、代码高亮全部通过
- [x] CI 会在每次 push 时重复上述校验（`.github/workflows/ci.yml`）
