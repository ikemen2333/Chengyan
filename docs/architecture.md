# Architecture

```text
Windows Qt UI (bar + chat + tray + local hotkeys)
  → Tutor: one question, selected course, optional previous turn
  → optional RapidOCR (CPU) when a screenshot needs course retrieval
  → SQLite course index: embedding similarity + keyword score
  → loopback-only Ollama API
  → Qwen3.5 native vision/text → structured JSON → concise answer + local citations
```

`transport.py` validates the endpoint, disables requests environment proxies and redirects, streams tokens, and records model timings. `core.py` supplies the rules and validates short-answer output. UI receives only the answer field during streaming, not raw JSON. Strict course mode additionally requires an actual supplied citation; citation presence is not proof of factual entailment.

`widgets.py` wraps the answer into display lines using Qt layout, but paints only the selected line. Wheel selects a line; it is not a clipped multiline editor. `chat_ui.py` owns conventional question/answer cards and plain-text copy. `app.py` owns the one active answer worker, tray, session state and settings.

`library.py` copies imported originals into private data, extracts locations, chunks with overlap, and stores vectors in SQLite. `ocr.py` has lazy initialization, bounded image-result cache and a lock around the CPU OCR instance. `settings.py` stores only known settings and drops legacy provider fields.

`service.py` starts the private runtime on loopback only if no service is already available. If another Ollama service already owns that port, this app uses it and does not change its environment or kill it. In that situation, its startup parameters/model directory remain controlled by its owner.

`runtime_installer.py` and `download_models.py` are separate explicit installation paths. They fetch official artifacts only after the user starts installation. The pinned runtime archive is SHA-256 verified before extraction. Model downloads are managed by the local Ollama service. There is no automatic online fallback.

`app/` and `build/` are private/local. The release script takes a committed source snapshot and only EXE + `_internal` from the build output, excluding build-time diagnostics and personal data. Binary packages carry the matching source snapshot and dependency notices.
