# 第三方库（vendored）

MV3 禁止远程加载脚本，所以这些库全部本地打包。**升级时请一并核对下面的版本与补丁。**

| 文件 | 来源 | 版本 | 大小 |
|---|---|---|---|
| `katex/katex.min.js` | [KaTeX](https://katex.org/) `dist/katex.min.js` | 0.16.11 | 275 KB |
| `katex/katex.min.css` | 同上 `dist/katex.min.css` | 0.16.11 | 23 KB |
| `katex/mhchem.min.js` | 同上 `dist/contrib/mhchem.min.js` | 0.16.11 | 34 KB |
| `katex/fonts/*.woff2` | 同上 `dist/fonts/`（只保留 woff2） | 0.16.11 | 254 KB |
| `hljs/highlight.min.js` | [highlight.js](https://highlightjs.org/) `@highlightjs/cdn-assets` | 11.9.0 | 122 KB |
| `hljs/theme-light.css` | 同上 `styles/github.min.css` | 11.9.0 | 1.3 KB |
| `hljs/theme-dark.css` | 同上 `styles/github-dark.min.css` | 11.9.0 | 1.3 KB |

许可证：KaTeX 为 MIT，highlight.js 为 BSD-3-Clause。

## 对 highlight.js 的补丁

原版浏览器包在加载时会注册：

```js
window.addEventListener("DOMContentLoaded", () => { N && w() })   // w = highlightAll
```

在 content script 里这会**顺带把宿主页面自己的代码块也高亮**（往页面 DOM 注入 `<span>`），属于不该有的副作用。`tools/patch_vendor.py` 会把这段自动注册替换成 `void 0`，并在文件头写入 `/* af-patched ... */` 标记，之后只由 `content.js` 在渲染完成时手动调用 `hljs.highlightElement()`。

CI 会检查该标记是否还在（见 `.github/workflows/ci.yml`），丢了会直接失败。

## 升级步骤

```powershell
# 1. 下载新版本到同一路径（保持文件名不变）
# 2. 重新打补丁
python tools/patch_vendor.py
# 3. 校验
node --check src/vendor/hljs/highlight.min.js
python tools/build.py
```
