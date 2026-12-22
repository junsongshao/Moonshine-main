"""In the Moonshine checkout, run: python run_stage5.py"""
import csv
import hashlib
import json
import sys
from functools import lru_cache
from itertools import product
from pathlib import Path

RUN4 = "run-a4ead73ece6c45cc"
STARTS = {"A": 1.0, "B": 1.25}
POLICIES = ("local", "cross", "combined")
WEIGHTS = (1024, 512)
# Formal stage 4 reference supplied by the user: accepted, lowest, committed.
FIRST = {
    ("A",1024): ((0,4.25,4), (36,3,3)),
    ("A",512): ((0,2.25,2), (0,3,2)),
    ("B",1024): ((18,8.25,8.25),(36,7.25,7.25)),
    ("B",512): ((18,6.25,6.25),(0,7.25,6.5)),
}
EPS = 1e-12
LIMIT = 100
CSV = "reports/stage5_trajectory.csv"
RESULT = "reports/stage5_multistep.json"


@lru_cache(maxsize=2048)
def physical(z):
    wire = sum(abs(p + 0.5 - 1.5) for p in z)
    area = [0.0]*4
    for x,y in zip(z[::2],z[1::2]):
        for i,(bx,by) in enumerate(product((0,4),repeat=2)):
            dx = max(0, min(x+1,bx+4) - max(x,bx))
            dy = max(0, min(y+1,by+4) - max(y,by))
            area[i] += dx*dy
    return wire, sum(max(0,a/16-0.5)**2 for a in area)


