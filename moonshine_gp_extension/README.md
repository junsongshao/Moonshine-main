# Moonshine 非光滑全局布局研究 Agent 扩展

版本 0.1.0

本扩展改进 Moonshine 研究 agent 的执行与证据流程。汇报主线是 agent 改了什么、实际完成什么，不把诊断算例当作新的布局算法，也不宣称已达到原题最终 benchmark 指标。

## 一 实际改动

1. 在 Moonshine `tools/registry.py` 增加一个扩展注册入口。
2. 增加标准库实现的 `tools/gp_tools.py` 及五个原生工具定义。
3. 安装专用 `nonsmooth-gp-researcher` agent 配置。
4. 为课题增加目标文件、应用验收脚本和首轮验收任务。

| 工具 | 实现内容 |
|---|---|
| gp_status | 汇总目标、已有运行、结论状态与旧报告线索 |
| gp_execute | 真实运行短实验，记录源码快照、参数声明、日志、返回码、时间和产物快照 |
| gp_audit | 复算快照哈希，检查产物是否属于本轮，执行预先声明的 JSON 检查条件 |
| gp_record_claim | 区分假设、未独立审阅推导、数值核对结论；数值标签要求通过检查的运行证据 |
| gp_stage_report | 从已有证据生成阶段报告，自动写入、回读并返回完整 SHA256 |

这不是模型训练，也不是替换 Moonshine 的研究框架。原有 provider、验证工具、研究记忆和会话机制继续使用。

## 二 Windows 安装

先关闭正在运行的 Moonshine 会话。将压缩包解压，使目录如下：

```text
E:\软件下载\Moonshine-main\moonshine_gp_extension\install.py
```

在已激活原虚拟环境的 VS Code PowerShell 中，当前目录保持为 `E:\软件下载\Moonshine-main`。

先查看将修改哪些文件：

```powershell
python .\moonshine_gp_extension\install.py --repo . --home moonshine-home --project nonsmooth-gp --dry-run
```

正式安装：

```powershell
python .\moonshine_gp_extension\install.py --repo . --home moonshine-home --project nonsmooth-gp
```

安装器会备份被修改文件，打印备份 manifest 路径；不输出密钥，不改变 provider、运行预算或已有实验。若源码结构不匹配，安装器会停止。由于尚未在你的 Windows 机器上执行，兼容性以这次安装和验收输出为准。

离线验收，不调用模型 API：

```powershell
python .\moonshine_gp_extension\verify_install.py --home moonshine-home
```

预期 `status=PASS`，显示五个工具名、三项数值检查、报告路径。该验收创建独立的 `gp-extension-selftest` 项目。

## 三 用 DeepSeek 验证新 Agent

```powershell
python -m moonshine --home moonshine-home ask --mode research --project nonsmooth-gp --agent nonsmooth-gp-researcher --input-file ".\moonshine_gp_extension\payload\acceptance_task.md" --interactive "完整读取文件，实际调用五个新工具完成验收，报告 agent 改造后的真实执行情况。"
```

这一步才检验模型是否按新配置自主调用工具。离线函数测试不代替该结果。后续日常启动：

```powershell
python -m moonshine --home moonshine-home shell --mode research --project nonsmooth-gp --agent nonsmooth-gp-researcher --max-iterations 3
```

## 四 工具检查示例

实验脚本写出 `reports/result.json` 后，可在调用 gp_execute 前声明：

```json
{
  "path": "workspace/experiment.py",
  "outputs": ["reports/result.json"],
  "checks": [
    {"file": "reports/result.json", "pointer": "/passed", "op": "eq", "expected": true},
    {"file": "reports/result.json", "pointer": "/max_abs_error", "op": "le", "expected": 1e-10}
  ]
}
```

实验写 PASS 但不产生文件、返回码非零、超时、使用旧产物、结果非有限、明确检查失败，都不能变成已通过的数值结论。没有显式数值检查时，只能得到文件层审计结果。

## 五 当前完成情况与边界

- 源码原型、安装器、专用配置和五个原生工具已经实现。
- 已在本次工作环境通过 17 项离线测试。
- 已在 Moonshine 提供的真实 ToolRegistry 中加载工具并跑通应用样例。
- 原生集成验收是本地直接分派五次工具，模型 API 调用为零，不等于实测减少了五轮模型调用。
- 用户 Windows 上的安装、DeepSeek 自主多轮执行、相同预算下的 A/B 研究能力评估仍待完成。
- 不主张已经改善算法质量、研究创新性、token 花费或 benchmark 性能。
- 扩展的短实验上限为 120 秒，尚未实现长任务异步 worker。
- 配置是声明，脚本是否正确使用参数、数学结论是否正确，需要程序检查和研究审阅。
- 顶层源码有快照，导入的其他模块和依赖环境尚未完整冻结。
- 哈希与路径检查是结果一致性机制，不是安全沙箱，也不防止有意修改账本和快照的行为。
- 声明过的产物路径用于审计，不限制脚本实际可写的全部文件。

## 六 回滚

备份目录在 `moonshine-home/backups/gp_extension_时间戳/`，含每个文件的原路径和备份路径。回滚前关闭 Moonshine，按 manifest 恢复原文件；新建文件按 manifest 的 existed=false 区分。请不要删除整个 home，这里面有你的密钥、项目和会话。

## 七 下一阶段评估

参见 `EVALUATION.md`。评估 agent 的任务完成率、证据错误和报告完整性，再评价它用于非光滑布局研究的能力。当前数学小算例仅作应用任务和工具链证据。
