# 发布到 GitHub

1. 在 Windows Python 3.12 环境运行测试，再执行 `scripts/build_windows.py`。用打包 EXE 的 `--diagnose <输出文件>` 检查 Qt、PDF 与 OCR 能否加载。已有模型时执行 `scripts/verify_offline.py`。
2. 审查 `git diff` 与 `git status`。只提交源代码、文档、公开合成题和图标。不要强制添加 `app`、`build`、`private` 或大模型文件。
3. 提交后运行 `scripts/package_release.py`，生成源码 ZIP、Windows 便携 ZIP、SHA256 和提交版本记录。二进制内附本项目对应源码以及第三方许可。
4. 创建自己的 GitHub 仓库，选择可见性，按 GitHub 提示添加 remote 并推送。推送源代码不等于上传私有运行数据。此脚本不会创建仓库、推送或发布 Release。
5. 发布 Release 时上传两个 ZIP 与 SHA256，注明硬件、需要自行准备的模型/运行环境、首次安装需联网、后续离线可用和准确度边界。二进制不含模型，首次模型安装下载较大。

GitHub Actions 只跑无需 GPU/模型的 Windows 单元测试，不下载私人课件或权重。当前 Windows 二进制没有代码签名，Windows 可能显示未知发布者。先在另一台干净 Windows 上做首次安装和离线启动验证，再扩大分发。

发布前核对第三方依赖实际许可证与源码获取信息。未在自己设备验证的功能或引擎不要标为“已支持”。
