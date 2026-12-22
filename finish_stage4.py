"""Run from the Moonshine checkout: python finish_stage4.py"""
import csv
import hashlib
import json
import math
from collections import defaultdict
from itertools import product
import re
from pathlib import Path

from moonshine.moonshine_constants import MoonshinePaths
from moonshine.tools.registry import ToolRegistry

CSV = "reports/stage4_cross_grid.csv"
JSON = "reports/stage4_cross_grid.json"
SCRIPT = "workspace/stage4_cross_grid.py"
BASELINE = "run-39403a89da3d4f08"
BASE_HASH = "80a322b756cb85f2e458443bc8d5e96164c939ee9d0acb99fa247715766f3a2d"
EPS = 1e-12


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def leaves(node, path=()):
    if isinstance(node, dict):
        children = node.items()
    elif isinstance(node, list):
        children = enumerate(node)
    else:
        yield path, node
        return
    for key, value in children:
        yield from leaves(value, path + (str(key),))


def checks_for(dry):
    """Resolve actual JSON pointers against the successful dry output before execution."""
    checks = []
    entries = list(leaves(dry))
    aliases = {
        "missing_count": ("missing_rows", "missing_key_count", "n_missing"),
        "compared_count": ("rows_compared", "compared_rows", "compared"),
        "acceptable_mismatch_count": ("accept_mismatch_count", "acceptance_mismatch_count", "acc_mismatch"),
        "valid_count": ("valid", "valid_candidates", "valid_candidate_count"),
        "hash_matches_recorded": ("hash_ok", "csv_hash_matches_recorded"),
    }
    def add(suffix, expected, op="eq", within=None):
        parts = tuple(suffix.split("/"))
        matches = [(p,v) for p,v in entries if p[-len(parts):] == parts and (not within or within in p)]
        direct = [(p,v) for p,v in matches if p == parts]
        if direct:
            matches = direct
        if not matches:
            alternatives = set(aliases.get(suffix, ())) | {suffix.lower()}
            matches = [(p,v) for p,v in entries if p and p[-1].lower() in alternatives
                       and (not within or within in p) and isinstance(v,(int,float))]
        if not matches:
            keys = sorted({p[-1] for p,v in entries if p and (not within or within in p)})
            raise ValueError(f"Missing check {suffix!r} in {within or 'dry JSON'}; available fields: {keys}")
        for path, value in matches:
            if op == "eq":
                ok = value == expected and isinstance(value, bool) == isinstance(expected, bool)
            else:
                ok = not isinstance(value, bool) and isinstance(value, (float,int)) and 0 <= value <= expected
            if not ok:
                raise ValueError(f"Dry check failed at {path}: {value!r}, expected {op} {expected!r}")
            pointer = "/" + "/".join(x.replace("~","~0").replace("/","~1") for x in path)
            checks.append(dict(file=JSON, pointer=pointer, op=op, expected=expected))
        return len(matches)

    add("passed",True)
    add("row_count",288)
    add("missing_count",0)
    # The duplicate counter has no fixed name. The CSV check below always
    # validates the complete candidate set, even if no JSON counter exists.
    for key in ("duplicate_count", "duplicates", "duplicate_key_count",
                "duplicate_row_count", "duplicate_rows", "duplicates_count", "dup_count"):
        value = dry.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            add(key, 0)
    for name in ("csv_readback_max_abs_error","csv_start_F_recovery_max_abs_error",
                 "start_F0_layout_vs_csv_max_abs_error","csv_local_F_minus_W_spread_max"):
        add(name, EPS, "le")
    for name, expected, op in (("compared_count",144,"eq"),("acceptable_mismatch_count",0,"eq"),
                               ("max_abs_F_error",EPS,"le"),("max_abs_P_error",EPS,"le"),
                               ("hash_matches_recorded",True,"eq")):
        add(name, expected, op, "stage3_compare")
    for name, expected, op in (("valid_count",36,"eq"),("max_half_overlap_deviation",EPS,"le")):
        if add(name, expected, op, "per_start") != 2:
            raise ValueError("Expected generator diagnostics for both starts: "+name)
    return checks


