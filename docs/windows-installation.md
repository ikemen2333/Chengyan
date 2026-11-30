# Windows 安装和迁移

0.3.0 提供的是便携程序和桌面快捷方式。0.3.1 增加标准的当前用户安装包，支持开始菜单入口和 Windows“已安装的应用”卸载项，不需要管理员权限。

## 使用安装版

1. 运行 `Chengyan-v0.3.1-setup-x64.exe`，按提示安装。
2. 桌面快捷方式、开始菜单“所有应用”中的“澄言”都可启动程序。
3. 要固定到任务栏，右键正在运行的“澄言”任务栏图标，选择“固定到任务栏”。也可以在开始菜单搜索“澄言”后右键操作。要固定到开始菜单，选择“固定到开始屏幕”。不同 Windows 版本可能把任务栏选项放在“更多”里。
4. 需要卸载时打开 Windows 设置的“已安装的应用”，搜索“澄言”，选择卸载。

安装器创建的快捷方式与程序使用同一个 Windows 应用标识 `Chengyan.Desktop`。它负责让 Windows 关联快捷方式与运行窗口；安装器不会代替用户修改任务栏或开始菜单的固定列表。

| 内容 | 默认位置 |
| --- | --- |
| 程序 | `%LOCALAPPDATA%\Programs\Chengyan` |
| 模型、课件、索引、设置及日志 | `%LOCALAPPDATA%\Programs\ChengyanData\data` |
| 本地运行环境 | `%LOCALAPPDATA%\Programs\ChengyanData\runtime` |
| 开始菜单入口 | 当前用户开始菜单的“澄言” |

更新安装可替换程序并保留数据；卸载也会保留上述私人数据。完全清理时，先备份，再由用户手动移除 `%LOCALAPPDATA%\Programs\ChengyanData`。不要把它和 `%LOCALAPPDATA%\Programs\Chengyan` 混淆。

安装包只含程序、依赖、许可、文档和对应源码，不含模型权重、课件或本地运行环境。新用户需要主动点击“准备 / 检查离线资源”；完整准备后可离线问答。安装程序尚未使用代码签名证书。

## 从已有便携版复制资料

先退出便携版及它启动的本地模型服务，确保目标资料目录没有已有资料。开发环境中运行：

```powershell
.\.venv\Scripts\python.exe scripts\migrate_portable_data.py --source .\app --destination "$env:LOCALAPPDATA\Programs\ChengyanData"
```

脚本复制课件、索引、模型、设置和运行环境，保留原目录。它拒绝覆盖已有资料，核对全部课件和模型文件的摘要，并更新索引中的原件位置。异常中断会留下以 `migration-` 开头的暂存目录供检查；重新迁移前应先确认并清理这一暂存副本。复制需额外磁盘空间，最好预留与原 `data`、`runtime` 总大小相同的空间。

迁移后用开始菜单入口启动安装版，确认资料数量和实际问答，再决定是否自行删除便携版副本。不要让两个版本同时启动。

## 构建安装包

使用官方 Inno Setup 7.1.1 x64 编译器，默认路径为 `.tools/inno/compiler/ISCC.exe`。也可使用 `--compiler <ISCC.exe路径>`。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe scripts\build_windows.py
# 提交已核对的源码后，再生成同一版本的发行文件：
.\.venv\Scripts\python.exe scripts\package_release.py --output .\releases\0.3.1
.\.venv\Scripts\python.exe scripts\build_installer.py --output .\releases\0.3.1
```

`release.json` 和 `SHA256SUMS.txt` 记录源码、便携包及安装包的摘要。安装器以同目录的已校验便携包为输入，附带对应源码和第三方许可，使用固定安装标识以支持后续原位更新。

参考：[Microsoft 的 AppUserModelID 文档](https://learn.microsoft.com/en-us/windows/win32/shell/appids)、[Inno Setup 快捷方式配置](https://jrsoftware.org/ishelp/topic_iconssection.htm)、[Windows 任务栏个性化](https://support.microsoft.com/en-us/windows/experience/personalization/customize-the-taskbar-in-windows)。
