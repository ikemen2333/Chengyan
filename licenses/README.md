# License texts and source locations

The LineTutor license is in the root `LICENSE`. Binary packages also collect dependency license/notice files from the installed distributions into `third-party-licenses`, with exact versions in `dependencies.json`. Retain those files.

Qt/PySide uses dynamically loaded, unmodified libraries. Upstream source and release-specific notices:

- Qt source: https://code.qt.io/cgit/qt/qtbase.git/
- PySide source: https://code.qt.io/cgit/pyside/pyside-setup.git/
- Qt 6.12 source releases: https://download.qt.io/official_releases/qt/6.12/
- Qt licensing: https://www.qt.io/licensing/open-source-lgpl-obligations
- PyMuPDF source: https://github.com/pymupdf/PyMuPDF/tree/1.26.7

Other dependency source URLs and versions are recorded in the binary notice manifest. Installer-downloaded Ollama keeps its upstream archive notices separately under `runtime/ollama`. Model licenses are obtained with the exact upstream model cards; weights are not bundled here.
