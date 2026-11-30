"""Knowledge Base Studio: NotebookLM/Apple-inspired library manager with Knowledge Cards, tag pills, and live hybrid search."""
import html
from pathlib import Path
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap, QAction
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QProgressBar, QFileDialog, QMessageBox, QTextBrowser, QApplication,
    QSplitter, QPlainTextEdit, QWidget, QFrame, QScrollArea,
)
from .core import Library, Ollama, Cancelled, SUPPORTED
from .widgets import Worker
from .design import APP_NAME, palette, icon, stylesheet, soft_shadow


def button(text, tip, callback, obj_name=None, ico=None):
    b = QPushButton(text)
    if obj_name:
        b.setObjectName(obj_name)
    if ico:
        b.setIcon(ico)
    b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(callback)
    return b


class NoteDialog(QDialog):
    def __init__(self, default_course='默认资料', theme_key='cloud', parent=None):
        super().__init__(parent)
        self.setObjectName('settingsRoot')
        self.setWindowTitle(APP_NAME + ' · 新建知识笔记')
        self.resize(560, 440)
        self.setStyleSheet(stylesheet(theme_key))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)

        hdr = QLabel('新建知识笔记')
        hdr.setStyleSheet('font-size:18px;font-weight:600;')
        lay.addWidget(hdr)

        top = QHBoxLayout()
        top.setSpacing(10)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText('笔记标题，例如：密码学常见算法速查')
        self.title_edit.setFixedHeight(36)
        top.addWidget(self.title_edit, 2)
        self.course_edit = QLineEdit(default_course or '默认资料')
        self.course_edit.setPlaceholderText('分类')
        self.course_edit.setFixedHeight(36)
        top.addWidget(self.course_edit, 1)
        lay.addLayout(top)

        self.body_edit = QPlainTextEdit()
        self.body_edit.setPlaceholderText('直接粘贴或输入要沉淀到本地知识库的内容（支持 Markdown）…')
        lay.addWidget(self.body_edit, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        cancel = QPushButton('取消')
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        save = QPushButton('保存并索引')
        save.setObjectName('primary')
        save.setCursor(Qt.CursorShape.PointingHandCursor)
        save.clicked.connect(self._accept)
        btns.addWidget(save)
        lay.addLayout(btns)

    def _accept(self):
        if not self.body_edit.toPlainText().strip():
            QMessageBox.information(self, '提示', '请先输入笔记正文。')
            return
        self.accept()


class LibraryDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setObjectName('libraryRoot')
        self.setWindowTitle(APP_NAME + ' · 本地知识库')
        self.resize(980, 620)
        self.setMinimumSize(760, 500)
        self.setAcceptDrops(True)
        self.settings = settings
        self.theme_key = self.settings.get('theme', 'cloud')
        self.library = Library()
        self.worker = None
        self.docs = []

        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setProperty('uiTheme', self.theme_key)
        self.setStyleSheet(stylesheet(self.theme_key))
        t = palette(self.theme_key)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 18)
        outer.setSpacing(14)

        # ---- Header Row ----
        header = QHBoxLayout()
        header.setSpacing(12)
        h_left = QVBoxLayout()
        h_left.setSpacing(3)
        h_title_row = QHBoxLayout()
        h_title_row.setSpacing(10)
        title = QLabel('本地知识库')
        title.setStyleSheet('font-size:21px;font-weight:600;')
        h_title_row.addWidget(title)
        self.stats_badge = QLabel('0 份资料')
        self.stats_badge.setObjectName('statPill')
        h_title_row.addWidget(self.stats_badge)
        h_title_row.addStretch()
        h_left.addLayout(h_title_row)

        hint = QLabel('拖入或导入 PDF、Word、PPT、Markdown、TXT、图片，将自动提炼关键词、摘要与语义向量索引。')
        hint.setObjectName('muted')
        h_left.addWidget(hint)
        header.addLayout(h_left, 1)

        self.add = button('添加文件', '选择需要导入并建立索引的文件', self.add_files, obj_name='primary', ico=icon('plus', t['ink_btn_text']))
        self.folder = button('导入文件夹', '批量导入整个文件夹中的文档', self.add_folder, ico=icon('folder', t['text2']))
        self.note_btn = button('新建笔记', '直接粘贴或编写一段知识并索引', self.create_note, ico=icon('note', t['text2']))
        for b in (self.add, self.folder, self.note_btn):
            b.setFixedHeight(34)
            header.addWidget(b)
        outer.addLayout(header)

        # ---- Unified Toolbar Card ----
        toolbar_card = QFrame()
        toolbar_card.setObjectName('kbToolbar')
        tb = QHBoxLayout(toolbar_card)
        tb.setContentsMargins(14, 9, 14, 9)
        tb.setSpacing(10)

        c_lbl = QLabel('分类')
        c_lbl.setObjectName('muted')
        c_lbl.setStyleSheet('font-weight:600;')
        tb.addWidget(c_lbl)
        self.course = QLineEdit('默认资料')
        self.course.setPlaceholderText('例如：网络安全 / 工作手册')
        self.course.setFixedWidth(156)
        self.course.setFixedHeight(34)
        tb.addWidget(self.course)

        vsep = QFrame()
        vsep.setObjectName('cardDivider')
        vsep.setFixedWidth(1)
        vsep.setFixedHeight(22)
        tb.addWidget(vsep)

        self.search_box = QLineEdit()
        self.search_box.setObjectName('pillSearch')
        self.search_box.setPlaceholderText('检索知识库内容，测试语义与关键词命中片段…')
        self.search_box.setClearButtonEnabled(True)
        self.search_box.setFixedHeight(34)
        search_act = QAction(icon('search', t['muted']), '', self.search_box)
        self.search_box.addAction(search_act, QLineEdit.ActionPosition.LeadingPosition)
        self.search_box.returnPressed.connect(self.run_live_search)
        tb.addWidget(self.search_box, 1)

        self.search_btn = button('检索测试', '测试混合语义与关键词命中片段', self.run_live_search)
        self.search_btn.setFixedHeight(34)
        tb.addWidget(self.search_btn)
        self.clear_search_btn = button('清空', '返回文档概览', self.clear_live_search, obj_name='quiet')
        self.clear_search_btn.setFixedHeight(34)
        tb.addWidget(self.clear_search_btn)
        outer.addWidget(toolbar_card)

        # ---- 2-Pane Split View: Document List | Knowledge Card Inspector ----
        splitter = QSplitter(Qt.Orientation.Horizontal)

        left_card = QFrame()
        left_card.setObjectName('kbCard')
        lc_lay = QVBoxLayout(left_card)
        lc_lay.setContentsMargins(6, 6, 6, 6)
        lc_lay.setSpacing(0)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['资料', '分类', '片段', '索引'])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setStyleSheet(
            f"QTableWidget {{background:transparent;border:0;}} "
            f"QTableWidget::item {{padding:8px 10px;border:0;border-bottom:1px solid {t['line_subtle']};}} "
            f"QTableWidget::item:hover {{background:{t['soft']};}} "
            f"QTableWidget::item:selected {{background:{t['soft']};color:{t['text']};font-weight:600;}}"
        )
        self.table.itemSelectionChanged.connect(self.show_selected_preview)
        lc_lay.addWidget(self.table)
        splitter.addWidget(left_card)

        right_card = QFrame()
        right_card.setObjectName('kbCard')
        rp_lay = QVBoxLayout(right_card)
        rp_lay.setContentsMargins(16, 12, 16, 12)
        rp_lay.setSpacing(8)

        rp_hdr = QHBoxLayout()
        rp_hdr.setSpacing(8)
        self.preview_title = QLabel('知识卡片与片段预览')
        self.preview_title.setStyleSheet('font-size:14px;font-weight:600;')
        rp_hdr.addWidget(self.preview_title, 1)
        rp_lay.addLayout(rp_hdr)

        rp_div = QFrame()
        rp_div.setObjectName('cardDivider')
        rp_div.setFixedHeight(1)
        rp_lay.addWidget(rp_div)

        self.rp_scroll = QScrollArea()
        self.rp_scroll.setWidgetResizable(True)
        self.rp_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.rp_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rp_body = QWidget()
        rp_body.setObjectName('rpBody')
        rp_body.setStyleSheet('QWidget#rpBody {background:transparent;}')
        rp_body_lay = QVBoxLayout(rp_body)
        rp_body_lay.setContentsMargins(0, 4, 6, 4)
        rp_body_lay.setSpacing(10)

        # Native rounded metadata chips, keyword tag pills & auto-summary card
        self.kb_meta_wrap = QWidget()
        self.kb_meta_wrap.setObjectName('kbMetaWrap')
        self.kb_meta_wrap.setStyleSheet('QWidget#kbMetaWrap {background:transparent;}')
        km_lay = QVBoxLayout(self.kb_meta_wrap)
        km_lay.setContentsMargins(0, 0, 0, 0)
        km_lay.setSpacing(8)

        self.chips_row = QHBoxLayout()
        self.chips_row.setContentsMargins(0, 0, 0, 0)
        self.chips_row.setSpacing(6)
        self.chips_row.addStretch()
        km_lay.addLayout(self.chips_row)

        self.kw_header = QLabel('主题关键词')
        self.kw_header.setObjectName('sectionTitle')
        km_lay.addWidget(self.kw_header)

        self.kw_rows_lay = QVBoxLayout()
        self.kw_rows_lay.setContentsMargins(0, 0, 0, 0)
        self.kw_rows_lay.setSpacing(5)
        km_lay.addLayout(self.kw_rows_lay)

        self.summary_card = QFrame()
        self.summary_card.setObjectName('summaryCallout')
        self.summary_card.setStyleSheet(
            f"QFrame#summaryCallout {{background:{t['soft']};border:1px solid {t['line_subtle']};border-radius:10px;}}"
        )
        sc_lay = QVBoxLayout(self.summary_card)
        sc_lay.setContentsMargins(12, 9, 12, 9)
        sc_lay.setSpacing(4)
        sc_lbl = QLabel('自动摘要')
        sc_lbl.setObjectName('sectionTitle')
        sc_lay.addWidget(sc_lbl)
        self.summary_text = QLabel('')
        self.summary_text.setWordWrap(True)
        self.summary_text.setStyleSheet('font-size:13px;line-height:1.55;')
        sc_lay.addWidget(self.summary_text)
        km_lay.addWidget(self.summary_card)

        self.chunks_header = QLabel('切片内容预览')
        self.chunks_header.setObjectName('sectionTitle')
        km_lay.addWidget(self.chunks_header)

        self.kb_meta_wrap.hide()
        rp_body_lay.addWidget(self.kb_meta_wrap)

        self.preview = QTextBrowser()
        self.preview.setOpenLinks(False)
        self.preview.setFrameShape(QFrame.Shape.NoFrame)
        self.preview.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.preview.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.preview.setStyleSheet('QTextBrowser {background:transparent;border:0;padding:0;}')
        self.preview.document().contentsChanged.connect(self._fit_preview_height)
        rp_body_lay.addWidget(self.preview)
        rp_body_lay.addStretch()
        self.rp_scroll.setWidget(rp_body)
        rp_lay.addWidget(self.rp_scroll, 1)
        splitter.addWidget(right_card)
        splitter.setSizes([470, 450])
        outer.addWidget(splitter, 1)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        self.progress.hide()
        outer.addWidget(self.progress)

        # ---- Clean Footer Bar ----
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(button('打开原件', '打开选中的资料原文件', self.open_file, obj_name='quiet', ico=icon('external', t['muted'])))
        self.rebuild_btn = button('重建索引', '重新提取所有本地资料的关键词、摘要与向量索引', self.rebuild_all, obj_name='quiet', ico=icon('refresh', t['muted']))
        row.addWidget(self.rebuild_btn)
        row.addWidget(button('移出知识库', '从本地索引移除（保留原文件）', self.remove, obj_name='dangerQuiet', ico=icon('trash', t['danger'])))
        row.addStretch()

        self.status = QLabel('支持拖入文件或粘贴笔记导入')
        self.status.setWordWrap(False)
        self.status.setObjectName('muted')
        row.addWidget(self.status)

        self.cancel_button = button('停止导入', '安全停止当前导入任务', self.cancel)
        self.cancel_button.setEnabled(False)
        self.cancel_button.hide()
        row.addWidget(self.cancel_button)

        done_btn = button('完成', '关闭知识库窗口', self.close, obj_name='primary')
        done_btn.setFixedHeight(36)
        row.addWidget(done_btn)
        outer.addLayout(row)
        self.refresh()

    def _fit_preview_height(self):
        w = max(220, self.rp_scroll.viewport().width() - 12)
        self.preview.document().setTextWidth(w)
        h = int(self.preview.document().size().height() + 12)
        self.preview.setFixedHeight(max(120, h))

    def refresh(self):
        self.docs = self.library.documents()
        total_chunks = sum(d.get('chunks', 0) for d in self.docs)
        self.stats_badge.setText(f'{len(self.docs)} 份资料 · {total_chunks} 片段' if self.docs else '暂无资料')
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.docs))
        for row, doc in enumerate(self.docs):
            vec_cnt = doc.get('embedded_chunks') or 0
            idx_state = '语义+词' if vec_cnt else '关键词'
            vals = (doc['name'], doc['course'], str(doc.get('chunks', 0)), idx_state)
            for col, value in enumerate(vals):
                item = QTableWidgetItem(value)
                if col == 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                elif col == 3:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)
        if self.docs and self.table.currentRow() < 0:
            self.table.selectRow(0)
        self.table.blockSignals(False)
        self.show_selected_preview()

    def _clear_layout_items(self, lay):
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_layout_items(item.layout())

    def show_selected_preview(self):
        t = palette(self.theme_key)
        doc = self.selected()
        if not doc:
            self.kb_meta_wrap.hide()
            self.preview_title.setText('知识卡片与片段预览')
            self.preview.setHtml(
                f"<div style='padding:28px 12px;color:{t['muted']};font-size:13.5px;line-height:1.7;'>"
                f"在左侧选择一份资料，即可查看系统预先提取的<b>主题关键词</b>、<b>自动摘要</b>与<b>切片内容</b>。<br><br>"
                f"你也可以直接把 PDF / Word / PPT / Markdown 文件拖入当前窗口进行导入。</div>"
            )
            return

        self.preview_title.setText(doc['name'])
        chars = doc.get('char_count') or 0
        vec_cnt = doc.get('embedded_chunks') or 0
        idx_lbl = '语义 + 关键词' if vec_cnt else '仅关键词'
        kw_raw = (doc.get('keywords') or '').strip()
        kw_list = [k.strip() for k in kw_raw.replace(',', '、').split('、') if k.strip()] if kw_raw else []
        summary = (doc.get('summary') or '（暂无摘要）').strip()
        chunks = self.library.document_chunks(doc['id'], limit=10)

        # Populate real Qt rounded stat chips
        self._clear_layout_items(self.chips_row)
        for chip_txt in (f"分类：{doc['course']}", f"字数：{chars:,}", f"切片：{doc.get('chunks', 0)}", idx_lbl):
            chip = QLabel(chip_txt)
            chip.setObjectName('statPill')
            self.chips_row.addWidget(chip)
        self.chips_row.addStretch()

        # Populate wrapped native rounded keyword tag pills
        self._clear_layout_items(self.kw_rows_lay)
        if kw_list:
            self.kw_header.show()
            cur_row = QHBoxLayout()
            cur_row.setContentsMargins(0, 0, 0, 0)
            cur_row.setSpacing(6)
            cur_w = 0
            for k in kw_list[:12]:
                est_w = len(k) * 11 + 22
                if cur_w > 0 and cur_w + est_w > 390:
                    cur_row.addStretch()
                    self.kw_rows_lay.addLayout(cur_row)
                    cur_row = QHBoxLayout()
                    cur_row.setContentsMargins(0, 0, 0, 0)
                    cur_row.setSpacing(6)
                    cur_w = 0
                pill = QLabel(k)
                pill.setObjectName('tracePill')
                cur_row.addWidget(pill)
                cur_w += est_w + 6
            cur_row.addStretch()
            self.kw_rows_lay.addLayout(cur_row)
        else:
            self.kw_header.hide()

        self.summary_text.setText(summary)
        self.kb_meta_wrap.show()

        parts = []
        for ch in chunks:
            loc = str(ch['location'])
            loc_lbl = f'第 {loc} 页 / 幻灯片' if loc.isdigit() else loc
            parts.append(
                f"<div style='padding:10px 2px;border-bottom:1px solid {t['line_subtle']};'>"
                f"<div style='font-size:12px;font-weight:600;color:{t['text2']};margin-bottom:4px;'>{html.escape(loc_lbl)}</div>"
                f"<div style='font-size:13px;line-height:1.6;color:{t['text']};'>{html.escape(ch['text'][:420])}</div>"
                f"</div>"
            )
        self.preview.setHtml(''.join(parts))

    def run_live_search(self):
        q = self.search_box.text().strip()
        if not q:
            self.show_selected_preview()
            return
        if self.worker and self.worker.isRunning():
            return
        settings = self.settings.copy()
        self.kb_meta_wrap.hide()
        self.preview_title.setText(f'检索结果 · “{q[:24]}”')
        self.status.setText('正在检验知识库检索…')

        def task(_):
            return self.library.search(q, Ollama(settings), '全部课程', limit=6)

        self.worker = Worker(task, self)
        self.worker.result.connect(lambda res: self._show_search_results(q, res))
        self.worker.failed.connect(lambda err: self.status.setText('检索失败：' + err))
        self.worker.finished.connect(self.idle)
        self.worker.start()

    def _show_search_results(self, q, res):
        t = palette(self.theme_key)
        self.kb_meta_wrap.hide()
        hits, warn = res
        if not hits:
            self.preview.setHtml(
                f"<div style='padding:24px 8px;color:{t['muted']};font-size:13.5px;'>"
                f"未在本地知识库中找到与“{html.escape(q)}”匹配的内容。</div>"
            )
            self.status.setText(warn or '未命中相关片段。')
            return
        parts = []
        for i, h in enumerate(hits, 1):
            loc = str(h['location'])
            loc_lbl = f'第 {loc} 页 / 幻灯片' if loc.isdigit() else loc
            parts.append(
                f"<div style='padding:10px 2px;border-bottom:1px solid {t['line_subtle']};'>"
                f"<div style='margin-bottom:5px;'>"
                f"<b style='font-size:12.5px;color:{t['text2']};'>#{i}</b> "
                f"<b style='font-size:13px;color:{t['text']};'>{html.escape(h['name'])} · {html.escape(loc_lbl)}</b> "
                f"<span style='color:{t['muted']};font-size:12px;'>(相关度 {h['confidence']:.2f})</span></div>"
                f"<div style='font-size:13px;line-height:1.6;color:{t['text']};'>{html.escape(h['text'][:500])}</div>"
                f"</div>"
            )
        self.preview.setHtml(''.join(parts))
        self.status.setText(f'命中 {len(hits)} 条相关片段。' + (f'（{warn}）' if warn else ''))

    def clear_live_search(self):
        self.search_box.clear()
        self.show_selected_preview()

    def create_note(self):
        if self.worker and self.worker.isRunning():
            return
        dlg = NoteDialog(self.course.text().strip() or '默认资料', self.theme_key, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        title = dlg.title_edit.text().strip() or '快速笔记'
        course = dlg.course_edit.text().strip() or '默认资料'
        content = dlg.body_edit.toPlainText().strip()
        settings = self.settings.copy()

        def task(worker):
            return [
                self.library.add_note(
                    title,
                    content,
                    course,
                    Ollama(settings),
                    lambda text: worker.status.emit(text),
                    worker.cancel,
                )
            ]

        self._run_import_worker(task)

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, '选择资料', '', '资料 (*.pdf *.pptx *.docx *.txt *.md *.png *.jpg *.jpeg)')
        if paths:
            self.import_paths(paths)

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, '选择资料文件夹')
        if folder:
            self.import_paths([str(p) for p in Path(folder).rglob('*') if p.is_file() and p.suffix.lower() in SUPPORTED])

    def import_paths(self, paths):
        if self.worker and self.worker.isRunning():
            return
        if not paths:
            self.status.setText('文件夹中没有支持的资料格式。')
            return
        course = self.course.text().strip() or '默认资料'
        settings = self.settings.copy()

        def task(worker):
            results = []
            ol = Ollama(settings)
            try:
                for i, path in enumerate(paths):
                    if worker.cancel.is_set():
                        raise Cancelled()
                    worker.status.emit(f'[{i + 1}/{len(paths)}] ' + Path(path).name)
                    try:
                        results.append(
                            self.library.import_file(
                                path,
                                course,
                                ol,
                                lambda text: worker.status.emit(text),
                                worker.cancel,
                                unload=False,
                            )
                        )
                    except Cancelled:
                        raise
                    except Exception as exc:
                        results.append({'name': Path(path).name, 'error': str(exc)})
            finally:
                ol.unload_embed()
            return results

        self._run_import_worker(task)

    def _run_import_worker(self, task):
        self.worker = Worker(task, self)
        self.worker.status.connect(self.status.setText)
        self.worker.result.connect(self.imported)
        self.worker.failed.connect(self.status.setText)
        self.worker.finished.connect(self.idle)
        self.add.setEnabled(False)
        self.folder.setEnabled(False)
        self.note_btn.setEnabled(False)
        if hasattr(self, 'rebuild_btn'):
            self.rebuild_btn.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.cancel_button.show()
        self.progress.show()
        self.worker.start()

    def imported(self, results):
        successes = sum('error' not in r for r in results)
        details = [r['name'] + '：' + (r.get('error') or f"已索引 {r.get('chunks', 0)} 段") for r in results]
        self.status.setText(f'已完成索引 {successes}/{len(results)} 份资料。')
        self.refresh()
        if any(r.get('error') or r.get('warning') for r in results):
            QMessageBox.information(self, '知识库导入结果', '\n'.join(details))

    def idle(self):
        self.progress.hide()
        self.add.setEnabled(True)
        self.folder.setEnabled(True)
        self.note_btn.setEnabled(True)
        if hasattr(self, 'rebuild_btn'):
            self.rebuild_btn.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.cancel_button.hide()
        if not self.search_box.text().strip():
            self.refresh()

    def cancel(self):
        if self.worker:
            self.worker.cancel.set()
            self.status.setText('正在停止…')

    def selected(self):
        row = self.table.currentRow()
        return self.docs[row] if 0 <= row < len(self.docs) else None

    def open_file(self):
        doc = self.selected()
        if doc:
            QDesktopServices.openUrl(QUrl.fromLocalFile(doc['path']))

    def remove(self):
        if self.worker and self.worker.isRunning():
            return
        doc = self.selected()
        if doc:
            self.library.remove(doc['id'])
            self.refresh()

    def rebuild_all(self):
        if self.worker and self.worker.isRunning():
            return
        docs = [d for d in self.library.documents() if d.get('path') and Path(d['path']).is_file()]
        if not docs:
            self.status.setText('没有可重建索引的本地原文件。')
            return
        settings = self.settings.copy()

        def task(worker):
            results = []
            ol = Ollama(settings)
            try:
                for i, d in enumerate(docs):
                    if worker.cancel.is_set():
                        raise Cancelled()
                    worker.status.emit(f'重建索引 [{i + 1}/{len(docs)}] ' + d['name'])
                    try:
                        results.append(
                            self.library.import_file(
                                d['path'],
                                d['course'],
                                ol,
                                lambda text: worker.status.emit(text),
                                worker.cancel,
                                unload=False,
                            )
                        )
                    except Cancelled:
                        raise
                    except Exception as exc:
                        results.append({'name': d['name'], 'error': str(exc)})
            finally:
                ol.unload_embed()
            return results

        self._run_import_worker(task)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = []
        for u in event.mimeData().urls():
            p = Path(u.toLocalFile())
            if p.is_dir():
                paths.extend(str(f) for f in p.rglob('*') if f.is_file() and f.suffix.lower() in SUPPORTED)
            elif p.is_file() and p.suffix.lower() in SUPPORTED:
                paths.append(str(p))
        if paths:
            self.import_paths(paths)
            event.acceptProposedAction()

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.cancel()
            event.ignore()
            return
        event.accept()


