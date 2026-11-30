# Third-party software and model notices

LineTutor source is licensed under AGPL-3.0-or-later. Dependencies remain under their own licenses. This list identifies major direct components, not a replacement for their license texts. Binary distributions include the license files collected in `_internal`; retain them when redistributing.

| Component | License / official source |
| --- | --- |
| PyMuPDF | AGPL-3.0 or commercial license; this project uses the AGPL distribution. https://pymupdf.readthedocs.io/en/latest/about.html |
| PySide6 / Qt | LGPL-3.0 / GPL / commercial terms depending on component. https://doc.qt.io/qtforpython-6/licenses.html |
| Requests | Apache-2.0. https://github.com/psf/requests |
| python-pptx | MIT. https://github.com/scanny/python-pptx |
| python-docx | MIT. https://github.com/python-openxml/python-docx |
| RapidOCR | Apache-2.0 project; retain OCR asset notices supplied upstream. https://github.com/RapidAI/RapidOCR |
| ONNX Runtime | MIT. https://github.com/microsoft/onnxruntime |
| NumPy | BSD-3-Clause. https://github.com/numpy/numpy |
| Pillow | HPND and bundled library notices. https://github.com/python-pillow/Pillow |
| Ollama runtime | MIT plus third-party runtime notices. Downloaded separately only on explicit installation. https://github.com/ollama/ollama |
| llama.cpp | MIT, supplied through Ollama. https://github.com/ggml-org/llama.cpp |
| PyInstaller | GPL with bootloader exception; build tool. https://pyinstaller.org/en/stable/license.html |

Qwen model weights are downloaded separately. Consult the exact model card and license before redistributing weights: [Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B), [Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B). User documents are not licensed by this project and are never included in source/release archives.

For Qt LGPL distribution, keep the dynamically loaded Qt libraries replaceable, retain notices, and provide access to corresponding Qt/PySide source as required by the relevant terms. LineTutor does not statically link Qt. Publish corresponding LineTutor source alongside binary releases.
