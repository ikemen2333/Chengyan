# Contributing

Use Python 3.12 on Windows and run `scripts/setup.ps1`. Run `python -m unittest discover -s tests -v` in the virtual environment before submitting changes. Unit tests use temporary documents and fake inference; they do not require model downloads. Real inference checks are explicit scripts and need installed models.

Keep the answer path offline and loopback-only. Separate any future network installer from inference. Do not commit model weights, runtime binaries, personal course documents, screenshots, chat exports, local settings or logs. Use synthetic public examples for regression tests.

For performance changes, include hardware, model/quantization, context, cold/warm state, image size, prompt/output counts, total latency and memory use. Distinguish measured results from expectations. Do not report model confidence as an accuracy percentage.

By contributing, you agree to license contributions under AGPL-3.0-or-later.
