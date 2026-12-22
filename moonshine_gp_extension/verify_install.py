"""Offline acceptance through Moonshine's actual ToolRegistry, without an API key."""
import argparse
import json
import shutil
from pathlib import Path

from moonshine.agents.manager import AgentManager
from moonshine.moonshine_constants import MoonshinePaths
from moonshine.tools.registry import ToolRegistry

parser = argparse.ArgumentParser()
parser.add_argument("--home", default="moonshine-home")
parser.add_argument("--project", default="gp-extension-selftest")
options = parser.parse_args()
home = Path(options.home).resolve()
paths = MoonshinePaths(home=home)
root = paths.project_dir(options.project)
(root / "workspace").mkdir(parents=True, exist_ok=True)
source = Path(__file__).parent / "payload" / "gp_extension_acceptance.py"
dest = root / "workspace" / "gp_extension_acceptance.py"
shutil.copy2(source, dest)
registry = ToolRegistry(paths)
expected = {"gp_status", "gp_execute", "gp_audit", "gp_record_claim", "gp_stage_report"}
exposed = {s["name"] for s in registry.schemas(mode="research")}
assert expected <= exposed, "Missing GP tool schemas"
agent = AgentManager(paths).get_agent("nonsmooth-gp-researcher")
assert agent and "gp_execute" in agent.runtime_body(), "Custom agent profile not loaded"
runtime = {"paths": paths, "project_slug": options.project, "mode": "research", "exposure": {}}
call_count = 0


def call(name, **args):
    global call_count
    call_count += 1
    return registry.dispatch(name, args, runtime)


status = call("gp_status")
out = "reports/gp_extension_acceptance.json"
run = call("gp_execute", path="workspace/gp_extension_acceptance.py", outputs=[out],
           config={"purpose": "offline agent-tool acceptance", "not_a_benchmark": True},
           checks=[{"file": out, "pointer": "/passed", "op": "eq", "expected": True},
                   {"file": out, "pointer": "/sample_count", "op": "eq", "expected": 3},
                   {"file": out, "pointer": "/max_abs_error", "op": "le", "expected": 1e-12}])
audit = call("gp_audit", run_id=run["run_id"])
assert audit["numerical_checks_passed"], audit
claim = call("gp_record_claim", claim="专用工具闭环成功执行并核对三个密度样本",
             scope="离线工具验收，不证明研究创新、API自主性或工业性能",
             kind="numerically_checked", run_ids=[run["run_id"]])
report = call("gp_stage_report", title="改造后 Agent 离线工具验收", run_ids=[run["run_id"]],
              claim_ids=[claim["claim_id"]], next_steps=["在用户 Windows 上安装验收", "使用现有 DeepSeek 配置评估真实多轮研究表现"])
result = {"status": "PASS", "agent_loaded": agent.slug, "native_tools": sorted(expected),
          "tool_dispatch_calls": call_count, "model_api_calls": 0,
          "run_id": run["run_id"], "script_returncode": run["returncode"],
          "checks_passed": sum(c["passed"] for c in audit["checks"]),
          "report": report, "project_root": str(root)}
print(json.dumps(result, ensure_ascii=False, indent=2))
