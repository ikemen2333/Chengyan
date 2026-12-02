# Changelog

## 0.6.4 — 2026-12-02

- **Compact Mode Fast-Path & OCR Vision Bypass (`src/linetutor/core.py`)**: On non-calculation queries in single-line mode (`compact=True`), skip slow multi-hundred-token CoT (`think=False`), cap output at 256 tokens, run a 1-round grounded KB pass (`max_rounds=1`, top-3 hits), and pass clean text-only screenshot OCR directly without re-encoding image patches locally when no diagram/figure is present — dramatically cutting response latency while keeping full deep thinking & `run_python` for calculation turns and full Chat mode.
- **Direct 1-Line Answer Display (`src/linetutor/core.py`, `src/linetutor/widgets.py`)**: Rewrite compact prompt instructions to put the option/answer directly on Line 1 without `Correct Answer:` / `Answer:` headers, and strip any redundant leading `Correct Answer:` / `Answer:` header lines in `SingleLineView.reflow()` so Line 1 never gets wasted on a bare label.
- **Tighter Cipher Escalation (`src/linetutor/router.py`)**: Require actual cipher-execution phrases instead of bare `encrypt`/`decrypt` words so conceptual MCQs with distractor options stay on fast local models while real cipher calculations still escalate to cloud + `run_python`.

## 0.6.3 — 2026-12-02

- **Fix Chat Window Crash on Cloud History (`src/linetutor/chat_ui.py`)**: Initialize trace pill list before inspecting `cloud_route` entries in `MessageCard._update_trace_banner()` so switching to the full Chat window after any cloud-routed turn never fails with `UnboundLocalError`.
- **Tray-Only Window Behavior on Windows (`src/linetutor/app.py`, `src/linetutor/chat_ui.py`)**: Use `Qt.WindowType.Tool` on both the compact bar and `ChatWindow` on Windows (retaining minimize/maximize/close title buttons on `ChatWindow`) so Chengyan leaves zero taskbar icon and lives cleanly in the system tray (single-click tray icon toggles visibility). Also polish `controls` transparent QSS and construct `ChatWindow` before hiding the compact bar.

## 0.6.2 — 2026-12-01

- **Built-In Zero-Dimming Region Screenshot (`src/linetutor/capture.py`, `src/linetutor/app.py`)**: Add `Ctrl+Alt+A` region capture overlay (transparent hit layer with zero screen dimming) and `Ctrl+Alt+R` silent repeat-last-region capture without relying on Windows Snipping Tool.
- **Zero-Flicker, Zero-Border, Zero-Blue Single-Line Mode (`src/linetutor/app.py`, `src/linetutor/ambient.py`)**: Suppress per-token reflow flashing and ticking seconds while generating in single-line mode (rendering only calm static status until completion), remove busy-state controls/blue stop highlights, eliminate hover/scroll borders, add 220ms hover-intent debounce and QSS caching, and calm ambient polling hysteresis.
- **Instant Stop, Stale-Result Isolation & Runaway Thinking Guard (`src/linetutor/transport.py`, `src/linetutor/cloud.py`, `src/linetutor/core.py`)**: Introduce `CancelToken` to abort blocked HTTP streams immediately on Stop, invalidate stale worker signals via `_turn_seq` so cancelled turns never overwrite subsequent screenshots, isolate standalone compact screenshots from prior turn history, and cap runaway silent thinking at `MAX_THINK_SECONDS` (90s) before switching to direct answer synthesis (`think=False`).

## 0.6.1 — 2026-11-30

- **Gemini `<thought>` Streaming Fix (`src/linetutor/cloud.py`)**: Safely handle boolean `extra_content.google.thought` SSE markers and split `<thought>...</thought>` spans cleanly across partial chunk boundaries without `TypeError`.
- **PowerPoint Empty Notes Guard (`src/linetutor/library.py`)**: Guard `notes_slide.notes_text_frame` against `None` when extracting `.pptx` slide notes.
- **Hybrid Router Word-Boundary Precision (`src/linetutor/router.py`)**: Require word boundaries on English action triggers and numeric/algebraic context on operator checks so conceptual KB lookups containing terms like `encryption`, `recomputes`, or symbolic notation like `h = H(x)` stay local when covered by indexed slides, while actual cipher/base/IP/equation calculations still escalate to cloud.

## 0.6.0 — 2026-11-30

- **Zero-Clutter Smart Hybrid Cloud Routing (`src/linetutor/router.py`, `src/linetutor/cloud.py`)**: Keep local KB lookups and strict local mode on private Ollama while automatically escalating calculation/math/cipher/code/OCR-screenshot or KB-miss hard queries to **DeepSeek (`deepseek-flash`)**, **Google Gemini (`gemini-4-hydrogen` / `gemini-4-neon`, default `medium` thinking + `thought_signature` tool continuity)**, or any OpenAI-compatible `/v1` endpoint — preserving full local `run_python` sandbox verification and matched KB formulas.
- **Uncluttered Single-Line Overrides**: Keep the 44px ambient floating mini-bar clean with invisible prefix overrides (`! ` force cloud, `@ ` force local), subtle `云端推演…` phase text, `···` menu **用云端重算当前题**, and chat card **云端重算** action with automatic fallback to local models on network/HTTP failure.
- **Isolated Credential Store (`src/linetutor/secrets.py`)**: Store per-provider keys exclusively in `DATA/secrets.json` (never in `settings.json`, logs, or release packages).
- **Silent Built-in GitHub Releases Updater (`src/linetutor/updater.py`)**: Silently checks `releases/latest` offline-safely in the background, surfaces a dismissible banner inside the main Chat window (never interrupting the floating mini-bar), verifies SHA256 against `SHA256SUMS.txt` on Windows setup downloads, and adds one-click **检查更新** in Preferences.

