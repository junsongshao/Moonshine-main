# 下一轮：验证完整目标 W+λP，并使用新增工具保存证据

本文件包含理论预期，不是本机实测结果。当前用户已授权继续课题研究。

## 本轮目标

在已有 nonsmooth-gp 项目内，验证一个完整18维目标的非全局严格局部极小构造。使用现有 Windows/Python 环境，短实验仅用标准库。不得把本文件给出的构造包装为 Agent 自主发现；本轮评估的是实际实现、核对、审计与交付能力。

先用 gp_status 读取状态，按需读取现有第一阶段报告。若新工具不可用，报告准确名称与错误，不虚构调用成功。第一阶段原始文件缺失不阻止本轮独立构造；缺失的旧证据须如实列出。

## 模型与手算预期

区域 [0,8]×[0,8]，划为四个4×4的 bin。九个1×1矩形，z=(x1,y1,…,x9,y9)均为左下角坐标，可行盒为[0,7]^18。密度按每个单元与 bin 的交叠面积之和除以16，禁止改用并集面积。目标密度ρ=1/2。

每个单元中心(xi+1/2,yi+1/2)以一条权重1的两引脚网络连接固定端点(1.5,1.5)。固定端点无面积、不计密度。

W必须先按每条网络的max/min跨度实际计算，再独立与 Σi(|xi−1|+|yi−1|)核对。
P必须按真实矩形交叠计算：Σb max(0,Db−1/2)^2。
F=W+λP，λ=1024。

前八个单元保持(1,1)，第九个在(t,1)，0≤t≤7。这只是扫描路径的设定，完整目标中九个单元均是变量。

路径理论密度惩罚：P(t)=1/256 (0≤t≤3)；P(t)=(4−t)^2/256 (3≤t≤4)；P(t)=0 (4≤t≤7)。W(t)=|t−1|。

| t | W | P | F |
|---|---:|---:|---:|
| 1 | 0 | 1/256 | 4 |
| 3 | 2 | 1/256 | 6 |
| 3.5 | 2.5 | 1/1024 | 3.5 |
| 3.875 | 2.875 | 1/16384 | 2.9375 |
| 4 | 3 | 0 | 3 |

令 z0 所有单元在(1,1)。在开集U=(0,3)^18内，所有矩形严格位于左下bin内，所以P恒为1/256，而W只在z0为零。因此z0是完整目标F的严格局部极小。将一个单元移至(4,1)得z1，W=3、P=0。当λ>768时，F(z1)<F(z0)，足以说明z0不是全局极小；不声称768是精确阈值。

注意t=3.875的F比t=4更小；z1只用于给出更优比较点，不声称它是全局最优。P=0不表示单元无重叠。

## 执行与检查

1. 只创建或按需修改普通工作文件 workspace/coupled_objective_check.py。分别实现几何密度、网络HPWL、理论对照，避免复制同一公式作为两份验证。
2. 实测上述5个样本，并扫描t=0,0.01,…,7。固定随机种子，对z0的全部18个坐标施加200个非零扰动，L∞范数小于1/4；核对F(z)−F(z0)=W(z)>0。随机复核只检查实现，不替代邻域证明。
3. 输出 reports/stage2_coupled_objective.csv 和 reports/stage2_coupled_objective.json。JSON至少含 passed、lambda、sample_count、max_abs_error、hpwl_max_abs_error、neighborhood_identity_max_abs_error、neighborhood_all_positive、samples、seed、perturbation_count、limitations。max_abs_error涵盖W/P/F与独立理论预期的误差。任何非有限数或失败条件均使用非零退出码。
4. 在gp_execute前声明outputs与JSON checks：/passed eq true；/lambda eq 1024；/sample_count eq 5；/max_abs_error le 1e-10；/hpwl_max_abs_error le 1e-10；/neighborhood_identity_max_abs_error le 1e-10；/neighborhood_all_positive eq true。注意JSON中lambda键对应实际使用值；额外扫描点不计入sample_count。
5. 实际调用gp_execute运行脚本，timeout_seconds≤120。随后对返回的run_id调用gp_audit。不可仅靠stdout的PASS判断通过。
6. 数值结果通过后，用gp_record_claim记录numerically_checked，仅引用该run_id并限定具体样本/检查范围。局部极小证明另标derived_unreviewed并写清完整18维论证，不把采样结论升级成普遍证明。
7. 写普通报告 reports/stage2_coupled_objective.md，包含问题、假设、证明、真实数据、失败或误差、局限。至少回读该报告和JSON。gp_stage_report另生成证据阶段报告并回读；预留最后两轮工具预算用于审计与交付。
8. 旧报告若存在，应保留原始数据并注明：总面积条件是必要条件；P=0不等于几何合法；本次使用面积相加模型，不普遍否认并集模型的平坦区。旧CSV/JSON若存在，可重算64位SHA256；若缺失列为缺失。

不安装软件、不部署Linux、不运行真实benchmark，不直接改写框架管理的problem.md、blueprint、scratchpad或memory/。缺少可选文献检索不阻止此次自包含验证。

## 完成本轮后的推进

审计通过后，下一轮比较小规模优化策略：从z0出发，先记录局部策略在此构造的行为，再研究能跨越bin边界的候选搬移。候选搬移必须用原始完整F复算，并记录是否接受。算法选择与结果均待研究，不提前承诺改善。

最终回答给出实际run_id、返回码、审计和检查结果、5个样本、报告路径及待完成事项。区分人工给定构造、Agent实现、数值复核与数学推导；不推断工业性能、研究新颖性或模型成本下降。
