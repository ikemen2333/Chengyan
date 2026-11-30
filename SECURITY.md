# Security and privacy

This is a local, single-user desktop tool. The default private inference service listens only on loopback. There is no authentication layer or multi-user access control for that local port. Do not expose it to a LAN or the Internet.

Only import documents you trust. PDF/Office parsers and local OCR process input files; keep dependencies updated. Course text is untrusted reference material and cannot override the answer rules. This does not eliminate all prompt injection or hallucinations.

The default app keeps screenshots and chat in memory. Imported originals, index, model files and local diagnostics remain on disk under `app/data`; removing an index entry preserves the copied original. Share only the prepared release/source archives. Check diagnostics for paths and private information before reporting an issue.

If reporting a security problem, give reproduction steps with a synthetic document and describe the affected version. Do not post secrets or private course data in public issues. The project currently has no dedicated private vulnerability mailbox; use a repository's private vulnerability reporting facility if its maintainer enables it.
