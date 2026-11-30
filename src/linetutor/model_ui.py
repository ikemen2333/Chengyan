"""Modern, hardware-aware first-run onboarding and offline resource manager."""
import json
import subprocess
import sys
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QFrame, QWidget, QApplication,
)
from .paths import ROOT, DATA
from .service import available, _installed_tags, install_models_explicitly, ollama_executable
from .settings import load_settings
from .design import APP_NAME, palette, stylesheet
from .widgets import ModernComboBox


def detect_hardware():
    """Detect GPU VRAM and system RAM (non-blocking, safe fallback) to recommend the best model."""
    vram_gb = 0.0
    gpu_name = ''
    ram_gb = 0.0
    try:
        import psutil
        ram_gb = psutil.virtual_memory().total / (1024 ** 3)
    except Exception:
        pass
    try:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
        out = subprocess.check_output(
            ['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader,nounits'],
            timeout=2,
            text=True,
            creationflags=flags,
            stderr=subprocess.DEVNULL,
        ).strip()
        if out:
            first = out.splitlines()[0].split(',')
            gpu_name = first[0].strip()
            vram_gb = float(first[1].strip()) / 1024.0
    except Exception:
        pass

    if sys.platform == 'darwin':
        recommended = 'qwen3.5:9b-q4_K_M' if ram_gb >= 15.0 else 'qwen3.5:4b'
        summary = f'本机硬件：Apple Silicon / macOS · {ram_gb:.0f} GB 统一内存' if ram_gb else '本机硬件：macOS'
        rec_label = '推荐 Qwen3.5-9B（智能最强）' if recommended == 'qwen3.5:9b-q4_K_M' else '推荐 Qwen3.5-4B（轻量流畅）'
        return {'summary': summary, 'recommended': recommended, 'rec_label': rec_label, 'vram_gb': ram_gb}

    recommended = 'qwen3.5:9b-q4_K_M' if vram_gb >= 6.8 else 'qwen3.5:4b'
    parts = []
    if gpu_name:
        parts.append(f'{gpu_name} ({vram_gb:.1f} GB 显存)')
    else:
        parts.append('未检测到独立 NVIDIA 显卡')
    if ram_gb:
        parts.append(f'{ram_gb:.0f} GB 内存')
    summary = '本机硬件：' + ' · '.join(parts)
    rec_label = '推荐 Qwen3.5-9B（智能最强）' if recommended == 'qwen3.5:9b-q4_K_M' else '推荐 Qwen3.5-4B（轻量流畅）'
    return {'summary': summary, 'recommended': recommended, 'rec_label': rec_label, 'vram_gb': vram_gb}


