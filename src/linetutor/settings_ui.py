"""Apple/Google-grade 2-column Preferences Studio: theme preview cards, right-aligned switches, ModernComboBox, and live slider badges."""
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QStackedWidget, QWidget,
    QSlider, QLabel, QPushButton, QButtonGroup, QScrollArea, QFrame,
    QApplication, QLineEdit,
)
from .settings import DEFAULTS
from .library import Library
from .transport import Ollama
from .cloud import CLOUD_PRESETS, CloudClient
from .secrets import get_cloud_api_key, set_cloud_api_key
from .updater import check_for_updates
from .design import APP_NAME, VERSION, THEMES, palette, polish_caption, icon, brand_icon, stylesheet, soft_shadow
from .widgets import Switch, ModernComboBox, ThemeCard, Worker


def _make_card(parent=None):
    card = QFrame(parent)
    card.setObjectName('settingsCard')
    lay = QVBoxLayout(card)
    lay.setContentsMargins(18, 4, 18, 4)
    lay.setSpacing(0)
    return card, lay


def _add_card_row(card_layout, title, control, subtitle=None, divider=True):
    if divider and card_layout.count() > 0:
        line = QFrame()
        line.setObjectName('cardDivider')
        line.setFixedHeight(1)
        card_layout.addWidget(line)
    row_w = QWidget()
    row_w.setObjectName('cardRow')
    row_w.setStyleSheet('QWidget#cardRow {background:transparent;}')
    rl = QHBoxLayout(row_w)
    rl.setContentsMargins(0, 12, 0, 12)
    rl.setSpacing(16)
    if title:
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(2)
        t_lbl = QLabel(title)
        t_lbl.setStyleSheet('font-size:13.5px;font-weight:500;')
        left.addWidget(t_lbl)
        if subtitle:
            s_lbl = QLabel(subtitle)
            s_lbl.setObjectName('muted')
            s_lbl.setWordWrap(True)
            left.addWidget(s_lbl)
        rl.addLayout(left, 1)
        rl.addWidget(control, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    else:
        rl.addWidget(control, 1)
    card_layout.addWidget(row_w)


def _page_header(title, subtitle):
    wrap = QWidget()
    wrap.setObjectName('pageHdr')
    wrap.setStyleSheet('QWidget#pageHdr {background:transparent;}')
    lay = QVBoxLayout(wrap)
    lay.setContentsMargins(2, 0, 0, 4)
    lay.setSpacing(3)
    h = QLabel(title)
    h.setStyleSheet('font-size:19px;font-weight:600;')
    lay.addWidget(h)
    sub = QLabel(subtitle)
    sub.setObjectName('muted')
    sub.setWordWrap(True)
    lay.addWidget(sub)
    return wrap


class SettingsDialog(QDialog):
    applied = Signal(dict)
    updateRequested = Signal(object)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings.copy()
        self._cards = []
        self._bg_workers = []
        self._found_update = None
        self.setObjectName('settingsRoot')
        self.setWindowTitle(APP_NAME + ' · 偏好设置')
        self.resize(790, 620)
        self.setMinimumSize(620, 500)

        app_inst = QApplication.instance()
        if app_inst is not None and not app_inst.property('uiTheme'):
            app_inst.setProperty('uiTheme', self.settings['theme'])

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Left Navigation Rail ----
        self.nav_rail = QWidget()
        self.nav_rail.setObjectName('sidebar')
        self.nav_rail.setFixedWidth(196)
        nav_lay = QVBoxLayout(self.nav_rail)
        nav_lay.setContentsMargins(14, 22, 14, 16)
        nav_lay.setSpacing(4)

        head = QLabel('偏好设置')
        head.setStyleSheet('font-size:18px;font-weight:600;padding:0 8px 12px 8px;')
        nav_lay.addWidget(head)

        self.nav_group = QButtonGroup(self)
        self.nav_buttons = []
        self._nav_specs = [
            ('外观与浮条', 'palette'),
            ('模型与回答', 'cpu'),
            ('知识库与联网', 'database'),
            ('快捷键与关于', 'keyboard'),
        ]
        for idx, (label, ico_name) in enumerate(self._nav_specs):
            btn = QPushButton('  ' + label)
            btn.setObjectName('nav')
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.setFixedHeight(38)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked, i=idx: self._switch_page(i))
            self.nav_group.addButton(btn, idx)
            self.nav_buttons.append(btn)
            nav_lay.addWidget(btn)
        nav_lay.addStretch()

        saved = QLabel('✓  所有更改实时生效')
        saved.setObjectName('muted')
        saved.setStyleSheet('padding:4px 8px;')
        nav_lay.addWidget(saved)
        root.addWidget(self.nav_rail)

        # ---- Right Content Area ----
        right = QWidget()
        right.setObjectName('settingsRight')
        right.setStyleSheet('QWidget#settingsRight {background:transparent;}')
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)

        self.pages = QStackedWidget()
        right_lay.addWidget(self.pages, 1)

        # Page 0: Appearance & Floating Bar
        p0 = QWidget()
        p0l = QVBoxLayout(p0)
        p0l.setContentsMargins(26, 22, 26, 18)
        p0l.setSpacing(14)
        p0l.addWidget(_page_header('外观与浮条', '选择界面视觉主题，并调整迷你浮条与窗口关闭行为。'))

        sec0 = QLabel('配色主题')
        sec0.setObjectName('sectionTitle')
        p0l.addWidget(sec0)

        themes = QHBoxLayout()
        themes.setSpacing(10)
        self.theme_group = QButtonGroup(self)
        self.theme_buttons = {}
        for key in THEMES:
            card_btn = ThemeCard(key)
            card_btn.setChecked(key == settings['theme'])
            card_btn.clicked.connect(lambda checked, k=key: self.choose_theme(k))
            self.theme_group.addButton(card_btn)
            self.theme_buttons[key] = card_btn
            themes.addWidget(card_btn, 1)
        p0l.addLayout(themes)

        sec_bar = QLabel('浮条表现')
        sec_bar.setObjectName('sectionTitle')
        p0l.addWidget(sec_bar)

        card_bar, cb = _make_card()
        self._cards.append(card_bar)
        self.adaptive = Switch('')
        self.adaptive.setChecked(bool(settings.get('adaptive_bg', True)))
        _add_card_row(cb, '自动融合背景色', self.adaptive, '浮条自动采样下方窗口颜色，融入桌面环境', divider=False)

        self.hover = Switch('')
        self.hover.setChecked(settings['hover_controls'])
        _add_card_row(cb, '鼠标移开后自动隐去按钮', self.hover, '保持单行阅读区简洁，悬停时再显现控制按钮')

        self.compact_lines = ModernComboBox()
        self.compact_lines.setMinimumWidth(168)
        self.compact_lines.addItem('单行（极简）', 1)
        self.compact_lines.addItem('双行（多看一点）', 2)
        self.compact_lines.setCurrentIndex(1 if settings.get('compact_lines', 1) >= 2 else 0)
        _add_card_row(cb, '浮条默认行数', self.compact_lines, '也可拖拉浮条上下边缘自由增减行数')

        self.fontsize = self.slider(12, 28, settings['font_size'])
        fs_wrap, self.fontsize_val = self._slider_with_badge(self.fontsize, lambda v: f'{v} px')
        _add_card_row(cb, '阅读字号', fs_wrap)

        self.opacity = self.slider(45, 100, round(settings['opacity'] * 100))
        op_wrap, self.opacity_val = self._slider_with_badge(self.opacity, lambda v: f'{v}%')
        _add_card_row(cb, '浮条整体不透明度', op_wrap)
        p0l.addWidget(card_bar)

        sec_win = QLabel('窗口与内存控制')
        sec_win.setObjectName('sectionTitle')
        p0l.addWidget(sec_win)

        card_win, cw = _make_card()
        self._cards.append(card_win)
        self.close_to_tray = Switch('')
        self.close_to_tray.setChecked(bool(settings.get('close_to_tray', False)))
        _add_card_row(
            cw,
            '关闭主窗口时最小化到托盘',
            self.close_to_tray,
            '关闭此项时，点击窗口右上角 × 将彻底退出并立即释放全部内存与显存',
            divider=False,
        )
        p0l.addWidget(card_win)

        reset = QPushButton('恢复默认外观')
        reset.setObjectName('quiet')
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.clicked.connect(self.reset_appearance)
        p0l.addWidget(reset, 0, Qt.AlignmentFlag.AlignLeft)
        p0l.addStretch()
        self.pages.addWidget(self.scroll_page(p0))

        # Page 1: Model & Answer
        p1 = QWidget()
        p1l = QVBoxLayout(p1)
        p1l.setContentsMargins(26, 22, 26, 18)
        p1l.setSpacing(14)
        p1l.addWidget(_page_header('模型与回答', '配置本机离线推理模型、默认回答语言与对话记忆。'))

        card_m, cm = _make_card()
        self._cards.append(card_m)
        self.backend_combo = ModernComboBox()
        self.backend_combo.setMinimumWidth(210)
        cur_url = str(settings.get('ollama_url', DEFAULTS['ollama_url'])).rstrip('/')
        backend_choices = [
            ('内置离线引擎（默认）', 'http://127.0.0.1:11434'),
            ('本机兼容网关 (127.0.0.1:8080)', 'http://127.0.0.1:8080/v1'),
        ]
        for label, url in backend_choices:
            self.backend_combo.addItem(label, url)
        b_idx = self.backend_combo.findData(cur_url)
        if b_idx < 0:
            self.backend_combo.addItem(f'自定义本机 ({cur_url})', cur_url)
            b_idx = self.backend_combo.count() - 1
        self.backend_combo.setCurrentIndex(max(0, b_idx))
        _add_card_row(cm, '推理服务', self.backend_combo, '默认使用内置离线引擎，也可切换至本机兼容网关进行模型对比', divider=False)

        self.model_combo = ModernComboBox()
        self.model_combo.setMinimumWidth(210)
        self._populate_models(cur_url, settings.get('model', DEFAULTS['model']))
        self.backend_combo.currentIndexChanged.connect(self._on_backend_changed)
        _add_card_row(cm, '当前本地模型', self.model_combo, '已安装在本地的离线推理模型')

        self.answer_lang = ModernComboBox()
        self.answer_lang.setMinimumWidth(175)
        for label, value in [('跟随提问语言', 'auto'), ('纯英文 (English)', 'en'), ('简体中文', 'zh')]:
            self.answer_lang.addItem(label, value)
        self.answer_lang.setCurrentIndex(max(0, self.answer_lang.findData(settings.get('answer_language', 'auto'))))
        _add_card_row(cm, '回答语言', self.answer_lang, '导入中文资料时也能强制输出纯英文或中文回答')

        self.memory_span = ModernComboBox()
        self.memory_span.setMinimumWidth(175)
        for label, value in [('轻量（省显存）', 8192), ('均衡（推荐）', 16384), ('超长记忆', 32768)]:
            self.memory_span.addItem(label, value)
        self.memory_span.setCurrentIndex(
            min(range(3), key=lambda i: abs(self.memory_span.itemData(i) - settings.get('context', 16384)))
        )
        _add_card_row(cm, '对话记忆容量', self.memory_span, '更大容量适合连续长文档探讨，会略微增加显存占用')

        self.unload_vram_btn = QPushButton('立即释放显存')
        self.unload_vram_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.unload_vram_btn.clicked.connect(self._unload_vram_clicked)
        _add_card_row(cm, '显存管理', self.unload_vram_btn, '主动卸载当前驻留模型以立即释放显存')
        p1l.addWidget(card_m)

        sec_exp = QLabel('对话体验')
        sec_exp.setObjectName('sectionTitle')
        p1l.addWidget(sec_exp)

        card_ex, ce = _make_card()
        self._cards.append(card_ex)
        self.save_history = Switch('')
        self.save_history.setChecked(bool(settings.get('save_sessions', True)))
        _add_card_row(ce, '在本机保存历史对话', self.save_history, '关闭后即进入无痕模式，退出后不保留会话记录', divider=False)

        self.prewarm = Switch('')
        self.prewarm.setChecked(settings['prewarm'])
        _add_card_row(ce, '启动时提前预热模型', self.prewarm, '打开软件后自动加载到显存，减少首句等待时间')

        self.confidence = Switch('')
        self.confidence.setChecked(settings['show_confidence'])
        _add_card_row(ce, '练习模式显示答案把握', self.confidence, '在选择或填空练习结果底部附带可信度提示')

        self.edge = ModernComboBox()
        self.edge.setMinimumWidth(165)
        for size, label in ((1024, '速度优先'), (1536, '均衡（推荐）'), (2048, '小字更清晰')):
            self.edge.addItem(label, size)
        self.edge.setCurrentIndex(max(0, self.edge.findData(settings['image_edge'])))
        _add_card_row(ce, '截图清晰度', self.edge, '处理截图与公式时自动调整分辨率上限')
        p1l.addWidget(card_ex)

        sec_cloud = QLabel('云端难题加速（可选）')
        sec_cloud.setObjectName('sectionTitle')
        p1l.addWidget(sec_cloud)

        card_cl, ccl = _make_card()
        self._cards.append(card_cl)
        self.cloud_enabled = Switch('')
        self.cloud_enabled.setChecked(bool(settings.get('cloud_enabled', False)))
        _add_card_row(ccl, '启用云端难题加速', self.cloud_enabled, '日常查资料用本机，遇到复杂计算或未覆盖难题自动交由云端处理', divider=False)

        self.cloud_provider = ModernComboBox()
        self.cloud_provider.setMinimumWidth(210)
        for pkey in ('deepseek', 'gemini', 'custom'):
            self.cloud_provider.addItem(CLOUD_PRESETS[pkey]['label'], pkey)
        cur_prov = settings.get('cloud_provider', 'deepseek')
        self.cloud_provider.setCurrentIndex(max(0, self.cloud_provider.findData(cur_prov)))
        _add_card_row(ccl, '服务商预设', self.cloud_provider, '支持 DeepSeek 官方、Google Gemini 与兼容服务')

        self.cloud_url_edit = QLineEdit()
        self.cloud_url_edit.setMinimumWidth(260)
        self.cloud_url_edit.setPlaceholderText('https://api.deepseek.com/v1')
        self.cloud_url_edit.setText(settings.get('cloud_base_url', CLOUD_PRESETS.get(cur_prov, {}).get('base_url', '')))
        _add_card_row(ccl, '服务地址', self.cloud_url_edit, '请填写加密访问地址')

        model_wrap = QWidget()
        model_wrap.setStyleSheet('background:transparent;')
        mw_lay = QHBoxLayout(model_wrap)
        mw_lay.setContentsMargins(0, 0, 0, 0)
        mw_lay.setSpacing(6)
        self.cloud_model_preset = ModernComboBox()
        self.cloud_model_preset.setMinimumWidth(145)
        self.cloud_model_edit = QLineEdit()
        self.cloud_model_edit.setMinimumWidth(160)
        self.cloud_model_edit.setPlaceholderText('deepseek-flash / gemini-4-hydrogen')
        self.cloud_model_edit.setText(settings.get('cloud_model', DEFAULTS['cloud_model']))
        mw_lay.addWidget(self.cloud_model_preset)
        mw_lay.addWidget(self.cloud_model_edit)
        self._sync_cloud_model_choices(cur_prov, settings.get('cloud_model', DEFAULTS['cloud_model']))
        _add_card_row(ccl, '云端模型', model_wrap, '可从推荐档位选取或直接修改名称')

        self.cloud_key_edit = QLineEdit()
        self.cloud_key_edit.setMinimumWidth(260)
        self.cloud_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.cloud_key_edit.setPlaceholderText('仅保存于本机隔离凭据文件')
        self.cloud_key_edit.setText(get_cloud_api_key(cur_prov))
        _add_card_row(ccl, '访问密钥', self.cloud_key_edit, '不会写入普通设置或安装包')

        self.cloud_think_level = ModernComboBox()
        self.cloud_think_level.setMinimumWidth(185)
        for lbl, val in [('轻度 (low)', 'low'), ('中度（推荐）', 'medium'), ('深度 (high)', 'high'), ('极深 (xhigh)', 'xhigh')]:
            self.cloud_think_level.addItem(lbl, val)
        self.cloud_think_level.setCurrentIndex(max(0, self.cloud_think_level.findData(settings.get('cloud_thinking_level', 'medium'))))
        _add_card_row(ccl, '云端思考深度', self.cloud_think_level, '中度兼顾速度与准确率')

        self.cloud_route_calc = Switch('')
        self.cloud_route_calc.setChecked(bool(settings.get('cloud_route_calc', True)))
        _add_card_row(ccl, '计算与推导题自动交由云端', self.cloud_route_calc, '检测到方程、矩阵、编码解码或代码排错时优先启用')

        self.cloud_route_miss = Switch('')
        self.cloud_route_miss.setChecked(bool(settings.get('cloud_route_miss', True)))
        _add_card_row(ccl, '知识库未覆盖难题自动交由云端', self.cloud_route_miss, '本机资料查不到时由云端综合回答')

        self.cloud_include_kb = Switch('')
        self.cloud_include_kb.setChecked(bool(settings.get('cloud_include_kb', True)))
        _add_card_row(ccl, '允许附带命中的课件片段', self.cloud_include_kb, '遇到需要套用课件公式的计算题时一并参考')

        test_wrap = QWidget()
        test_wrap.setStyleSheet('background:transparent;')
        tw_lay = QHBoxLayout(test_wrap)
        tw_lay.setContentsMargins(0, 0, 0, 0)
        tw_lay.setSpacing(10)
        self.cloud_test_status = QLabel('未测试')
        self.cloud_test_status.setObjectName('muted')
        self.cloud_test_btn = QPushButton('测试连接')
        self.cloud_test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cloud_test_btn.clicked.connect(self._test_cloud_clicked)
        tw_lay.addWidget(self.cloud_test_status)
        tw_lay.addWidget(self.cloud_test_btn)
        _add_card_row(ccl, '连接状态', test_wrap)
        p1l.addWidget(card_cl)
        p1l.addStretch()
        self.pages.addWidget(self.scroll_page(p1))

        # Page 2: Knowledge Base & Web
        p2 = QWidget()
        p2l = QVBoxLayout(p2)
        p2l.setContentsMargins(26, 22, 26, 18)
        p2l.setSpacing(14)
        p2l.addWidget(_page_header('知识库与联网', '管理本地离线文档索引，以及回答时的检索与引用策略。'))

        try:
            doc_count = len(Library().documents())
        except Exception:
            doc_count = 0
        card_kb_entry, cke = _make_card()
        self._cards.append(card_kb_entry)
        open_kb = QPushButton('管理资料')
        open_kb.setObjectName('primary')
        open_kb.setCursor(Qt.CursorShape.PointingHandCursor)
        open_kb.clicked.connect(self.open_library)

        kb_row_w = QWidget()
        kb_row_w.setObjectName('cardRow')
        kb_row_w.setStyleSheet('QWidget#cardRow {background:transparent;}')
        kb_rl = QHBoxLayout(kb_row_w)
        kb_rl.setContentsMargins(0, 12, 0, 12)
        kb_rl.setSpacing(12)

        kb_icon_lbl = QLabel()
        kb_icon_lbl.setFixedSize(36, 36)
        kb_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        kb_icon_lbl.setObjectName('kbIconBadge')
        self._kb_icon_lbl = kb_icon_lbl
        kb_rl.addWidget(kb_icon_lbl)

        kb_left = QVBoxLayout()
        kb_left.setContentsMargins(0, 0, 0, 0)
        kb_left.setSpacing(2)
        self.kb_title_label = QLabel(f'本地知识库（已导入 {doc_count} 份资料）')
        self.kb_title_label.setStyleSheet('font-size:14px;font-weight:600;')
        kb_left.addWidget(self.kb_title_label)
        kb_sub = QLabel('支持拖入 PDF、Word、PPT、Markdown、TXT 与图片，预先提炼关键词与摘要')
        kb_sub.setObjectName('muted')
        kb_sub.setWordWrap(True)
        kb_left.addWidget(kb_sub)
        kb_rl.addLayout(kb_left, 1)
        kb_rl.addWidget(open_kb, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        cke.addWidget(kb_row_w)
        p2l.addWidget(card_kb_entry)

        sec_rag = QLabel('检索策略')
        sec_rag.setObjectName('sectionTitle')
        p2l.addWidget(sec_rag)

        card_rag, cr = _make_card()
        self._cards.append(card_rag)
        self.agentic = Switch('')
        self.agentic.setChecked(bool(settings.get('agentic_rag', True)))
        _add_card_row(cr, '优先由模型自主检索本地知识库', self.agentic, '自动提取关键词、检索语义并在需要时精读整页上下文', divider=False)

        self.web = Switch('')
        self.web.setChecked(bool(settings.get('web_search', True)))
        _add_card_row(cr, '本地没有相关资料时自动联网补查', self.web, '先查本地资料，确认未覆盖时再补充联网信息')

        self.strict = Switch('')
        self.strict.setChecked(settings['strict_sources'])
        _add_card_row(cr, '严格仅依据本地资料', self.strict, '找不到可靠依据时不猜测、不联网，直接告知未覆盖')

        self.ocr = Switch('')
        self.ocr.setChecked(settings['ocr_mode'] != 'off')
        _add_card_row(cr, '结合截图文字检索本地资料', self.ocr, '先识别截图里的文字，再去知识库精准定位对应章节')
        p2l.addWidget(card_rag)

        install = QPushButton('检查离线模型与运行环境')
        install.setCursor(Qt.CursorShape.PointingHandCursor)
        install.clicked.connect(self.show_installer)
        p2l.addWidget(install, 0, Qt.AlignmentFlag.AlignLeft)
        p2l.addStretch()
        self.pages.addWidget(self.scroll_page(p2))

        # Page 3: Shortcuts & About
        p3 = QWidget()
        p3l = QVBoxLayout(p3)
        p3l.setContentsMargins(26, 22, 26, 18)
        p3l.setSpacing(14)
        p3l.addWidget(_page_header('快捷键与关于', '高频全局快捷键与当前软件版本信息。'))

        card_keys, ck = _make_card()
        self._cards.append(card_keys)
        for idx, (desc, keys) in enumerate([
            ('呼出 / 收起迷你浮条', ['Ctrl', 'Alt', 'Space']),
            ('剪贴板截图或文字直接提问', ['Ctrl', 'Alt', 'V']),
            ('一键复制当前回答', ['Ctrl', 'Shift', 'C']),
            ('展开完整对话窗口', ['双击浮条答案区']),
            ('翻看长答案 / 缩放字号', ['滚轮', 'Ctrl + 滚轮']),
        ]):
            cap_row = QWidget()
            cap_row.setObjectName('capRow')
            cap_row.setStyleSheet('QWidget#capRow {background:transparent;}')
            cl = QHBoxLayout(cap_row)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(5)
            for k_str in keys:
                badge = QLabel(k_str)
                badge.setObjectName('keycap')
                cl.addWidget(badge)
            _add_card_row(ck, desc, cap_row, divider=(idx > 0))
        p3l.addWidget(card_keys)

        card_ab, ca = _make_card()
        self._cards.append(card_ab)
        ab_wrap = QWidget()
        ab_wrap.setObjectName('abWrap')
        ab_wrap.setStyleSheet('QWidget#abWrap {background:transparent;}')
        ab_row = QHBoxLayout(ab_wrap)
        ab_row.setContentsMargins(0, 10, 0, 10)
        ab_row.setSpacing(12)
        ab_icon = QLabel()
        ab_icon.setPixmap(brand_icon().pixmap(38, 38))
        ab_row.addWidget(ab_icon)
        ab_txt = QVBoxLayout()
        ab_txt.setSpacing(2)
        ab_name = QLabel(f'{APP_NAME}  v{VERSION}')
        ab_name.setStyleSheet('font-size:15px;font-weight:600;')
        ab_txt.addWidget(ab_name)
        ab_lbl = QLabel('本地优先、融于背景的桌面智能学习与工作助手。')
        ab_lbl.setObjectName('muted')
        ab_lbl.setWordWrap(True)
        ab_txt.addWidget(ab_lbl)
        ab_row.addLayout(ab_txt, 1)
        ca.addWidget(ab_wrap)
        p3l.addWidget(card_ab)

        sec_upd = QLabel('版本更新')
        sec_upd.setObjectName('sectionTitle')
        p3l.addWidget(sec_upd)

        card_upd, cu = _make_card()
        self._cards.append(card_upd)
        self.auto_check_updates = Switch('')
        self.auto_check_updates.setChecked(bool(settings.get('auto_check_updates', True)))
        _add_card_row(cu, '启动时静默检查新版本', self.auto_check_updates, '发现新版本时仅在完整主窗口顶部提示，不打扰单行浮条', divider=False)

        upd_wrap = QWidget()
        upd_wrap.setStyleSheet('background:transparent;')
        ul_lay = QHBoxLayout(upd_wrap)
        ul_lay.setContentsMargins(0, 0, 0, 0)
        ul_lay.setSpacing(8)
        self.update_status_lbl = QLabel(f'当前 v{VERSION}')
        self.update_status_lbl.setObjectName('muted')
        self.check_update_btn = QPushButton('检查更新')
        self.check_update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_update_btn.clicked.connect(self._check_update_clicked)
        self.install_update_btn = QPushButton('立即更新')
        self.install_update_btn.setObjectName('primary')
        self.install_update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.install_update_btn.hide()
        self.install_update_btn.clicked.connect(self._trigger_found_update)
        ul_lay.addWidget(self.update_status_lbl)
        ul_lay.addWidget(self.check_update_btn)
        ul_lay.addWidget(self.install_update_btn)
        _add_card_row(cu, '软件更新', upd_wrap, '与 GitHub Releases 保持同步，升级不丢失本地资料')
        p3l.addWidget(card_upd)
        p3l.addStretch()
        self.pages.addWidget(self.scroll_page(p3))

        footer_wrap = QFrame()
        footer_wrap.setObjectName('settingsFooter')
        footer = QHBoxLayout(footer_wrap)
        footer.setContentsMargins(26, 12, 26, 14)
        footer.addStretch()
        done = QPushButton('完成')
        done.setObjectName('primary')
        done.setFixedHeight(34)
        done.setCursor(Qt.CursorShape.PointingHandCursor)
        done.clicked.connect(self.accept)
        footer.addWidget(done)
        right_lay.addWidget(footer_wrap)
        root.addWidget(right, 1)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.apply)
        for w in (self.fontsize, self.opacity):
            w.valueChanged.connect(lambda: self.timer.start(100))
        for w in (
            self.adaptive, self.hover, self.close_to_tray, self.save_history,
            self.confidence, self.prewarm, self.agentic, self.web, self.strict, self.ocr,
            self.cloud_enabled, self.cloud_route_calc, self.cloud_route_miss, self.cloud_include_kb,
            self.auto_check_updates,
        ):
            w.toggled.connect(lambda: self.timer.start(100))
        for w in (self.compact_lines, self.model_combo, self.answer_lang, self.memory_span, self.edge, self.cloud_think_level):
            w.currentIndexChanged.connect(lambda: self.timer.start(100))
        self.cloud_provider.currentIndexChanged.connect(self._on_cloud_provider_changed)
        self.cloud_model_preset.currentIndexChanged.connect(self._on_cloud_model_preset_changed)
        self.cloud_url_edit.textEdited.connect(lambda: self.timer.start(250))
        self.cloud_model_edit.textEdited.connect(lambda: self.timer.start(250))
        self.cloud_key_edit.editingFinished.connect(self._save_cloud_key_and_apply)
        self._apply_card_styles()

    def _switch_page(self, idx):
        self.pages.setCurrentIndex(idx)
        self._refresh_nav_icons()

    def _refresh_nav_icons(self):
        t = palette(self.settings['theme'])
        cur = self.pages.currentIndex()
        for idx, ((_, ico_name), btn) in enumerate(zip(self._nav_specs, self.nav_buttons)):
            btn.setIcon(icon(ico_name, t['text'] if idx == cur else t['muted']))
        self._kb_icon_lbl.setPixmap(icon('book', t['text2']).pixmap(20, 20))
        self._kb_icon_lbl.setStyleSheet(
            f"QLabel#kbIconBadge {{background:{t['soft']};border:1px solid {t['line_subtle']};border-radius:10px;}}"
        )

    def _slider_with_badge(self, slider_widget, fmt_fn):
        wrap = QWidget()
        wrap.setObjectName('sliderWrap')
        wrap.setStyleSheet('QWidget#sliderWrap {background:transparent;}')
        hl = QHBoxLayout(wrap)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(10)
        slider_widget.setMinimumWidth(148)
        badge = QLabel(fmt_fn(slider_widget.value()))
        badge.setObjectName('valuePill')
        badge.setMinimumWidth(52)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        slider_widget.valueChanged.connect(lambda v, b=badge, f=fmt_fn: b.setText(f(v)))
        hl.addWidget(slider_widget)
        hl.addWidget(badge)
        return wrap, badge

    def _apply_card_styles(self):
        key = self.settings['theme']
        t = palette(key)
        self.setStyleSheet(
            stylesheet(key)
            + f"QLabel#keycap {{background:{t['soft']};color:{t['text']};border:1px solid {t['line']};"
            f"border-radius:7px;padding:3px 9px;font-size:12px;font-family:'Cascadia Mono',Consolas,'Segoe UI';}}"
        )
        self._refresh_nav_icons()
        for w in self.theme_buttons.values():
            w.update()

    @staticmethod
    def slider(low, high, value):
        w = QSlider(Qt.Orientation.Horizontal)
        w.setRange(low, high)
        w.setValue(value)
        w.setMinimumHeight(26)
        w.setCursor(Qt.CursorShape.PointingHandCursor)
        return w

    @staticmethod
    def scroll_page(widget):
        page = QScrollArea()
        page.setWidgetResizable(True)
        page.setFrameShape(QFrame.Shape.NoFrame)
        page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page.setWidget(widget)
        return page

    def choose_theme(self, key):
        self.settings['theme'] = key
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setProperty('uiTheme', key)
        self._apply_card_styles()
        polish_caption(self, key)
        self.apply()
        self.update()

    def open_library(self):
        from .library_ui import LibraryDialog
        LibraryDialog(self.settings, self).exec()
        try:
            doc_count = len(Library().documents())
            self.kb_title_label.setText(f'本地知识库（已导入 {doc_count} 份资料）')
        except Exception:
            pass

    def _populate_models(self, backend_url, preferred=None):
        fallback = 'deepseek-v4-pro-qwen3.5-9b-heretic' if str(backend_url).endswith('/v1') else DEFAULTS['model']
        models = []
        if preferred:
            models.append(preferred)
        try:
            probe = {**self.settings, 'ollama_url': backend_url}
            for m in Ollama(probe).chat_models():
                if m not in models:
                    models.append(m)
        except Exception:
            pass
        if not models:
            models.append(fallback)
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        for m in models:
            self.model_combo.addItem(m, m)
        target = preferred if preferred and preferred in models else models[0]
        self.model_combo.setCurrentIndex(max(0, self.model_combo.findData(target)))
        self.model_combo.blockSignals(False)

    def _on_backend_changed(self):
        url = self.backend_combo.currentData() or DEFAULTS['ollama_url']
        preferred = None
        if str(url).rstrip('/') == DEFAULTS['ollama_url']:
            preferred = DEFAULTS['model']
        self._populate_models(url, preferred=preferred)
        self.apply()

    def _unload_vram_clicked(self):
        self.unload_vram_btn.setText('正在释放…')
        self.unload_vram_btn.setEnabled(False)
        try:
            client = Ollama(self.values())
            client.unload_chat()
            client.unload_embed()
        except Exception:
            pass
        self.unload_vram_btn.setText('已释放显存')
        self.unload_vram_btn.setEnabled(True)
        QTimer.singleShot(1800, lambda: self.unload_vram_btn.setText('立即释放显存'))

    def values(self):
        s = self.settings.copy()
        t = palette(s['theme'])
        prov = self.cloud_provider.currentData() or s.get('cloud_provider', 'deepseek')
        s.update(
            adaptive_bg=self.adaptive.isChecked(),
            compact_lines=self.compact_lines.currentData(),
            font_size=self.fontsize.value(),
            opacity=self.opacity.value() / 100.0,
            hover_controls=self.hover.isChecked(),
            close_to_tray=self.close_to_tray.isChecked(),
            foreground=t['text'],
            background=t['surface'],
            ollama_url=self.backend_combo.currentData() or s.get('ollama_url', DEFAULTS['ollama_url']),
            model=self.model_combo.currentData() or s['model'],
            think_mode=True,
            answer_language=self.answer_lang.currentData() or 'auto',
            context=self.memory_span.currentData(),
            save_sessions=self.save_history.isChecked(),
            show_confidence=self.confidence.isChecked(),
            prewarm=self.prewarm.isChecked(),
            image_edge=self.edge.currentData(),
            agentic_rag=self.agentic.isChecked(),
            web_search=self.web.isChecked(),
            strict_sources=self.strict.isChecked(),
            ocr_mode='auto' if self.ocr.isChecked() else 'off',
            cloud_enabled=self.cloud_enabled.isChecked(),
            cloud_provider=prov,
            cloud_base_url=self.cloud_url_edit.text().strip(),
            cloud_model=self.cloud_model_edit.text().strip(),
            cloud_thinking_level=self.cloud_think_level.currentData() or 'medium',
            cloud_route_calc=self.cloud_route_calc.isChecked(),
            cloud_route_miss=self.cloud_route_miss.isChecked(),
            cloud_include_kb=self.cloud_include_kb.isChecked(),
            auto_check_updates=self.auto_check_updates.isChecked(),
        )
        return s

    def apply(self):
        self.settings = self.values()
        self.applied.emit(self.settings.copy())

    def reset_appearance(self):
        self.settings.update({
            k: DEFAULTS[k]
            for k in ('theme', 'width', 'bar_height', 'x', 'y', 'always_on_top', 'adaptive_bg', 'compact_lines', 'close_to_tray')
        })
        self.adaptive.setChecked(True)
        self.compact_lines.setCurrentIndex(0)
        self.fontsize.setValue(DEFAULTS['font_size'])
        self.opacity.setValue(round(DEFAULTS['opacity'] * 100))
        self.hover.setChecked(True)
        self.close_to_tray.setChecked(False)
        self.theme_buttons['cloud'].setChecked(True)
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setProperty('uiTheme', 'cloud')
        self._apply_card_styles()
        self.apply()

    def _sync_cloud_model_choices(self, prov, current_model=''):
        preset = CLOUD_PRESETS.get(prov, CLOUD_PRESETS['custom'])
        self.cloud_model_preset.blockSignals(True)
        self.cloud_model_preset.clear()
        for m in preset.get('models', []):
            self.cloud_model_preset.addItem(m, m)
        self.cloud_model_preset.addItem('自定义输入', '__custom__')
        idx = self.cloud_model_preset.findData(current_model)
        self.cloud_model_preset.setCurrentIndex(idx if idx >= 0 else self.cloud_model_preset.count() - 1)
        self.cloud_model_preset.blockSignals(False)

    def _on_cloud_provider_changed(self):
        prov = self.cloud_provider.currentData() or 'deepseek'
        preset = CLOUD_PRESETS.get(prov, CLOUD_PRESETS['custom'])
        if preset.get('base_url'):
            self.cloud_url_edit.setText(preset['base_url'])
        if preset.get('default_model'):
            self.cloud_model_edit.setText(preset['default_model'])
        self._sync_cloud_model_choices(prov, self.cloud_model_edit.text().strip())
        self.cloud_key_edit.setText(get_cloud_api_key(prov))
        self.cloud_test_status.setText('未测试')
        self.apply()

    def _on_cloud_model_preset_changed(self):
        val = self.cloud_model_preset.currentData()
        if val and val != '__custom__':
            self.cloud_model_edit.setText(val)
            self.apply()

    def _save_cloud_key_and_apply(self):
        prov = self.cloud_provider.currentData() or 'deepseek'
        set_cloud_api_key(self.cloud_key_edit.text(), provider=prov)
        self.apply()

    def _test_cloud_clicked(self):
        self._save_cloud_key_and_apply()
        cfg = self.values()
        key = self.cloud_key_edit.text().strip()
        self.cloud_test_btn.setEnabled(False)
        self.cloud_test_status.setText('测试中…')

        def task(_):
            return CloudClient(cfg, api_key=key).test_connection()

        worker = Worker(task, self)
        self._bg_workers.append(worker)

        def done(res):
            _, msg = res
            self.cloud_test_status.setText(msg)
            self.cloud_test_btn.setEnabled(True)

        def err(msg):
            self.cloud_test_status.setText(msg[:60])
            self.cloud_test_btn.setEnabled(True)

        worker.result.connect(done)
        worker.failed.connect(err)
        worker.finished.connect(lambda w=worker: self._finish_bg(w))
        worker.start()

    def _check_update_clicked(self):
        self.check_update_btn.setEnabled(False)
        self.install_update_btn.hide()
        self.update_status_lbl.setText('检查中…')
        worker = Worker(lambda _: check_for_updates(VERSION), self)
        self._bg_workers.append(worker)

        def done(info):
            self.check_update_btn.setEnabled(True)
            self._found_update = info
            if info:
                self.update_status_lbl.setText(f"发现新版本 {info['tag']}")
                self.install_update_btn.show()
            else:
                self.update_status_lbl.setText(f'已是最新版本 v{VERSION}')

        worker.result.connect(done)
        worker.failed.connect(lambda _: (self.check_update_btn.setEnabled(True), self.update_status_lbl.setText('检查失败，请稍后重试')))
        worker.finished.connect(lambda w=worker: self._finish_bg(w))
        worker.start()

    def _trigger_found_update(self):
        if self._found_update:
            self.updateRequested.emit(self._found_update)

    def _finish_bg(self, worker):
        if worker in self._bg_workers:
            self._bg_workers.remove(worker)
        worker.deleteLater()

    def accept(self):
        self.timer.stop()
        set_cloud_api_key(self.cloud_key_edit.text(), provider=self.cloud_provider.currentData() or 'deepseek')
        self.apply()
        super().accept()

    def closeEvent(self, event):
        self.timer.stop()
        set_cloud_api_key(self.cloud_key_edit.text(), provider=self.cloud_provider.currentData() or 'deepseek')
        for w in list(self._bg_workers):
            if w.isRunning():
                w.wait(500)
        self.apply()
        super().closeEvent(event)

    def show_installer(self):
        from .model_ui import ModelDialog
        ModelDialog(self, theme_key=self.settings['theme']).exec()
