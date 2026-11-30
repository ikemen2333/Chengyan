<div align="center">

# 澄言 · Chengyan

**主打单行隐形悬浮伴读 · 离线优先的本地知识库与学术推理工作台**

[![版本](https://img.shields.io/badge/版本-v0.6.0-18181b?style=flat-square)](CHANGELOG.md)
[![协议](https://img.shields.io/badge/开源协议-AGPL--3.0--or--later-3f5f8a?style=flat-square)](LICENSE)
[![支持平台](https://img.shields.io/badge/支持系统-Windows%20x64%20%7C%20macOS%20Apple%20Silicon-4a5568?style=flat-square)](#-下载与安装指南)
[![隐私架构](https://img.shields.io/badge/隐私保护-100%25%20本地回环推理-2f7a5e?style=flat-square)](#-隐私与安全设计)

*每次只占一行、自动融入背景色的桌面隐形伴读条 · 零文件/网络权限的有状态 Python 沙箱 · 预索引本地混合知识库 · 安装包**不含任何模型权重**，首次启动一键配齐。*

<br />

<img src="docs/screenshots/chat-light.png" alt="澄言 日光主界面" width="88%" />

</div>

---

## 核心亮点：单行隐形悬浮伴读模式

「澄言（LineTutor / Chengyan）」之所以叫这个名字，核心就是为**不想被大窗口打断视线**的阅读、听课与写代码场景设计的 **单行隐形悬浮条**：

<div align="center">
  <img src="docs/screenshots/single-line-showcase.png" alt="澄言 单行隐形悬浮伴读模式" width="90%" />
</div>

- **一次只显示一行，绝不遮挡正文**：默认固定单行高度（约 44px）悬浮在 PDF、PPT 课件、终端或 IDE 之上；鼠标滚轮轻滚即可**逐行翻阅长回答**，流式生成新字时自动锁定你正在读的那一行、不乱跳行。
- **环境色彩自适应玻璃（Ambient Matching）**：实时采样悬浮条背后窗口的主色调，自动派生明暗对比清晰的半透明玻璃皮肤，无缝贴合深色代码编辑器或浅色论文页面。
- **静默态零按钮干扰**：默认状态下鼠标移开几百毫秒后，所有拖拽点、按钮与边框自动隐去，只留一行极轻的半透明文字；鼠标悬停才浮现「切换单双行 / 来源卡片 / 复制 / 展开主窗口」等控件。
- **原地单行提问与直接贴图**：单击浮条原地切换为单行输入框（支持 `↑ / ↓` 回溯历史提问、`Ctrl+V` 直接粘贴屏幕截图），或按下全局快捷键 `Ctrl+Alt+V` 一键读取剪贴板文字/截图并开始推理。
- **随时平滑缩放与双向切换**：悬停 `Ctrl+滚轮` 实时调字号，右上角按钮一键切 **单行 / 双行**（或拖拉底边动态增加显示行数），双击回答文字区瞬间展开完整对话工作台继续追问。

---

## 界面预览

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/chat-dark.png" alt="夜间模式对话工作台" width="100%" />
      <br /><sub><b>夜间工作台</b> — 支持可折叠思考耗时计时、Pygments 代码卡片与公式排版</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/library-light.png" alt="知识库工作室" width="100%" />
      <br /><sub><b>知识库工作室</b> — 预索引文档卡片、中英双语标签、OCR 识别与混合检索测试</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/chat-empty.png" alt="编辑级空白画布" width="100%" />
      <br /><sub><b>日光留白画布</b> — 暖灰中性调与极简黑白主操作（设计规范见 <a href="DESIGN.md">DESIGN.md</a>）</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/settings-dark.png" alt="偏好设置面板" width="100%" />
      <br /><sub><b>偏好设置</b> — 主题实时切换、本地模型网关切换与一键释放显存</sub>
    </td>
  </tr>
</table>

---

## 核心特性

- **隐形悬浮伴读条 + 完整工作台**：支持自适应桌面背景色彩的单行/双行透明悬浮条（`Ctrl+Alt+Space` 呼出），直接贴在幻灯片、浏览器或终端上方；支持一键剪贴板/截图提问（`Ctrl+Alt+V`），双击随时展开为完整阅读工作台。
- **预索引混合知识库（RAG）**：拖入 PDF、PPTX（自动对纯图课件触发快速 OCR）、DOCX、Markdown、TXT 或图片，即自动提取结构化摘要、中英双语关键词，并生成 `qwen3-embedding:0.6b` 本地语义向量；检索时自动合并同页切片，并向前向后自动补全 `continued` 续页与多步推演相邻页。
- **有状态本地 Python 代码解释器（`run_python`）**：同一轮对话中变量状态持久化保留；注入原始 `USER_INPUT` 与 `OCR_TEXT` 变量，彻底避免本地 9B 小模型在统计字符数、密文矩阵、进制/IPv6、线性代数等计算中出现幻觉；内置 AST 白名单、零文件/零网络权限与 3 秒强制超时保护。
- **Agentic 工具循环与 KV-Cache 纪律**：支持最多 8 轮工具推理循环（`search_knowledge`、`read_document_context`、`run_python`、可选免密 `search_web`），自动裁剪 2 轮之前的旧工具输出且严格保持系统前缀不可变，内置思维链防死循环检测。
- **双本地后端 + 可选智能云端混合路由（`v0.6.0` 新增）**：开箱内置隔离版私有 Ollama（`127.0.0.1:11434`），支持一键接入 **DeepSeek 官方（`deepseek-flash`）** 与 **Google Gemini（`gemini-4-hydrogen` / `gemini-4-neon`）** 或任意兼容 `/v1` 接口；单行浮条无需额外下拉框，检测到数学计算、密码编码、代码排错或知识库未覆盖难题自动交由云端+本地 `run_python` 验算（支持 `! ` 强制云端 / `@ ` 强制本地），断网自动回退本地，密钥隔离存储于 `secrets.json`。
- **内置静默版本更新检测（`v0.6.0` 新增）**：启动后静默检测 GitHub Releases 新版本（断网零报错、绝不打扰单行浮条），Windows 支持 SHA256 校验后直接覆盖升级，升级不丢本地模型与知识库。
- **安装包轻量极速，首次运行自动配环境**：GitHub 发布的安装包**不包含大模型权重（约 150–170 MB）**，普通用户无需自己配 Python，打开后会自动识别本机显卡显存 / Mac 统一内存并推荐最合适的量化模型。

---

## 系统与硬件配置要求

### 操作系统支持

| 平台 | 支持版本 | 架构说明 | 预编译安装包 |
|---|---|---|---|
| **Windows** | Windows 10 / 11（64 位） | `x64` | 提供安装向导 `.exe` 与绿色便携 `.zip` |
| **macOS** | macOS 13 Ventura 及以上 | Apple Silicon（M1 / M2 / M3 / M4） | 提供 `.dmg` 镜像（Intel Mac 请使用文末源码运行） |

### 最低配置 vs 推荐配置

程序首次启动会自动检测硬件（阈值与 [model_ui.py](src/linetutor/model_ui.py) 保持一致），为你匹配以下两档模型之一：

| 配置档位 | 适用平台与硬件条件 | 默认匹配模型 | 磁盘可用空间需求 | 适用场景 |
|---|---|---|---|---|
| **最低配置（轻量可用）** | **Windows**：核显 / 4 GB 显存独显 + 8 GB+ 内存（建议 16 GB）<br>**macOS**：Apple Silicon **8 GB 统一内存** | **`qwen3.5:4b`**<br>（约 3.4 GB） | **≥ 6 GB** | 日常文档检索、基础问答、轻量代码与截图理解 |
| **推荐配置（完整推理）** | **Windows**：NVIDIA 独显 **≥ 8 GB 显存**（自动检测阈值 `≥ 6.8 GB`，如 RTX 3060 / 4060 / 5060 及以上）+ 16 GB+ 内存<br>**macOS**：Apple Silicon **≥ 16 GB 统一内存**（检测阈值 `≥ 15 GB`） | **`qwen3.5:9b-q4_K_M`**<br>（约 6.5 GB） | **≥ 10 GB** | 复杂多轮工具调用、数学/密码学/网络计算、高精度双语深度推理 |

> **首次初始化下载体积明细**：主对话模型（`qwen3.5:9b-q4_K_M` 约 6.5 GB 或 `qwen3.5:4b` 约 3.4 GB） + 知识库向量模型 `qwen3-embedding:0.6b`（约 0.6 GB） + 本地 Ollama 推理引擎（约 0.3–1.2 GB）。全部下载完成后可**完全断网离线使用**。

---

## 下载与安装指南

普通用户**无需安装 Python 或任何开发依赖**，直接前往 [**GitHub Releases 发布页**](https://github.com/ikemen2333/Chengyan/releases) 下载对应系统的安装包即可。

### Windows 10 / 11 (x64)

1. 前往 [**Releases 页面**](https://github.com/ikemen2333/Chengyan/releases) 下载：
   - **安装向导版（推荐）**：`Chengyan-v0.6.0-setup-x64.exe`（默认安装到当前用户的 `%LOCALAPPDATA%\Programs\Chengyan`，**无需管理员权限**；你的模型权重与知识库保存在独立目录 `%LOCALAPPDATA%\Programs\ChengyanData`，后续升级或卸载软件本体不会误删模型和笔记）。
   - **绿色便携版**：`Chengyan-v0.6.0-windows-x64.zip`（解压到任意目录，直接双击 `Chengyan.exe` 运行）。
2. 若遇到 **Windows SmartScreen（Windows 已保护你的电脑）** 蓝屏提示（因为独立开源软件未购买商业签名证书）：点击 **「更多信息」** → **「仍要运行」**。
3. 首次打开后，在引导窗口点击 **「一键准备离线环境」**，程序会自动下载私有 Ollama 引擎与匹配你硬件的模型，完成后即可开始使用。

### macOS (Apple Silicon M1 / M2 / M3 / M4)

1. 前往 [**Releases 页面**](https://github.com/ikemen2333/Chengyan/releases) 下载 **`Chengyan-v0.6.0-macos-arm64.dmg`**。
2. 双击打开 `.dmg`，将 **`Chengyan.app`** 拖入右侧 **`Applications（应用程序）`** 文件夹。
3. **首次打开授权说明**：由于开源项目未进行 Apple 付费开发者公证，首次双击若提示「无法验证开发者」或「已损坏，无法打开」，请按以下任一方式放行：
   - **方式 A（推荐）**：在「终端 Terminal」中执行一次命令清除隔离属性：
     ```bash
     xattr -cr /Applications/Chengyan.app
     ```
   - **方式 B**：在「访达 → 应用程序」中**按住 Control 键点击（或右键点击）** `Chengyan.app` → 选择「打开」；若仍被拦截，前往「系统设置 → 隐私与安全性」底部点击「仍要打开」。
4. 首次打开后点击 **「一键准备离线环境」**：若你电脑里已安装过 `/Applications/Ollama.app` 或通过 Homebrew 安装过 `ollama`，澄言会自动直接复用；否则会自动下载官方 macOS Ollama 到 `~/Library/Application Support/ChengyanData` 并拉取模型。

---

## 系统架构

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                    PySide6 桌面界面 (DESIGN.md 规范)                     │
│        桌面隐形悬浮条        │        对话工作台        │   知识库工作室   │
└──────────────────────────────┬──────────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                       Agentic 本地推理编排引擎                          │
│  • 混合检索与智能 OCR（BM25 + Qwen3-Embedding + 自动补全续页）          │
│  • 8 轮工具循环 + 历史工具输出裁剪（严格保留系统与预加载 KV 前缀）      │
│  • 有状态 PythonSession（注入 USER_INPUT / OCR_TEXT · AST 白名单 · 3s）  │
└──────────────┬───────────────────────────────────────┬──────────────────┘
               │ 严格限制本地回环 (validate_loopback)   │
               ▼                                       ▼
┌──────────────────────────────┐         ┌────────────────────────────────┐
│   内置私有 Ollama (:11434)   │         │   本地 /v1 网关 (:8080/v1)     │
│  • Qwen3.5-9B / Qwen3.5-4B   │         │  • llama.cpp / 兼容 SSE 服务   │
│  • CUDA / Vulkan / Metal     │         │  • 向量模型强制 CPU 显存隔离   │
└──────────────────────────────┘         └────────────────────────────────┘
```

---

## 常用快捷键

| 功能 | 快捷键 / 操作 |
|---|---|
| 全局呼出 / 隐藏桌面单行悬浮条 | `Ctrl + Alt + Space`（Windows 系统级全局热键） |
| 全局读取剪贴板文字或截图直接提问 | `Ctrl + Alt + V`（Windows 系统级全局热键） |
| 单行原地输入时粘贴图片 / 翻查历史 | `Ctrl + V` / `↑` `↓` 方向键 |
| 逐行翻阅长回答 / 调节单行条字号 | 滚轮逐行阅读 · `Ctrl + 滚轮` 缩放字号 |
| 一键复制当前完整回答 | `Ctrl + Shift + C` |
| 从单行悬浮条展开为完整主窗口 | 双击悬浮条回答区 |

> **macOS 用户提示**：macOS 版本可通过顶部菜单栏托盘图标（`迷你浮条 / 完整对话窗 / 粘贴并提问`）或主窗口顶栏按钮一键切换单行悬浮条，全局热键目前仅原生注册于 Windows。

---

## 隐私与安全设计

- **100% 本地数据驻留**：所有对话记录（`sessions.sqlite3`）、知识库文档与向量索引（`library.sqlite3`）、下载的模型权重均只保存在本地磁盘，绝不上传任何第三方服务器。
- **强制本地回环校验**：`validate_loopback()` 强制要求模型服务地址必须为 `127.0.0.1`、`localhost` 或 `::1`，关闭重定向与系统 HTTP 代理继承，拒绝任何公网 API 地址。
- **AST 沙箱 Python 解释器**：代码在执行前先经过静态语法树审计，严禁 `open`、`eval`、`exec`、文件/系统/网络模块及双下划线反射逃逸，并设有 3 秒子线程硬超时限制。
- **严格纯本地模式**：当在工作台勾选 **「严格仅依据本地资料」** 时，自动禁用可选的免密网页检索兜底，无依据时诚实拒答。

---

## 常见问题（FAQ）

<details>
<summary><b>1. 首次准备模型太慢，或者公司/校园网环境不方便下载怎么办？</b></summary>

模型与引擎全部保存在独立数据目录（Windows 默认 `%LOCALAPPDATA%\Programs\ChengyanData`，macOS 默认 `~/Library/Application Support/ChengyanData`）。如果某台联网电脑已经准备好了该目录，直接整包拷贝 `ChengyanData` 到另一台电脑的对应路径即可**完全离线即开即用**。

</details>

<details>
<summary><b>2. 我平时还要玩游戏或跑其他模型，澄言会一直占着显卡显存吗？</b></summary>

不会。澄言默认开启 5 分钟闲置自动卸载显存（`keep_alive=5m`）；在「偏好设置 → 模型与连接」中点击 **「立即释放显存」** 可 1 秒清空显存占用；关闭软件退出时会自动终止澄言托管的后台推理进程树。

</details>

<details>
<summary><b>3. Windows C 盘空间紧张，想把大模型挪到 D 盘可以吗？</b></summary>

可以。关闭澄言后，将 `%LOCALAPPDATA%\Programs\ChengyanData` 移动到目标位置（例如 `D:\AI\ChengyanData`），然后用管理员/普通终端创建目录联接（Junction）即可：
```powershell
mklink /J "$env:LOCALAPPDATA\Programs\ChengyanData" "D:\AI\ChengyanData"
```
程序内置了针对 Windows Junction 跨盘启动 Ollama 路径的兼容保护，可正常识别并加载全部模型。

</details>

---

## 开发者源码运行与打包

<details>
<summary><b>展开查看从源码运行、单元测试（54 项）与双端构建命令</b></summary>

需要 **Python 3.12+**：

```bash
# 1. 克隆仓库并安装依赖
git clone https://github.com/ikemen2333/Chengyan.git
cd Chengyan
python -m venv .venv
# Windows: .\.venv\Scripts\pip install -e ".[dev]"
# macOS:   ./.venv/bin/pip install -e ".[dev]"

# 2. 运行全部单元测试（支持无头 offscreen Qt）
python -m unittest discover -s tests -v

# 3. 从源码启动应用
python scripts/run.py
```

### 构建安装包

```powershell
# Windows 便携压缩包 + Inno Setup 安装包
.\.venv\Scripts\python.exe scripts\build_windows.py
.\.venv\Scripts\python.exe scripts\package_release.py --output releases\0.6.0
.\.venv\Scripts\python.exe scripts\build_installer.py --output releases\0.6.0
```

```bash
# macOS .app 应用包 + .dmg 镜像
./.venv/bin/python scripts/build_macos.py --output releases/0.6.0
```

推送形如 `v*` 的标签（如 `git tag v0.6.0 && git push origin v0.6.0`）将自动触发 [`.github/workflows/release.yml`](.github/workflows/release.yml) 在 GitHub Actions 上同步编译发布 Windows 与 macOS 安装包。

</details>

---

## 开源协议

本项目基于 [**AGPL-3.0-or-later**](LICENSE) 协议开源。第三方开源组件许可声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