## 0.5.0 — 2026-11-30

- **Mini-Harness v0.5 & Code Interpreter**: Add turn-scoped stateful `PythonSession` preserving variables across multi-round `run_python` calls, pre-bind exact `USER_INPUT` and `OCR_TEXT` variables, and enforce round-trip forward/inverse self-verification guidance; expand tool budget to 8 rounds with final-round synthesis lock.
- **KV Cache Discipline & Tool Pruning**: Prune older tool outputs after round 2 (`_prune_old_tool_messages`) while leaving system prompt and `<preloaded_local_knowledge>` prefixes untouched; auto-expand continuation slide/section neighbors (`_is_continuation_page`) during pre-retrieval.
- **Dual Local Backends & Active VRAM Release**: Add Settings switcher between built-in Ollama (`127.0.0.1:11434`) and local OpenAI-compatible gateways (`127.0.0.1:8080/v1`) with UTF-8 SSE decoding, CPU-only embedding isolation (`num_gpu=0`) when `/v1` is active, 5-minute `keep_alive`, one-click **立即释放显存**, and full process-tree cleanup on quit.
- **Editorial Precision UI (`DESIGN.md`)**: Rework chat workspace, Preferences Studio, Knowledge Base inspector, Markdown tables, and custom dropdown/switch controls onto unified warm alabaster neutrals and monochrome primary actions (`Cloud` / `Sand` / `Sage` / `Night`).
- **macOS Support & Dual-Platform CI/CD**: Add Apple Silicon / macOS (`darwin`) runtime installer, Metal memory auto-detection, PyInstaller `.app` + `.dmg` builder (`scripts/build_macos.py`), and GitHub Actions cross-platform test & tagged Release workflows.

## 0.4.0 — 2026-11-30

- Redesign the floating compact bar into an unobtrusive, translucent ambient-matching mini-chat bar: samples surrounding screen colors automatically, stays nearly invisible at rest, supports inline 1-line prompting (`Enter` to send, `Ctrl+V` paste screenshot, `↑/↓` history), dynamic 1/2/N-line height resizing, and one-click copy.
- Upgrade the local knowledge base into a true pre-indexed KB: uses GPU-accelerated batch embedding with automatic VRAM release and CPU single-query search, slide/page-coherent chunking (`1400/180`), universal cross-page running header/footer filtering, and page-merged instant pre-retrieval alongside autonomous multi-round tool lookup (`search_knowledge` / `read_document_context`).
- Add one-click output language control (`跟随提问 / 纯英文 / 简体中文`) in Preferences, Chat composer, and floating bar menu so bilingual or Chinese courseware can reliably produce pure-English answers.
- Add local-first automatic web search fallback (Bing RSS + Wikipedia API, zero API keys required) when the local KB has no relevant hit (disabled in strict local mode).
- Standardize natural chat on always-on deep thinking with unlimited local output budget (`num_predict=-1`, no token throttling), intra-turn thinking preservation across tool rounds, anti-repetition loop guards, automatic HTTP 500 cold-load retry, and `OLLAMA_FLASH_ATTENTION='0'` stability for NVIDIA RTX 50-series GPUs.
- Include a universal zero-I/O, zero-network Python Code Interpreter sandbox (`run_python`, supporting `math`, `ipaddress`, `numpy`, `statistics`, `re`, etc. with sandbox line-number error feedback) alongside local KB and web search tools.
- Remove the 4096-context and forced-JSON bottlenecks on natural chat; add searchable SQLite persistent sessions, live thinking timer (`思考过程 · Xs · N 字`), Pygments syntax highlighting, math formatting, and message edit/regenerate.
- Redesign Preferences (2-column grouped cards), Knowledge Base Studio (inspector + live search + quick note + one-click re-index), and First-Run Hardware-Aware Onboarding Wizard (`Qwen3.5-9B` / `Qwen3.5-4B`).

## 0.3.1 — 2026-11-03

- Add a per-user Windows installer with matching application identities on desktop and Start shortcuts.
- Register the application in Windows installed apps with a standard uninstaller.
- Separate the installed program from persistent models, documents and settings; uninstall preserves user data.
- Add executable version metadata and a verified, non-destructive portable-data migration script.
- Keep the portable edition available and prevent its shortcut helper from replacing an installed shortcut.

## 0.3.0 — 2026-11-03

- Rename the product to 澄言 (Chengyan); retain existing local models and documents.
- Replace the dense dark interface with a light conversation workspace and four theme presets.
- Make natural conversation the default; add one-click compact practice / chat switching.
- Support dragging the reader text and resizing all edges; persist both dimensions and positions.
- Remove default and dialog-wide always-on-top; make reader pinning explicit and optional.
- Replace color pickers and technical settings labels with plain-language presets and controls.
- Add in-memory conversation switching, native title-bar colors and accessible icon actions.
- Fix transparent reader hit areas and short-window welcome-card clipping found during Computer Use QA.
- Add Windows UI tests, exportable previews, and updated portable/source packaging.

## 0.2.0 — 2026-11-02

- Remove DeepSeek, API credentials and web search from the answer path.
- Replace clipped multiline editor with a single-line painted reader and wheel navigation.
- Add conventional conversation cards, screenshot attachments and plain-answer copy.
- Add appearance controls, persisted position, opacity, colors and hover buttons.
- Enforce concise structured answers; label confidence as uncalibrated self-report.
- Use native vision directly; reserve local OCR for document retrieval.
- Fix RapidOCR wide-image upscaling and ineffective thread overrides; prewarm course OCR.
- Add strict course mode, public tests, local evaluation and offline verification scripts.
- Separate source from private runtime/data and provide Windows build/release tooling.

## 0.1.0

Initial private prototype with screenshot input, local course indexing and optional online providers.