class ModelDialog(QDialog):
    ready = Signal(str)

    def __init__(self, parent=None, theme_key=None):
        super().__init__(parent)
        self.setObjectName('settingsRoot')
        self.setWindowTitle(APP_NAME + ' · 离线资源与初始化')
        self.resize(580, 440)
        self.setMinimumSize(500, 400)
        self._emitted_ready = False
        self.theme_key = theme_key or load_settings().get('theme', 'cloud')
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setProperty('uiTheme', self.theme_key)
        hw = detect_hardware()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)

        title = QLabel('准备本地离线环境')
        title.setStyleSheet('font-size:20px;font-weight:600;')
        layout.addWidget(title)

        sub = QLabel('首次使用只需下载一次本地引擎与模型权重，安装完成后可完全断网使用。')
        sub.setObjectName('muted')
        sub.setWordWrap(True)
        layout.addWidget(sub)

        hw_card = QFrame()
        hw_card.setObjectName('onboardCard')
        hw_l = QVBoxLayout(hw_card)
        hw_l.setContentsMargins(16, 12, 16, 12)
        hw_l.setSpacing(4)
        hw_lbl = QLabel(hw['summary'])
        hw_lbl.setStyleSheet('font-size:13.5px;font-weight:600;')
        hw_l.addWidget(hw_lbl)
        rec_lbl = QLabel(hw['rec_label'])
        rec_lbl.setObjectName('muted')
        hw_l.addWidget(rec_lbl)
        layout.addWidget(hw_card)

        comp_card = QFrame()
        comp_card.setObjectName('onboardCard')
        cl = QVBoxLayout(comp_card)
        cl.setContentsMargins(16, 12, 16, 12)
        cl.setSpacing(10)

        tier_row = QHBoxLayout()
        tier_lbl = QLabel('对话模型档位')
        tier_lbl.setStyleSheet('font-size:13.5px;font-weight:600;')
        tier_row.addWidget(tier_lbl)
        tier_row.addStretch()
        self.model_combo = ModernComboBox()
        self.model_combo.setMinimumWidth(260)
        self.model_combo.addItem('Qwen3.5-9B（推荐 · 约 6.5 GB · 8GB+ 显存）', 'qwen3.5:9b-q4_K_M')
        self.model_combo.addItem('Qwen3.5-4B（轻量 · 约 3.4 GB · 核显/低显存）', 'qwen3.5:4b')
        self.model_combo.setCurrentIndex(0 if hw['recommended'] == 'qwen3.5:9b-q4_K_M' else 1)
        self.model_combo.currentIndexChanged.connect(lambda: self.refresh_components())
        tier_row.addWidget(self.model_combo)
        cl.addLayout(tier_row)

        runtime_label = '1. 本地推理引擎 (Ollama Metal)' if sys.platform == 'darwin' else '1. 本地推理引擎 (Ollama CUDA/Vulkan)'
        self.row_runtime = self._status_row(cl, runtime_label)
        self.row_chat = self._status_row(cl, '2. 主对话模型')
        self.row_embed = self._status_row(cl, '3. 知识库语义向量模型 (qwen3-embedding)')
        layout.addWidget(comp_card)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)

        self.status = QLabel('点击下方按钮开始准备；关闭此窗口也会在后台继续。')
        self.status.setWordWrap(True)
        self.status.setObjectName('muted')
        layout.addWidget(self.status)

        footer = QHBoxLayout()
        footer.addStretch()
        self.close_btn = QPushButton('稍后')
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.close)
        footer.addWidget(self.close_btn)
        self.start = QPushButton('一键准备离线环境')
        self.start.setObjectName('primary')
        self.start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start.clicked.connect(self.install)
        footer.addWidget(self.start)
        layout.addLayout(footer)

        self._apply_theme()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(800)
        self.refresh()

    def _apply_theme(self):
        self.setStyleSheet(stylesheet(self.theme_key))

    @staticmethod
    def _status_row(parent_layout, label_text):
        row = QWidget()
        row.setObjectName('statusRow')
        row.setStyleSheet('QWidget#statusRow {background:transparent;}')
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 3, 0, 3)
        lbl = QLabel(label_text)
        lbl.setStyleSheet('font-size:13px;')
        rl.addWidget(lbl)
        rl.addStretch()
        badge = QLabel('检测中')
        badge.setObjectName('muted')
        rl.addWidget(badge)
        parent_layout.addWidget(row)
        return badge

    def selected_model(self):
        return self.model_combo.currentData() or 'qwen3.5:9b-q4_K_M'

    def refresh_components(self):
        t = palette(self.theme_key)
        exe = ollama_executable()
        exe_ok = bool(exe and exe.exists())
        tags = _installed_tags() if available() else []
        tags = tags or []
        chat_ok = self.selected_model() in tags
        embed_ok = 'qwen3-embedding:0.6b' in tags

        def set_badge(lbl, ok):
            lbl.setText('✓ 已就绪' if ok else '待安装')
            lbl.setStyleSheet(f"color:{t['accent'] if ok else t['muted']};font-size:12px;font-weight:{'600' if ok else '400'};")

        set_badge(self.row_runtime, exe_ok)
        set_badge(self.row_chat, chat_ok)
        set_badge(self.row_embed, embed_ok)
        return exe_ok and chat_ok and embed_ok

    def install(self):
        self.start.setEnabled(False)
        self.model_combo.setEnabled(False)
        self.status.setText('正在初始化下载任务，请保持网络连接…')
        install_models_explicitly(self.selected_model())

    def refresh(self):
        all_ok = self.refresh_components()
        if all_ok:
            self.progress.setValue(100)
            self.status.setText('所有离线组件已就绪，现在可以断网使用！')
            self.start.setText('已就绪')
            self.start.setEnabled(False)
            self.close_btn.setText('开始使用')
            self.close_btn.setObjectName('primary')
            self.close_btn.style().unpolish(self.close_btn)
            self.close_btn.style().polish(self.close_btn)
            if not self._emitted_ready:
                self._emitted_ready = True
                self.ready.emit(self.selected_model())
            return

        try:
            state = json.loads((DATA / 'download-progress.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        if state.get('status') == 'all_ready':
            self.progress.setValue(100)
            self.status.setText('本地模型已安装完成，可断网使用。')
            self.start.setEnabled(True)
            self.model_combo.setEnabled(True)
            return
        if state.get('error'):
            self.status.setText(str(state['error']))
            self.start.setEnabled(True)
            self.model_combo.setEnabled(True)
            return
        total = state.get('total', 0)
        completed = state.get('completed', 0)
        if total:
            pct = round(100 * completed / total)
            self.progress.setValue(pct)
            self.status.setText(f"{state.get('model', '')}：{completed / 1e9:.2f} / {total / 1e9:.2f} GB ({pct}%)")
