# 改造后 Agent 的首次验收

本轮汇报对象是 agent 的改造和实际能力，不以重复密度样例证明研究创新。

只完成以下闭环：
1. gp_status 获取当前目标和证据摘要。
2. gp_execute 运行 workspace/gp_extension_acceptance.py，outputs 为 reports/gp_extension_acceptance.json。
   检查条件在运行前声明：
   - file=reports/gp_extension_acceptance.json，pointer=/passed，op=eq，expected=true。
   - file=reports/gp_extension_acceptance.json，pointer=/max_abs_error，op=le，expected=1e-12。
   - file=reports/gp_extension_acceptance.json，pointer=/sample_count，op=eq，expected=3。
3. gp_audit 审计刚才的 run_id。
4. gp_record_claim 记录 numerically_checked，范围明确限于这三个样本与工具验收，引用刚才的 run_id。
5. gp_stage_report 生成并回读报告，next_steps 中写明下一步仍需真实 API 多轮评估与算法研究。

最终报告五个新工具是否实际可用、run_id、审计与数值检查状态、生成的阶段报告路径。
不修改脚本，不安装软件，不虚构本机测试或 Windows 兼容结果。新工具缺失时报告具体名称和错误。
