# Kuromium

**面向 personal AI agents 的隐私隔离 Chromium 运行时。**

[English](README.md) · [中文](README.zh-CN.md)

基于上游 Chromium `159.0.8154.34` 的纯源码元仓库（`src_overlay/` + 18 个有序补丁）。按原样提供。

---

## 实现范围

- **纯 C++，零主世界 JS 注入**：改动全部位于 Blink、V8 Inspector、Skia/ANGLE 与网络栈，不向页面注入脚本。
- **单进程多上下文隔离**：通过共享内存跨 Renderer、Worker、OOPIF、GPU 与网络进程同步环境状态；每个上下文一个 persona，首次导航后固定。
- **跨接口一致性**：Canvas、权限、媒体查询、输入事件、滚动条、WebGL/WebGPU 与时区/语言/语音全链路对齐；接入 BrowserForge 真实桌面分布，默认保留原生 Audio 与几何布局，网络层支持严格 WebRTC 防泄漏与纯 IPv4 DNS。
- **SDK**：提供 Python（Sync/Async）与 TypeScript 的 Playwright 封装，支持 Isolated-World 透明交互与 Linux 硬件 GPU 透传。
- **发行构建**：静态 ThinLTO 构建，启用 Chromium PGO 与 V8 Builtins PGO。

---

## 基线实测

Linux x86_64 headless（`--headless=new`，CPU SwiftShader，`out/release`）只读诊断结果：

| 检查项 | 结果 |
|---|---:|
| `tests/run_all.py --include-live-tls --include-widevine` | **7 / 7 pass**（`39.0s`，0 主世界泄漏） |
| Sannysoft | **57 / 57 pass** |
| Rebrowser Detector | **0 leaks**（所有自动项绿灯） |
| CreepJS | **0% headless · 0% stealth**（仅 CPU SwiftShader 带来的 `25% like headless`） |
| `tls.peet.ws` / BrowserLeaks WebRTC | **Chrome 159 原生 JA4 & H2 · 0 leaks** |

---

## 编译

Chromium 上游源码与编译缓存默认放在仓库外部（`KUROMIUM_WORKSPACE`，默认 `~/build/kuromium`）。

```bash
python3 scripts/kuromium.py docker-build
python3 scripts/kuromium.py sync
python3 scripts/kuromium.py patch
python3 scripts/kuromium.py build --profile release --jobs 28
python3 scripts/kuromium.py verify --profile release --include-live-tls
```

---

## 最小用法

```bash
pip install -e sdk/python
```

```python
from playwright.sync_api import sync_playwright
import kuromium

with sync_playwright() as p:
    browser = kuromium.launch(
        p,
        executable_path="/path/to/kuromium",
        humanize=True,
        ipv4_only=True,
    )
    page = browser.new_page()
    page.goto("https://example.com")
    browser.close()
```

---

## 协议

[GNU AGPLv3](LICENSE)（附 OpenSSL/BoringSSL 第 7 条链接例外）。第三方声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 文档

- [CHANGELOG.md](CHANGELOG.md)
- [docs/SDK_REFERENCE.md](docs/SDK_REFERENCE.md)
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
- [docs/HARDWARE_GPU.md](docs/HARDWARE_GPU.md)
- [docs/UPGRADING_CHROMIUM.md](docs/UPGRADING_CHROMIUM.md)
- [docs/UPGRADE_LOG.md](docs/UPGRADE_LOG.md)
- [docs/PATCH_CATALOG.md](docs/PATCH_CATALOG.md)