class DetailsDialog(QDialog):
    def __init__(self, result, parent=None):
        super().__init__(parent)
        self.setObjectName('libraryRoot')
        self.setWindowTitle(APP_NAME + ' · 参考资料')
        self.resize(860, 660)
        self.result = result
        theme_key = QApplication.instance().property('uiTheme') or 'cloud'
        t = palette(theme_key)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 18)
        outer.setSpacing(12)
        heading = QLabel('完整答案与溯源')
        heading.setStyleSheet('font-size:20px;font-weight:600;')
        outer.addWidget(heading)
        text = QTextBrowser()
        text.setOpenLinks(False)
        text.setMarkdown(result.get('answer') or '暂时没有答案。')
        outer.addWidget(text, 1)
        stats = result.get('stats', {})
        parts = []
        if stats.get('pipeline_seconds') is not None:
            parts.append(f'总耗时 {stats["pipeline_seconds"]} 秒')
        metrics = QLabel(' · '.join(parts))
        metrics.setObjectName('muted')
        outer.addWidget(metrics)
        for _ in result.get('warnings', []):
            note = QLabel('请核对本次回答的题目与参考资料。')
            note.setWordWrap(True)
            note.setObjectName('muted')
            outer.addWidget(note)

        refs = result.get('references', [])
        traces = result.get('traces', [])
        if traces:
            trace_lines = []
            for tr in traces:
                tname = tr.get('tool', '')
                q = tr.get('query', '')
                hits = tr.get('hits', 0)
                if tname == 'preload_knowledge':
                    trace_lines.append(f'• 自动命中本地预建索引「{q}」→ {hits} 条')
                elif tname == 'search_knowledge':
                    trace_lines.append(f'• 检索本地知识库「{q}」→ 命中 {hits} 条')
                elif tname == 'read_document_context':
                    trace_lines.append(f'• 精读本地资料 {q} 上下文（{hits} 段）')
                elif tname == 'list_knowledge':
                    trace_lines.append(f'• 查看本地资料目录（{hits} 份）')
                elif tname == 'search_web':
                    trace_lines.append(f'• 本地未命中，联网检索「{q}」→ 找到 {hits} 条')
                elif tname == 'calculate':
                    trace_lines.append(f'• 精确计算 {q}')
                elif tname == 'run_python':
                    trace_lines.append(f'• 沙箱程序验算：{q}')
            if trace_lines:
                trace_box = QLabel('模型检索与工具轨迹：\n' + '\n'.join(trace_lines))
                trace_box.setWordWrap(True)
                trace_box.setObjectName('muted')
                outer.addWidget(trace_box)

        if refs:
            sources = QTextBrowser()
            sources.setMaximumHeight(170)
            sources.setOpenLinks(False)
            sources.setHtml(
                '<b>参考来源</b><br>'
                + ''.join(f'<a style="color:{t["accent"]};" href="source:{i}">{html.escape(r["title"])}</a><br>' for i, r in enumerate(refs))
            )
            sources.anchorClicked.connect(lambda url: self.open_source(url, refs))
            outer.addWidget(sources)

        row = QHBoxLayout()
        row.addWidget(button('复制答案', '把完整答案复制到剪贴板', lambda: QApplication.clipboard().setText(result.get('answer', ''))))
        row.addWidget(button('查看题目转写', '查看截图识别的文字', self.show_question))
        row.addStretch()
        row.addWidget(button('关闭', '返回', self.close, obj_name='primary'))
        outer.addLayout(row)

    def show_question(self):
        d = QDialog(self)
        d.setWindowTitle('图片中的文字')
        d.resize(700, 440)
        layout = QVBoxLayout(d)
        t = QTextBrowser()
        t.setPlainText(self.result.get('question', '') + '\n\n' + self.result.get('recognized', ''))
        layout.addWidget(t)
        d.exec()

    def open_source(self, url, refs):
        try:
            item = refs[int(url.path())]
        except (ValueError, IndexError):
            return
        d = QDialog(self)
        d.setWindowTitle(item['title'])
        d.resize(850, 650)
        layout = QVBoxLayout(d)
        if item.get('kind') == 'web':
            url_str = item.get('url', '')
            info = QLabel(url_str)
            info.setObjectName('muted')
            info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(info)
            t = QTextBrowser()
            t.setPlainText(item.get('text', ''))
            layout.addWidget(t, 1)
            if url_str:
                layout.addWidget(button('在浏览器中打开网页', '用系统默认浏览器打开该网页', lambda: QDesktopServices.openUrl(QUrl(url_str))))
            d.exec()
            return
        path = Path(item['path'])
        location = item.get('location', '')
        if path.suffix.lower() == '.pdf' and location.isdigit():
            try:
                import pymupdf
                with pymupdf.open(path) as doc:
                    page = doc[int(location) - 1]
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(1.2, 1.2))
                    image = QPixmap()
                    image.loadFromData(pix.tobytes('png'))
                    label = QLabel()
                    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    label.setPixmap(image.scaled(790, 420, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                    layout.addWidget(label)
            except Exception:
                pass
        t = QTextBrowser()
        t.setPlainText(item.get('text', ''))
        layout.addWidget(t, 1)
        layout.addWidget(button('打开原件', '使用默认程序打开原件', lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))))
        d.exec()
