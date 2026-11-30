<div align="center">

# 澄言 · Chengyan

**Local-First AI Workspace & Floating Companion for Academic Reasoning and Knowledge Work**

[![Version](https://img.shields.io/badge/version-v0.5.0-18181b?style=flat-square)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-AGPL--3.0--or--later-3f5f8a?style=flat-square)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%20x64%20%7C%20macOS%20Apple%20Silicon-4a5568?style=flat-square)](#-installation--quick-start)
[![Privacy](https://img.shields.io/badge/privacy-100%25%20Local%20Loopback-2f7a5e?style=flat-square)](#-privacy--security-architecture)

*Quiet daylight typography, a stateful zero-I/O Python Code Interpreter, and a GPU-indexed local Knowledge Base — packaged cleanly with **zero bundled model weights** and one-click first-run setup.*

<br />

<img src="docs/screenshots/chat-light.png" alt="Chengyan Light Workspace" width="88%" />

</div>

---

## Showcase

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/chat-dark.png" alt="Dark Mode Chat" width="100%" />
      <br /><sub><b>Night Theme Workspace</b> — Collapsible thinking timer, Pygments code cards & math formatting</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/library-light.png" alt="Knowledge Base Studio" width="100%" />
      <br /><sub><b>Knowledge Base Studio</b> — Pre-indexed cards, bilingual tags, OCR & hybrid search testing</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/chat-empty.png" alt="Editorial Empty State" width="100%" />
      <br /><sub><b>Warm Editorial Canvas</b> — Calm neutral palette with monochrome primary actions (<a href="DESIGN.md">DESIGN.md</a>)</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/settings-dark.png" alt="Preferences Studio" width="100%" />
      <br /><sub><b>Preferences Studio</b> — Instant theme switching, local gateway switcher & one-click VRAM unload</sub>
    </td>
  </tr>
</table>

---

## Why Chengyan?

- **Stealth Floating Mini-Bar + Full Workspace**: Stay tucked inconspicuously over slides, browsers, or terminals with an adaptive ambient mini-bar (`Ctrl+Alt+Space`), paste screenshots (`Ctrl+Alt+V`), or expand into a full calm reading room.
- **Pre-Indexed Hybrid Knowledge Base**: Drop PDF, PPTX (including smart OCR on image-heavy slides), DOCX, Markdown, TXT, or images. Extractive metadata, bilingual keywords, and `qwen3-embedding:0.6b` vectors are built once cleanly; queries automatically merge same-page chunks and expand `continued` / multi-step neighbor pages.
- **Stateful Local Code Interpreter (`run_python`)**: A strict AST-inspected, zero-I/O, zero-network REPL scoped per conversation turn (`math`, `numpy`, `ipaddress`, `statistics`, `fractions`, `re`), pre-seeded with verbatim `USER_INPUT` and `OCR_TEXT` so local 9B models never miscount characters or lose delimiter structure.
- **Agentic Harness with KV-Cache Discipline**: Supports up to 8 tool rounds (`search_knowledge`, `read_document_context`, `run_python`, optional keyless `search_web`), prunes old tool outputs after round 2 without mutating system or preloaded prefixes, and prevents repetition loops.
- **Dual Local Backends & Clean VRAM Lifecycle**: Ships out-of-the-box with private Ollama (`127.0.0.1:11434`) plus optional switching to any local OpenAI-compatible `/v1` gateway (e.g., `llama.cpp` on `127.0.0.1:8080/v1`), automatic 5-minute `keep_alive`, one-click VRAM release, and zero background orphan processes on exit.
- **One-Click First-Run Setup (No Weights in Repo)**: Releases ship **only the lightweight application** — on first launch, Chengyan detects your GPU VRAM / Apple Silicon Unified Memory and downloads the right local runtime & quantized Qwen3.5 weights automatically.

---

## Architecture

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                    PySide6 Desktop UI (DESIGN.md)                       │
│   Floating Ambient Mini-Bar  │  Chat Workspace  │  Knowledge Studio     │
└──────────────────────────────┬──────────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                       Agentic Tutor Harness                             │
│  • Auto-Continuation Preload + Hybrid Search (BM25 + Qwen3-Embedding)   │
│  • 8-Round Tool Loop + Old Tool Output Pruning (KV Prefix Preserved)    │
│  • Stateful PythonSession (USER_INPUT / OCR_TEXT · AST Whitelist · 3s)  │
└──────────────┬───────────────────────────────────────┬──────────────────┘
               │ Loopback Only (validate_loopback)     │
               ▼                                       ▼
┌──────────────────────────────┐         ┌────────────────────────────────┐
│   Built-in Ollama (:11434)   │         │  Local /v1 Gateway (:8080/v1)  │
│  • Qwen3.5-9B / Qwen3.5-4B   │         │  • llama.cpp / compatible SSE  │
│  • CUDA / Vulkan / Metal     │         │  • CPU-only embed isolation    │
└──────────────────────────────┘         └────────────────────────────────┘
```

---

## Installation & Quick Start

Download the pre-built installer for your OS from [**GitHub Releases**](../../releases). **No Python environment is required for end users**, and **no model weights are bundled** in the download.

### Windows 10 / 11 (x64)
1. Download **`Chengyan-v0.5.0-setup-x64.exe`** (or portable **`Chengyan-v0.5.0-windows-x64.zip`**).
2. Run the installer (per-user install into `%LOCALAPPDATA%\Programs\Chengyan`, no admin rights needed; your models & knowledge base stay safely in `%LOCALAPPDATA%\Programs\ChengyanData`).
3. On first launch, click **「一键准备离线环境」** in the onboarding wizard to download the private Ollama runtime and recommended model once.

### macOS (Apple Silicon M1/M2/M3/M4 · Experimental)
1. Download **`Chengyan-v0.5.0-macos-arm64.dmg`**.
2. Drag **`Chengyan.app`** into **`Applications`** (if macOS Gatekeeper warns on unsigned apps, right-click `Chengyan.app` → **Open**, or run `xattr -cr /Applications/Chengyan.app`).
3. On first launch, click **「一键准备离线环境」** — Chengyan automatically locates existing `/Applications/Ollama.app` / Homebrew `ollama` or downloads the official macOS Ollama binary into `~/Library/Application Support/ChengyanData`.

### Hardware Guide

| Hardware Profile | Recommended Tier | Disk Needed | Notes |
|---|---|---|---|
| **8 GB+ NVIDIA GPU** (RTX 4060/5060+) or **16 GB+ Mac** | **`qwen3.5:9b-q4_K_M`** | ~7.1 GB | Strongest reasoning, tool calling & vision |
| **4 GB VRAM / Integrated GPU / 8 GB Mac** | **`qwen3.5:4b`** | ~4.0 GB | Lightweight & responsive |

---

## Shortcuts

| Action | Shortcut |
|---|---|
| Toggle Floating Mini-Bar | `Ctrl + Alt + Space` |
| Ask from Clipboard / Screenshot | `Ctrl + Alt + V` |
| Quick Copy Answer | `Ctrl + Shift + C` |
| Adjust Floating Bar Font Size | `Ctrl + Scroll` |
| Expand to Main Window | Double-click mini-bar answer area |

---

## Privacy & Security Architecture

- **100% Local Data Residency**: Conversations (`sessions.sqlite3`), KB documents/embeddings (`library.sqlite3`), and model blobs remain strictly on your device.
- **Strict Loopback Enforcement**: `validate_loopback()` restricts inference URLs to `127.0.0.1`, `localhost`, or `::1`, disabling redirects and environment HTTP proxies.
- **Sandboxed Code Interpreter**: `PythonSession` rejects `open`, `eval`, `exec`, OS/filesystem/network modules, and dunder reflection at the AST level before execution, with a hard 3-second thread timeout.
- **Optional Keyless Web Fallback**: Disabled automatically in **「严格仅依据本地资料」** (Strict Local Mode).

---

## Development & Building from Source

```bash
# 1. Clone & install dependencies (Python 3.12+)
git clone https://github.com/ikemen2333/Chengyan.git
cd Chengyan
python -m venv .venv
# Windows: .\.venv\Scripts\pip install -e ".[dev]"
# macOS:   ./.venv/bin/pip install -e ".[dev]"

# 2. Run test suite (54 tests, offscreen Qt supported)
python -m unittest discover -s tests -v

# 3. Launch from source
python scripts/run.py
```

<details>
<summary><b>Build Release Artifacts (Windows Installer / macOS DMG)</b></summary>

```powershell
# Windows portable ZIP + Inno Setup installer
.\.venv\Scripts\python.exe scripts\build_windows.py
.\.venv\Scripts\python.exe scripts\package_release.py --output releases\0.5.0
.\.venv\Scripts\python.exe scripts\build_installer.py --output releases\0.5.0
```

```bash
# macOS .app bundle + .dmg
./.venv/bin/python scripts/build_macos.py --output releases/0.5.0
```

Tagging `git tag v0.5.0 && git push --tags` automatically triggers [`.github/workflows/release.yml`](.github/workflows/release.yml) to build and publish Windows + macOS installers together on GitHub Releases.

</details>

---

## License

Licensed under [**AGPL-3.0-or-later**](LICENSE). Third-party dependency notices are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