def from_csv(path):
    grouped = defaultdict(list)
    seen = set()
    raw_cells = set()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        names = {name.strip().lower():name for name in reader.fieldnames}
        def column(*choices):
            for key in choices:
                if key in names:
                    return names[key]
            raise ValueError(f"Missing {choices} in CSV header {list(names)}")

        origin = column("start","start_label","start_id","start_name","start_tag","start_coord","start_value")
        weight = column("lambda","lam","weight","λ")
        strategy = column("strategy","method","policy","move_strategy")
        score = column("f","f_candidate","f_total")
        change = column("delta_f","df","delta","deltaf")
        cell_key = column("cell", "cell_id", "cell_index", "cell_idx", "cell_name", "moved_cell", "movable_cell", "instance", "instance_id", "i")
        axis_key = column("axis", "move_axis", "moved_axis", "direction_axis")
        def optional(*choices):
            return next((names[k] for k in choices if k in names), None)
        target_key = optional("target", "target_coord", "target_coordinate", "target_value",
                              "new_coord", "coord_after", "new_coordinate", "target_position", "to_coord", "target_axis_coord", "axis_target", "new_value", "coord", "to")
        shift_key = optional("displacement", "step", "delta_coord_value", "signed_displacement", "move", "disp", "shift", "delta_coord", "signed_step", "move_delta", "delta")
        if shift_key == change:
            shift_key = None
        coordinate_keys = {axis: optional("target_"+axis, "new_"+axis, axis+"_new", axis+"_after", axis)
                           for axis in ("x","y")}
        for row in reader:
            start = row[origin].strip().lower().replace("p",".")
            if "1.25" in start or start in ("b","start_b"):
                label = "B"
            elif "1.0" in start or start in ("1","a","start_a","(1, 1)","(1,1)"):
                label = "A"
            else:
                raise ValueError("Unrecognized start: "+start)
            lam = float(row[weight])
            mode = row[strategy].strip().lower()
            if mode == "cross":
                mode = "cross_grid"
            axis = row[axis_key].strip().lower()
            cell = re.fullmatch(r"(?:cell[ _-]*)?(\d+)", row[cell_key].strip(), re.IGNORECASE)
            if axis not in coordinate_keys or cell is None:
                raise ValueError(f"Unexpected cell/axis: {row[cell_key]}, {row[axis_key]}")
            cell_id = int(cell.group(1))
            raw_cells.add(cell_id)
            start_coord = 1.0 if label == "A" else 1.25
            coord_key = target_key or coordinate_keys[axis]
            if coord_key:
                target = float(row[coord_key])
            elif shift_key:
                target = start_coord + float(row[shift_key])
            else:
                raise ValueError(f"Cannot read candidate coordinate or displacement from {list(names)}")
            identity = (label, lam, mode, cell_id, axis, target)
            if identity in seen:
                raise ValueError(f"Duplicate CSV candidate: {identity}")
            seen.add(identity)
            key = (label,lam,mode)
            score_value, delta = float(row[score]),float(row[change])
            if not all(map(math.isfinite,(score_value,delta))):
                raise ValueError(f"Nonfinite score for {key}")
            grouped[key].append((score_value,delta))
    if raw_cells not in (set(range(9)), set(range(1,10))):
        raise ValueError(f"Expected nine indexed cells, got {sorted(raw_cells)}")
    expected = set()
    for label, lam, mode in product(("A","B"), (512,1024), ("local","cross_grid")):
        base = 1 if label == "A" else 1.25
        targets = (base-0.25,base+0.25) if mode == "local" else (3.5,4.0)
        expected.update((label,lam,mode,cell,axis,t) for cell,axis,t in product(raw_cells,("x","y"),targets))
    if seen != expected:
        raise ValueError(f"CSV candidate set differs: missing={len(expected-seen)}, unexpected={len(seen-expected)}")
    rows = []
    for start in ("A","B"):
        for lam in (1024,512):
            for strategy in ("local","cross_grid"):
                block = grouped.pop((start,lam,strategy),[])
                initial = (0 if start == "A" else 4.5) + lam/256
                if len(block) != 36 or any(abs(f-d-initial) > EPS for f,d in block):
                    raise ValueError(f"Candidate count or initial F mismatch: {start} {lam} {strategy}")
                accepted = [f for f,d in block if d < -EPS]
                rows.append((start, lam, strategy, len(block), len(accepted), min(f for f,d in block),
                             initial, min(accepted,default=initial)))
    if grouped:
        raise ValueError("Unknown groups: "+str(list(grouped)))
    return rows