@lru_cache(maxsize=2048)
def tile_model(z):
    # Independent check on the quarter grid. Count the 16 tiles of every cell.
    q = tuple(round(4*x) for x in z)
    if any(x != k/4 or not 0 <= k <= 28 for x,k in zip(z,q)):
        raise ValueError("State outside the quarter grid or chip")
    counts = [0]*4
    for x,y in zip(q[::2],q[1::2]):
        for dx,dy in product(range(4),repeat=2):
            counts[2*((x+dx)//16)+(y+dy)//16] += 1
    return sum(abs(k-4) for k in q)/4, sum(max(0,n-128)**2 for n in counts)/65536


def candidates(z,policy):
    for axis_index,x in enumerate(z):
        local = {x-0.25,x+0.25} if policy in ("local","combined") else set()
        cross = set()
        if policy in ("cross","combined"):
            boundary, size = 4, 1
            cross.add(boundary-size/2)
            if x < boundary:
                cross.add(boundary)
            if x+size > boundary:
                cross.add(boundary-size)
        for t in sorted(local | cross):
            if t != x and 0 <= t <= 7:
                yield axis_index,t,z[:axis_index]+(t,)+z[axis_index+1:]


def rank(z,policy,lam,model):
    w,p = model(z)
    f0 = w+lam*p
    scores = []
    for j,t,new in candidates(z,policy):
        w1,p1 = model(new)
        scores.append((w1+lam*p1,j,t,new))
    best = min(scores)
    return scores,best,sum(s[0]<f0-EPS for s in scores)


def run_experiment():
    rows, summaries = [], []
    matched = 0
    for (label,start),lam,policy in product(STARTS.items(),WEIGHTS,POLICIES):
        z = (start,)*18
        initial_w,initial_p = physical(z)
        initial = initial_w+lam*initial_p
        total_evals = 0
        for k in range(LIMIT+1):
            scores,best,accepted = rank(z,policy,lam,physical)
            f,j,t,new = best
            w,p = physical(z)
            old = w+lam*p
            total_evals += len(scores)
            move = accepted > 0 and k < LIMIT
            if k == 0 and policy != "combined":
                ref = FIRST[label,lam][POLICIES.index(policy)]
                if len(scores)!=36 or (accepted,f,f if move else old)!=ref:
                    raise ValueError(f"First step differs from stage 4: {(label,lam,policy)}")
                matched += 1
            stop = "" if move else ("no_descent" if not accepted else "step_limit")
            rows.append(dict(start=label,weight=lam,policy=policy,round=k+1,
                             cell=j//2+1 if move else "",axis="xy"[j%2] if move else "",
                             target=t if move else "",W=w,P=p,F=old,evals=len(scores),
                             improving=accepted,best_candidate_F=f,after_F=f if move else old,stop=stop))
            if not move:
                break
            z = new
        summaries.append(dict(start=label,weight=lam,policy=policy,steps=k,evaluations=total_evals,
                              initial_F=initial,final_F=old,final_W=w,final_P=p,final_cells=z,stop=stop))
    Path("reports").mkdir(exist_ok=True)
    with open(CSV,"w",encoding="utf-8",newline="") as h:
        writer = csv.DictWriter(h,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    # Reconstruct every accepted move and every stop from the saved CSV.
    with open(CSV,encoding="utf-8",newline="") as h:
        replay = iter(csv.DictReader(h))
        for s in summaries:
            label,lam,policy = s["start"],s["weight"],s["policy"]
            z = (STARTS[label],)*18
            evals = 0
            for k in range(s["steps"]+1):
                r = next(replay)
                scores,best,accepted = rank(z,policy,lam,tile_model)
                f,j,t,new = best
                w,p = tile_model(z)
                old = w+lam*p
                fields = (r["start"],int(r["weight"]),r["policy"],int(r["round"]),int(r["evals"]),
                          int(r["improving"]),float(r["best_candidate_F"]),float(r["W"]),float(r["P"]),float(r["F"]))
                if fields!=(label,lam,policy,k+1,len(scores),accepted,f,w,p,old):
                    raise ValueError(f"Replay differs in {label}, {lam}, {policy}, round {k+1}")
                evals += len(scores)
                if r["stop"]:
                    expected_stop = "no_descent" if not accepted else "step_limit"
                    if (k!=s["steps"] or r["stop"]!=expected_stop or r["stop"]!=s["stop"] or
                        (accepted and k!=LIMIT) or float(r["after_F"])!=old or r["cell"] or r["axis"] or r["target"]):
                        raise ValueError("Invalid terminal row")
                else:
                    if (not f<old-EPS or (int(r["cell"]),r["axis"],float(r["target"]),float(r["after_F"]))
                            != (j//2+1,"xy"[j%2],t,f)):
                        raise ValueError("Invalid selected move")
                    z = new
            if z!=s["final_cells"] or evals!=s["evaluations"] or old!=s["final_F"]:
                raise ValueError("Final state differs")
        if next(replay,None) is not None:
            raise ValueError("Extra CSV rows")
    obj = dict(trajectories=len(summaries),stage4_groups_matched=matched,independent_csv_replay=True,
               limit_hits=sum(s["stop"]=="step_limit" for s in summaries),groups=summaries)
    Path(RESULT).write_text(json.dumps(obj,indent=2)+"\n",encoding="utf-8")


def launch(home, local_replica=False):
    from moonshine.moonshine_constants import MoonshinePaths
    from moonshine.tools.registry import ToolRegistry
    paths = MoonshinePaths(home=home)
    root = paths.project_dir("nonsmooth-gp")
    registry = ToolRegistry(paths)
    runtime = dict(paths=paths,project_slug="nonsmooth-gp",mode="research",exposure={})
    def call(name,**kwargs):
        return registry.dispatch(name,kwargs,runtime)
    if not local_replica:
        audit4 = call("gp_audit",run_id=RUN4)
        if not audit4["numerical_checks_passed"]:
            raise ValueError("Stage 4 audit failed")
    source = Path(__file__).read_bytes()
    digest = hashlib.sha256(source).hexdigest()[:12]
    script = f"workspace/stage5_multistep_{digest}.py"
    dest = root/script
    dest.parent.mkdir(exist_ok=True,parents=True)
    if not dest.exists():
        dest.write_bytes(source)
    if dest.read_bytes()!=source:
        raise ValueError("Source file mismatch")
    expected = dict(trajectories=12,stage4_groups_matched=8,independent_csv_replay=True,limit_hits=0)
    checks = [dict(file=RESULT,pointer="/"+k,op="eq",expected=v) for k,v in expected.items()]
    run = call("gp_execute",path=script,args=["--experiment"],outputs=[CSV,RESULT],checks=checks,timeout_seconds=120)
    rid = run["run_id"]
    print("Stage 5 run:",rid,"returncode:",run["returncode"],flush=True)
    audit = call("gp_audit",run_id=rid)
    if not audit["numerical_checks_passed"] or not audit["artifact_audit_passed"]:
        raise RuntimeError(str(audit["errors"])+"\n"+run["stderr_tail"])
    snap = next(o["snapshot"] for o in run["outputs"] if o["path"]==RESULT)
    groups = json.loads((root/snap).read_text(encoding="utf-8"))["groups"]
    claim = call("gp_record_claim",kind="numerically_checked",run_ids=[rid],
                 scope="九个单位单元、四个网格、两个起点、两种权重与三种确定性候选策略。",
                 claim="12条轨迹在各自枚举的候选中停止于无严格下降步。两种单独策略的首轮计数和目标值复现阶段四八组汇总。逐轮 CSV 已用独立面积计数重放。")
    cid = claim["claim_id"]
    origin = "当前 Linux 工作区独立实现，依据用户提供的 Windows 阶段四汇总进行首轮对照。" if local_replica else "Windows 本机重新审计阶段四记录并运行独立实现的阶段五算法。"
    lines = ["# 阶段五　布局更新后的多步搬移", "", origin, "",
             "每轮从当前布局对本策略的全部候选评价原始目标 F=W+λP。选最低 F，差值小于 −1e−12 才提交；并列按单元、x/y、目标坐标升序。局部步为 ±0.25；跨网格步由单元与内部边界的位置计算半跨界及整跨界位置。单元横跨边界时允许向两侧完整移出。合用策略对两组坐标去重。", "",
             "| 起点 | λ | 策略 | 提交步数 | 候选评价总数 | 起点 F | 终点 F | 终点 W | 终点 P |",
             "|---|---:|---|---:|---:|---:|---:|---:|---:|"]
    for g in groups:
        policy = {"local":"局部","cross":"跨网格","combined":"两者合用"}[g["policy"]]
        lines.append(f"| {g['start']} | {g['weight']} | {policy} | {g['steps']} | {g['evaluations']} | {g['initial_F']:g} | {g['final_F']:g} | {g['final_W']:g} | {g['final_P']:g} |")
    lines += ["","A=(1,1)，B=(1.25,1.25)。评价数包含最后一次停机检查，不含独立回放。合用策略每轮最多评价两种策略的并集，评价预算随策略和轮数变化。", "",
              "所有轨迹的停止原因均为枚举候选中无严格下降步。每个单元的面积由矩形交叠公式求出，回放将单位单元剖分为 16 个小方块后独立计数。两次计算使用相同的候选生成规则。", "",
              f"阶段四参照 {RUN4}。本次运行 {rid}，结论 {cid}。范围仅限本例的离散搬移规则，尚待工业基准评估。"]
    body = "\n".join(lines)+"\n"
    report = root/f"reports/stage5_multistep_{rid}.md"
    report.write_text(body,encoding="utf-8")
    if report.read_text(encoding="utf-8")!=body:
        raise IOError("Report mismatch")
    stage = call("gp_stage_report",title="阶段五　九单元布局多步轨迹",run_ids=[rid],claim_ids=[cid])
    if stage["status"]!="written_and_read_back" or not stage["all_numerical_checks_passed"]:
        raise RuntimeError(str(stage))
    print("\n".join(l for l in lines if l.startswith("|")))
    out = dict(status="PASS",run_id=rid,claim_id=cid,report=str(report),stage_report=stage["path"])
    print(json.dumps(out,ensure_ascii=False))
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["--experiment"]:
        run_experiment()
    else:
        launch(Path("moonshine-home").resolve())
