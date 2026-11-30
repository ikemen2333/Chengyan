# Magnitude 本机实测

日期：2026-11-02。硬件：RTX 5060 Laptop 8GB、16GB RAM、Core Ultra 7 251HX。

## 结论

这次已完成官方 Windows 完整安装、CUDA 检查、9B 加载测试，以及 4B 在 Ollama / Magnitude 普通解码 / Magnitude DFlash 下的三轮问答对比。

**DFlash 在这些 4B 短题上确实提速，但不是所有题都快。当前 9B 无法在 Magnitude 0.2.15 的内存检查下加载，所以没有用它替换正式 App 的 9B + Ollama。**

## 安装与硬件

使用官方 `magnitude-desktop-windows-x64-0.2.15.exe`，约 191.7MB。SHA-256：`dd3a4acb550e328534330e295b03c97b8a3bfa1f6f0dda93019461f3a88df93e`。Windows Authenticode 状态为 Valid，签名发布者为 Magnitude AI Inc.。

完整安装成功。Magnitude 识别到 RTX 5060 Laptop 的 CUDA 与 Vulkan，也识别到 Qwen3.5 的视觉、结构化输出和关闭思考能力。上一轮拆分 CLI 的“不是完整安装”报错已解决。

测试使用独立的 `.tools/magnitude/profile`、本机端口 10101，关闭网络访问和自动更新下载；未注册开机服务。原始 Ollama 模型没有修改。

## 为什么 9B 没有速度结果

| 尝试 | 实际结果 |
| --- | --- |
| 原始 9B Q4_K_M + 视觉，262144 上下文 | 内存评估拒绝，`model_does_not_fit` |
| 同权重，声明上下文改为 4096，保留视觉，关闭草稿 | 仍拒绝，评估内存需求约 10.54GB |
| 同权重，4096，去掉视觉，关闭草稿 | 仍拒绝，评估需求约 9.35GB |
| 同权重，1024 / 2048 纯文字 | `model_context_too_small`，该版本没有支持的服务上下文 |

这些是引擎的评估与实际加载拒绝，不是推测，也不是实测生成速度。总需求包含引擎估计的资源，不能简单当成磁盘权重大小，或据此断言换内存/显卡后的具体速度。

原版 CLI 没有上下文覆盖选项，服务源码也把上下文覆盖设为 None。为做对照，只在研究目录复制 GGUF，把 `qwen35.context_length` 改为 4096；逐字节验证其他头部不变，验证所有张量 SHA-256 相同，视觉投影文件也完全相同。没有修改原始模型，没有重新量化权重。1024/2048 的后续尝试也只改该副本的同一整数。

失败的 9B 研究副本约 6.55GB 已清理，校验与拒绝记录保留在 [原始数据目录](magnitude-study/)。Ollama 的原件仍在，正式 App 默认仍是 9B。

## 4B：同权重对比

另下载官方 Ollama `qwen3.5:4b-q4_K_M`，约 3.3GB；Magnitude 使用其张量完全相同的 4096 上下文副本和相同视觉投影。官方匹配的 DFlash 草稿约 685MB，实际下载、加载并运行成功。

双方均设置 4096 上下文、温度 0、关闭思考、相同系统规则与题目、JSON schema 短答。先预热文字与视觉，再每题重复三次；没有把首次加载/调优计入下表。笔记本处于接通电源状态。

下表是完成整次请求的耗时中位数，单位秒。Ollama 在 Magnitude 测试前后各跑三轮，保留其两次中位数范围，以反映负载/时段波动。

| 自造样题 | Ollama 4B | Magnitude 4B，无草稿 | Magnitude 4B，DFlash |
| --- | ---: | ---: | ---: |
| 文字选择 | 0.707–0.815 | 0.872 | **0.321** |
| 文字填空 | 0.671–0.861 | 0.902 | **0.358** |
| 截图选择 | 0.809–1.012 | 1.106 | **0.546** |
| 约 200 字论述 | **1.712–2.029** | 2.604 | 2.216 |

在该截图短题中，DFlash 的整次延迟约减少 33%–46%，并没有减半到两倍。文字短题约 1.9–2.5 倍；该论述题却更慢。不同文本的草稿接受情况会影响收益，不能用某个短题的速度代表所有回答。

SSE 流中估算的短答生成速度，DFlash 的中位数约 150–178 token/s，Ollama 第一轮约 68–71 token/s。但 DFlash 会成批发出 token，流速估算口径也不同于 Ollama 原生 `eval_duration`，因此**优先比较上表的整次耗时**。长题 DFlash 约 55 token/s，低于该轮 Ollama 约 72 token/s。

这些仅是少量公开合成题，不是准确率评测。短题答案通过，论述题未按课程评分标准评判；不能据此推断 4B 与 9B 的能力相同。两引擎的默认 KV 编码不同：Ollama F16，Magnitude 使用其标准量化配置。没有通过修改源码来强制两者使用相同 KV。

## 截图、课件、离线的验证范围

- 4B 直接截图问答与结构化 JSON 已在正常测试环境通过，包含 DFlash。
- 课件联合测试采用临时自造笔记、本地 OCR、Ollama CPU 嵌入和 Magnitude 生成，不读取个人课件。
- 模拟外部 HTTP(S) 不可用时，Magnitude 用已缓存组件成功启动。测试进程给服务设置不可达代理和 `HF_HUB_OFFLINE=1`；这不是 Windows 系统级断网或防火墙测试，也不能证明所有内部客户端都遵守代理。
- **该次课件联合测试未通过**：进入生成前/加载阶段收到 HTTP 409 `memory_shortage`，日志注明 HostRam 规划保留内存不足。当时系统可用物理内存约 2.7GB，不能把这个失败归因于断网，也不能宣称完整离线课件流程已验证成功。
- 正常测试日志另有后台 Hugging Face 模型目录/谱系查询；因此没有把这个实验服务接入正式 App 的完全离线默认链路。

研究服务已停止，避免与 9B 争用资源；正式 App 恢复 9B + Ollama。Magnitude 保留安装，4B/草稿与测试缓存保留供复测，不自动启动。

## 复测

源码中的三个脚本均需主动运行，不被正式 App 自动调用：

- `scripts/prepare_magnitude_model.py --size 4b`：复制已安装 Ollama 权重、限制声明上下文并验证张量一致。
- `scripts/benchmark_magnitude.py`：同题对比，记录首字、首段答案、完整延迟、token 数及原始答案。
- `scripts/verify_magnitude.py`：临时课件 + OCR + CPU 嵌入 + Magnitude 的完整接口探测；当前内存压力场景未通过。

测试服务需要在两个终端设置相同的 `MAGNITUDE_DEV_DATA_DIR`（指向项目 `.tools/magnitude/profile`）和 `MAGNITUDE_DEV_PORT=10101`。一个终端通过安装目录的 `Programs/Magnitude CLI/magnitude.exe serve` 启动；另一个使用 CLI 加载模型后运行脚本。不要同时让两个引擎各自驻留一个 GPU 模型。

## 一手参考

- [Magnitude Windows 安装](https://docs.magnitude.dev/installation/windows)
- [官方硬件说明](https://docs.magnitude.dev/hardware)
- [官方 API](https://docs.magnitude.dev/api/endpoints)
- [官方自定义模型与草稿](https://github.com/magnitudedev/magnitude/blob/main/cli/src/agent-docs/topics/custom-models.md)

本报告的速度只来自这台电脑；参考链接不用于证明本机速度。
