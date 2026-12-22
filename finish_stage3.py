"""Run inside the Moonshine checkout with the project's active interpreter."""
import json
import sys
from pathlib import Path

from moonshine.moonshine_constants import MoonshinePaths
from moonshine.tools.registry import ToolRegistry

FAILED_RUN = "run-88b752691ed148e8"
CSV = "reports/stage3_moves.csv"
JSON = "reports/stage3_moves.json"
SOURCE = "workspace/stage3_moves.py"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def reference_checks():
    values = [("/passed", "eq", True), ("/row_count", "eq", 144)]
    values.extend(("/"+k, "eq", 0) for k in ("missing_count", "duplicate_count", "unexpected_count"))
    values.extend(("/"+k, "le", 1e-12) for k in ("stage2_sample_max_abs_error", "closed_form_max_abs_error",
                                                   "identity_max_abs_error", "csv_readback_max_abs_error"))
    for i, (accepted, low, final, ties) in enumerate(((0,4.25,4,36),(36,3,3,18),(0,2.25,2,36),(0,3,2,36))):
        for field, expected in dict(evaluated=36, acceptable_count=accepted, min_candidate_F=low,
                                    committed_F=final, min_count=ties).items():
            values.append((f"/groups/{i}/{field}", "eq", expected))
    return [dict(file=JSON, pointer=p, op=o, expected=e) for p,o,e in values]


def execute(home, independent=False):
    paths = MoonshinePaths(home=home)
    root = paths.project_dir("nonsmooth-gp")
    registry = ToolRegistry(paths)
    runtime = dict(paths=paths, project_slug="nonsmooth-gp", mode="research", exposure={})

    def call(name, **args):
        return registry.dispatch(name, args, runtime)

    if independent:
        checks = reference_checks()
        options = {}
        origin = "当前 Linux 工作区通过 Moonshine 工具直接执行独立实现。网表与密度定义依据阶段二报告，五个已保存样本均参与核对。"
    else:
        previous = read(root / "reports/gp_agent/runs" / FAILED_RUN / "run.json")
        if previous["script"] != SOURCE or not previous["checks"]:
            raise ValueError("Earlier run does not match the expected experiment.")
        checks = previous["checks"]
        options = dict(config=previous.get("declared_config", {}), args=previous.get("args", []))
        origin = f"本机使用原运行 {FAILED_RUN} 的预声明检查，执行当前项目中已修复的原脚本。"
    run = call("gp_execute", path=SOURCE, outputs=[CSV, JSON], checks=checks, timeout_seconds=120, **options)
    rid = run["run_id"]
    audit = call("gp_audit", run_id=rid)
    print(rid, run["returncode"], json.dumps(audit, ensure_ascii=False), flush=True)
    if run["returncode"] != 0 or not (audit["artifact_audit_passed"] and audit["numerical_checks_passed"]):
        raise RuntimeError(run["stderr_tail"] or str(audit["errors"]))
    snapshot = next(o["snapshot"] for o in run["outputs"] if o["path"] == JSON)
    groups = read(root / snapshot)["groups"]
    counts = [g["acceptable_count"] for g in groups]
    if counts != [0,36,0,0]:
        raise ValueError(f"Unexpected group counts: {counts}")
    scope = "九单元四网格算例，从 z0 独立生成单坐标一步候选。λ=1024、512，每个权重有局部和跨网格两组，每组36个候选。"
    claim = call("gp_record_claim", kind="numerically_checked", run_ids=[rid], scope=scope,
                 claim=f"依次按权重 1024、512 和策略局部、跨网格，四组可接受候选数为 {counts}。")
    cid = claim["claim_id"]
    lines = ["# 阶段三　一步搬移对照", "", origin, "", scope, "",
             f"Moonshine 运行 {rid}，返回码 0。通过 {len(audit['checks'])} 项预声明检查。结论记录 {cid}。", ""]
    if independent:
        lines += ["| λ | 策略 | 候选数 | 可接受数 | 最低候选 F | 并列最低数 | 起点 F | 提交后 F |",
                  "|---:|---|---:|---:|---:|---:|---:|---:|"]
        for g in groups:
            label = {"local":"局部", "cross":"跨网格"}[g["strategy"]]
            lines.append(f"| {g['weight']} | {label} | {g['evaluated']} | {g['acceptable_count']} | {g['min_candidate_F']:g} | {g['min_count']} | {g['initial_F']:g} | {g['committed_F']:g} |")
        action = groups[1]["action"]
        lines += ["",f"唯一提交的一步在 λ=1024 跨网格组：单元 {action['cell']}，{action['axis']} 坐标由 1 移到 {action['target']:g}。"]
    else:
        lines += ["## 四组实测汇总", "", "以下数据取自此次通过审计的 JSON 快照。", "",
                  "```json", json.dumps(groups, indent=2, ensure_ascii=False), "```"]
    lines += ["", "## 为什么一步会被接受", "",
              "局部移动 ±0.25 后，单元仍完全位于左下网格。密度惩罚 P 保持 1/256，线长增加 0.25，两种权重均拒绝。",
              "", "沿任一轴将坐标移至 3.5 时，半个单元面积进入相邻网格，P 降到 1/1024，W 增至 2.5。坐标移至 4 时，左下网格密度降到阈值 1/2，P 为零，W 增至 3。",
              "", "λ=1024 时，上述两类动作分别使目标从 4 降至 3.5、3。每类均有九个单元和两条轴可选，共 18 种。因此 36 个候选均下降，其中 18 个并列最低。λ=512 时，两类动作的目标均为 3，高于起点的 2。",
              "", "每组从同一起点独立评价 36 次，最多提交一步。只有高权重跨网格组提交了一步。剩余八个单元仍重合；这一轮未评测多步收敛、合法化或 ISPD2005 性能。"]
    body = "\n".join(lines)+"\n"
    report = root / "reports/stage3_moves.md"
    if report.exists():
        report.with_name("stage3_moves_before_"+rid+".md").write_bytes(report.read_bytes())
    report.write_text(body, encoding="utf-8")
    if report.read_text(encoding="utf-8") != body:
        raise IOError("Report readback failed")
    stage = call("gp_stage_report", title="阶段三　局部与跨网格一步搬移", run_ids=[rid], claim_ids=[cid],
                 next_steps=["在更多初始位置和网表上检验跨网格候选的接受条件。"])
    if stage["status"] != "written_and_read_back" or not stage["all_numerical_checks_passed"]:
        raise RuntimeError(str(stage))
    narrative = (root / stage["path"]).read_text(encoding="utf-8")
    if rid not in narrative or cid not in narrative:
        raise IOError("Stage report did not include the run and claim.")
    print(json.dumps(dict(status="PASS", run_id=rid, claim_id=cid, report=str(report),
                          stage_report=stage["path"]), ensure_ascii=False))


if __name__ == "__main__":
    execute(Path("moonshine-home").resolve())