def run(home):
    paths = MoonshinePaths(home=home)
    root = paths.project_dir("nonsmooth-gp")
    registry = ToolRegistry(paths)
    runtime = dict(paths=paths, project_slug="nonsmooth-gp", mode="research", exposure={})
    def call(name, **args):
        return registry.dispatch(name,args,runtime)

    if hashlib.sha256((root/"reports/stage3_moves.csv").read_bytes()).hexdigest() != BASE_HASH:
        raise ValueError("Stage 3 CSV differs from the audited baseline.")
    if not (root/SCRIPT).is_file():
        raise FileNotFoundError(root/SCRIPT)
    dry_json = root/"reports/_dryrun_stage4.json"
    print("Stage 4 launcher v2 - checking dry-run CSV and JSON", flush=True)
    from_csv(dry_json.with_suffix(".csv"))
    checks = checks_for(load(dry_json))
    print("Predeclared checks:",len(checks),flush=True)
    run = call("gp_execute",path=SCRIPT,outputs=[CSV,JSON],checks=checks,timeout_seconds=120)
    rid = run["run_id"]
    print("Stage 4 run:",rid,"returncode:",run["returncode"],flush=True)
    audit = call("gp_audit",run_id=rid)
    if run["returncode"] != 0 or not (audit["artifact_audit_passed"] and audit["numerical_checks_passed"]):
        raise RuntimeError(str(audit["errors"])+"\n"+run["stderr_tail"]+"\n"+run["stdout_tail"])
    outputs = {o["path"]:root/o["snapshot"] for o in run["outputs"]}
    data = load(outputs[JSON])
    rows = from_csv(outputs[CSV])
    expected = [(0,4.25,4),(36,3,3),(0,2.25,2),(0,3,2),
                (18,8.25,8.25),(36,7.25,7.25),(18,6.25,6.25),(0,7.25,6.5)]
    for row, (count, low, final) in zip(rows, expected):
        if row[4] != count or abs(row[5]-low) > EPS or abs(row[7]-final) > EPS:
            raise ValueError(f"Formal CSV group differs from the successful dry run: {row}")
    scope = "九个单位单元、四个网格，起点 A=(1,1) 与 B=(1.25,1.25)，λ=1024 和 512。每种策略独立评价36个单坐标候选，最多提交一步。"
    b = [r for r in rows if r[0]=="B"]
    summary = "起点 B 按 λ=1024 局部、跨网格，λ=512 局部、跨网格排序，可接受数为 " + str([r[4] for r in b]) + "，对应提交后目标值为 " + str([r[-1] for r in b]) + "。"
    claim = call("gp_record_claim",kind="numerically_checked",claim=summary,scope=scope,run_ids=[rid])
    cid = claim["claim_id"]
    lines = ["# 阶段四　从布局几何生成跨网格候选","",scope,"",summary,"",
             "沿每个坐标轴，设相邻网格的分界为 g，单元在该轴的尺寸为 s。半个单元跨界时下边坐标为 g−s/2；整个单元跨界时按方向取 g 或 g−s。生成器检验芯片边界与相邻网格，将有效候选交给原始目标 W+λP 评价。","",
             "| 起点 | λ | 策略 | 评价数 | 可接受 | 最低候选 F | 起点 F | 提交后 F |",
             "|---|---:|---|---:|---:|---:|---:|---:|"]
    for a,l,m,n,k,low,f0,end in rows:
        lines.append(f"| {a} | {l} | {m} | {n} | {k} | {low:g} | {f0:g} | {end:g} |")
    lines.extend(["","各组独立从指定起点评价。局部移动保持网格密度；起点 B 的负向局部步可缩短线长。跨网格移动改变单元与网格的交叠面积，是否接受取决于线长代价和密度收益。","",
                  f"阶段三对照 {BASELINE}。正式运行 {rid}。结论 {cid}。数值审计通过 {len(audit['checks'])} 项。"])
    for key in ("stage3_compare","cross_grid_generator"):
        lines.extend(["", "## "+key,"","```json",json.dumps(data[key],indent=2,ensure_ascii=False),"```"])
    lines.extend(["","## 正式运行日志","","```text",(root/run["record"]).with_name("stdout.log").read_text(encoding="utf-8").strip(),"```"])
    body = "\n".join(lines)+"\n"
    report = root/"reports/stage4_cross_grid.md"
    if report.exists():
        report.with_name("stage4_cross_grid_before_"+rid+".md").write_bytes(report.read_bytes())
    temp = report.with_suffix("."+rid+".tmp")
    temp.write_text(body,encoding="utf-8")
    temp.replace(report)
    if report.read_text(encoding="utf-8") != body:
        raise IOError("Experiment report readback failed")
    stage = call("gp_stage_report",title="阶段四　两起点跨网格候选对照",run_ids=[rid],claim_ids=[cid])
    stagepath = root/stage["path"]
    saved = stagepath.read_text(encoding="utf-8")
    if stage["status"] != "written_and_read_back" or not stage["all_numerical_checks_passed"] or any(x not in saved for x in (rid,cid)):
        raise IOError("Stage report readback failed")
    print("\n".join(line for line in lines if line.startswith("|")))
    print(json.dumps(dict(status="PASS",run_id=rid,claim_id=cid,report=str(report),stage_report=str(stagepath)),ensure_ascii=False))


if __name__ == "__main__":
    run(Path("moonshine-home").resolve())
