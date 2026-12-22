"""Run from the Moonshine checkout: python finish_stage2.py (Python 3.10+)."""
import hashlib
import json
from pathlib import Path

from moonshine.moonshine_constants import MoonshinePaths
from moonshine.tools.registry import ToolRegistry

MAIN = "run-88c6d1682e444d9f"
FAILED = "run-4dad7c45c24b49e6"
SLUG = "nonsmooth-gp"
OUTPUT = "reports/stage2_delivery_audit.json"
SCRIPT = "workspace/stage2_delivery_audit.py"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def finish(home, main_run=MAIN):
    paths = MoonshinePaths(home=home)
    root = paths.project_dir(SLUG)
    registry = ToolRegistry(paths)
    runtime = dict(paths=paths, project_slug=SLUG, mode="research", exposure={})

    def call(tool, **args):
        return registry.dispatch(tool, args, runtime)

    if not (root / SCRIPT).is_file():
        raise FileNotFoundError(root / SCRIPT)
    if not call("gp_audit", run_id=main_run)["numerical_checks_passed"]:
        raise RuntimeError("Main run snapshot audit failed: " + main_run)
    logdir = root / "reports/gp_agent"
    main_record = read(logdir / "runs" / main_run / "run.json")
    for item in main_record["outputs"]:
        if hashlib.sha256((root / item["path"]).read_bytes()).hexdigest() != item["sha256"]:
            raise RuntimeError("Current input differs from main snapshot: " + item["path"])

    checks = [("/passed", "eq", True),
              ("/perturbation_replay_max_abs_error", "le", 1e-10),
              ("/perturbation_replay_linf_violation", "lt", 0),
              ("/deficiency_bound/max_violation", "le", 1e-12),
              ("/global_bound_lambda_384/chain_slack_max", "le", 1e-18)]
    run = call("gp_execute", path=SCRIPT, outputs=[OUTPUT], timeout_seconds=120,
               checks=[dict(file=OUTPUT, pointer=p, op=o, expected=e) for p, o, e in checks])
    rid = run["run_id"]
    audit = call("gp_audit", run_id=rid)
    print("Audit run:", rid, "returncode:", run["returncode"], flush=True)
    print(json.dumps(audit, ensure_ascii=False, indent=2))
    if not audit["numerical_checks_passed"]:
        print(run.get("stderr_tail", ""), run.get("stdout_tail", ""))
        raise SystemExit(1)

    snapshot = read(root / run["outputs"][0]["snapshot"])
    if snapshot.get("audited_run", main_run) != main_run:
        raise RuntimeError("Delivery audit referenced a different main run.")
    replay = snapshot["perturbation_replay_max_abs_error"]
    radius = snapshot["perturbation_replay_linf_violation"]
    data = read(root / "reports/stage2_coupled_objective.json")
    scope = "九单元、四网格，λ=1024。五个指定样本与种子20261125的200组扰动。"
    numeric = call("gp_record_claim", kind="numerically_checked", scope=scope,
                   claim=f"完整目标实验通过主审计，扰动重放最大误差 {replay:.8g}，最大半径超限量 {radius:.8g}。",
                   run_ids=[main_run, rid])
    proof = ("在 U=(0,3)^18 上九单元全部位于左下网格，P=1/256。"
             "W 是所有坐标到初始坐标的绝对偏差之和，除初始构型外严格为正。"
             "因此初始构型严格局部最优。λ=1024 时将一个单元移到 (4,1)，F 从4降为3。")
    derived = call("gp_record_claim", kind="derived_unreviewed", scope=scope,
                   claim="初始构型是完整18维目标的非全局严格局部极小点。",
                   derivation=proof, run_ids=[])
    threshold_proof = ("补充推导来自提供的阶段二报告。在 W≤2 时无面积移出左下网格。"
                       "在 2<W<3 时至多一个坐标越过3；若移出面积为 0<d<1，"
                       "最小代价 2+d 可由单坐标移动达到，且 P=(1−d)²/256。"
                       "使该族与初始点打平的最小权重为 min 256(2+d)/(2d−d²)，"
                       "在 d=2√2−2 取到。W≥3 时 F≥3，而临界处初始值小于3。"
                       "临界值以上同一见证严格更优，临界及以下上述分区给出全局界。")
    threshold = call("gp_record_claim", kind="derived_unreviewed",
                     scope="九个单位单元、四网格、指定锚点，λ≥0。",
                     claim="z₀ 保持全局最优的最大权重为 384+256√2。",
                     derivation=threshold_proof, run_ids=[])
    ids = [numeric["claim_id"], derived["claim_id"], threshold["claim_id"]]
    # Preserve an existing report or the supplied research draft as a version.
    dest = root / "reports/stage2_coupled_objective.md"
    base = root / "references/notes/stage2_coupled_objective.md"
    lines = ["# 阶段二本轮交付", "", scope, "", proof, "",
             "| t | W | P | F |", "|---:|---:|---:|---:|"]
    for s in data["samples"]:
        lines.append(" | ".join(str(s[k]) for k in ("t", "W_geom_netlist", "P_geom", "F_geom")))
    lines += ["", f"主运行 {main_run}。旧审计 {FAILED} 返回码1。新交付审计 {rid} 通过。",
              f"重放最大误差 {replay}，最大半径超限量 {radius}。",
              "结论记录 " + ", ".join(ids),
              "此轮由本机启动器直接调用 Moonshine 工具。数学推导待审阅。"]
    if base.exists():
        lines += ["", "## 先前研究稿（以下进度以撰写当时为准）", "", base.read_text(encoding="utf-8-sig")]
    if dest.exists():
        dest.with_name(dest.stem + "_before_" + rid + ".md").write_bytes(dest.read_bytes())
    body = "\n".join(lines) + "\n"
    temp = dest.with_suffix("." + rid + ".tmp")
    temp.write_text(body, encoding="utf-8")
    temp.replace(dest)
    if dest.read_text(encoding="utf-8") != body:
        raise IOError("Markdown readback mismatch")
    stage = call("gp_stage_report", title="阶段二完整目标与交付审计", run_ids=[main_run, rid],
                 claim_ids=ids, next_steps=["审阅 λ* 的解析证明，比较局部与跨网格候选的搬移效果。"])
    if stage["status"] != "written_and_read_back" or not stage["all_numerical_checks_passed"]:
        raise RuntimeError(str(stage))
    print(json.dumps(dict(status="PASS", main_run=main_run, delivery_run=rid, claim_ids=ids,
                          report=str(dest), stage_report=str(root / stage["path"])),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    finish(Path("moonshine-home").resolve())
