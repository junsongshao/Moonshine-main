"""Evidence tools for a Moonshine nonsmooth placement research agent.

These tools check execution and artifact consistency. They do not prove
mathematics, benchmark validity, novelty, or the honesty of arbitrary code.
Only the Python standard library is required.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

VERSION = "0.1.0"
ID_RE = re.compile(r"^[a-z]+-[0-9a-f]{16}$")
PROTECTED = {"workspace/problem.md", "workspace/blueprint.md",
             "workspace/blueprint_verified.md", "workspace/scratchpad.md"}


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _hash(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _root(runtime):
    slug = str(runtime.get("project_slug") or "").strip()
    if not slug:
        raise ValueError("An active Moonshine project is required")
    return runtime["paths"].project_dir(slug).resolve()


def _path(root, value, *, must_exist=False, writable=False):
    raw = str(value or "").strip()
    if not raw or "\x00" in raw:
        raise ValueError("A nonempty project-relative path is required")
    p = Path(raw)
    p = p.resolve() if p.is_absolute() else (root / p).resolve()
    if p == root or root not in p.parents:
        raise ValueError("Path must be a file inside the active project")
    rel = p.relative_to(root).as_posix()
    # Existing Moonshine canonical files remain under Moonshine management.
    if writable and (rel.lower().startswith("memory/") or rel.lower() in PROTECTED):
        raise ValueError("This is a Moonshine-managed path; use an ordinary work file")
    if must_exist and not p.is_file():
        raise FileNotFoundError(rel)
    return p


def _base(root):
    p = root / "reports" / "gp_agent"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2,
                              allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)


def _load(path):
    def invalid_constant(x):
        raise ValueError("Nonfinite JSON value: " + x)
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"),
                       parse_constant=invalid_constant)
    def finite(x):
        if isinstance(x, float) and not math.isfinite(x):
            raise ValueError("Nonfinite JSON number")
        if isinstance(x, dict):
            for v in x.values():
                finite(v)
        elif isinstance(x, list):
            for v in x:
                finite(v)
    finite(value)
    return value


def _id(prefix):
    return prefix + "-" + uuid.uuid4().hex[:16]


def _record_path(root, run_id):
    if not ID_RE.fullmatch(str(run_id)) or not str(run_id).startswith("run-"):
        raise ValueError("Invalid run ID")
    return _base(root) / "runs" / str(run_id) / "run.json"


def _pointer(value, pointer):
    if pointer == "":
        return value
    if not str(pointer).startswith("/"):
        raise ValueError("Use a JSON Pointer such as /metrics/max_error")
    for token in pointer[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        value = value[int(token)] if isinstance(value, list) else value[token]
    return value


def _compare(actual, op, expected):
    if op == "eq":
        # Prevent bools being silently treated as the numbers 0 and 1.
        if isinstance(actual, bool) != isinstance(expected, bool):
            return False
        return actual == expected
    if isinstance(actual, bool) or isinstance(expected, bool):
        return False
    if not isinstance(actual, (int, float)) or not isinstance(expected, (int, float)):
        return False
    if not math.isfinite(actual) or not math.isfinite(expected):
        return False
    return {"le": lambda: actual <= expected, "lt": lambda: actual < expected,
            "ge": lambda: actual >= expected, "gt": lambda: actual > expected}[op]()


def _fingerprint(path):
    if not path.is_file():
        return None
    stat = path.stat()
    return {"sha256": _hash(path), "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns}


def gp_status(runtime):
    """Get compact project context without repeatedly crawling the workspace."""
    root = _root(runtime)
    base = _base(root)
    records = sorted((base / "runs").glob("run-*/run.json"),
                     key=lambda p: p.stat().st_mtime, reverse=True)[:6]
    runs = []
    for p in records:
        try:
            r = _load(p)
            runs.append({k: r.get(k) for k in
                         ["run_id", "script", "execution_status", "returncode", "finished_at"]})
        except (ValueError, OSError) as exc:
            runs.append({"path": str(p.relative_to(root)), "error": str(exc)})
    claims_path = base / "claims.jsonl"
    claims = []
    if claims_path.exists():
        for line in claims_path.read_text(encoding="utf-8").splitlines()[-8:]:
            try:
                c = json.loads(line)
                claims.append({k: c.get(k) for k in ["claim_id", "kind", "claim", "scope", "run_ids"]})
            except ValueError:
                claims.append({"error": "Invalid claim record; inspect claims.jsonl"})
    goal_path = root / "workspace" / "gp_agent_goal.json"
    return {"status": "ok", "extension_version": VERSION, "project_root": str(root),
            "goal": _load(goal_path) if goal_path.is_file() else None,
            "recent_runs": runs, "recent_claims": claims,
            "legacy_reports_to_inspect": [str(p.relative_to(root)) for p in
                sorted((root / "reports").glob("*.md"))[-10:]],
            "workspace_scripts": [str(p.relative_to(root)) for p in
                sorted((root / "workspace").glob("*.py"))[:12]],
            "reports": [str(p.relative_to(root)) for p in
                        sorted((base / "stages").glob("*.md"))[-4:]],
            "notice": "Execution records and claim labels are evidence bookkeeping, not proofs."}


def gp_execute(runtime, path, outputs, args=None, checks=None, config=None,
               timeout_seconds=90):
    """Execute one short project-local experiment and snapshot its evidence."""
    root = _root(runtime)
    script = _path(root, path, must_exist=True)
    if script.suffix.lower() != ".py":
        raise ValueError("Only project-local .py scripts are supported")
    if not isinstance(outputs, list) or not 1 <= len(outputs) <= 16:
        raise ValueError("Declare between 1 and 16 output files")
    out_paths = [_path(root, p, writable=True) for p in outputs]
    if len(set(out_paths)) != len(out_paths):
        raise ValueError("Output paths must be unique")
    evidence_root = _base(root)
    if any(evidence_root == p or evidence_root in p.parents for p in out_paths):
        raise ValueError("Experiments must not declare the evidence ledger as an output")
    if script in out_paths:
        raise ValueError("The experiment script cannot be its own output")
    argv = list(args or [])
    if any(not isinstance(a, str) or "\x00" in a for a in argv):
        raise ValueError("args must contain ordinary strings")
    checks = list(checks or [])
    output_names = {str(p.relative_to(root).as_posix()) for p in out_paths}
    normalized_checks = []
    for c in checks:
        if not isinstance(c, dict):
            raise ValueError("Each check must be an object")
        q = _path(root, c.get("file"), writable=True).relative_to(root).as_posix()
        if q not in output_names or not q.lower().endswith(".json"):
            raise ValueError("Checks must refer to a declared JSON output")
        if c.get("op") not in {"eq", "le", "lt", "ge", "gt"} or "expected" not in c:
            raise ValueError("Invalid check operator or missing expected value")
        if not isinstance(c.get("pointer"), str):
            raise ValueError("A check requires a JSON pointer")
        normalized_checks.append({"file": q, "pointer": c["pointer"],
                                  "op": c["op"], "expected": c["expected"]})
    # Configuration is declared metadata, not a claim that arbitrary code used it.
    declared = json.loads(json.dumps(config or {}, ensure_ascii=False, allow_nan=False))
    timeout = max(1, min(120, int(timeout_seconds)))
    run_id = _id("run")
    run_dir = evidence_root / "runs" / run_id
    run_dir.mkdir(parents=True)
    shutil.copy2(script, run_dir / "source.py")
    before = {p: _fingerprint(p) for p in out_paths}
    record = {"schema_version": 1, "run_id": run_id, "started_at": _utc(),
              "script": script.relative_to(root).as_posix(),
              "source_snapshot": (run_dir / "source.py").relative_to(root).as_posix(),
              "source_sha256": _hash(run_dir / "source.py"), "args": argv,
              "declared_config": declared, "checks": normalized_checks,
              "python_executable": sys.executable, "python_version": sys.version,
              "timeout_seconds": timeout, "execution_status": "running", "outputs": []}
    _json(run_dir / "run.json", record)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["MOONSHINE_GP_CONFIG_JSON"] = json.dumps(declared, ensure_ascii=False)
    env["MOONSHINE_GP_RUN_DIR"] = str(run_dir)
    start = time.perf_counter()
    try:
        cp = subprocess.run([sys.executable, str(script)] + argv, cwd=str(root),
                            env=env, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=timeout,
                            shell=False)
        status = "ok" if cp.returncode == 0 else "failed"
        returncode, stdout, stderr = cp.returncode, cp.stdout, cp.stderr
    except subprocess.TimeoutExpired as exc:
        def decode(x):
            return x.decode("utf-8", errors="replace") if isinstance(x, bytes) else (x or "")
        status, returncode = "timeout", None
        stdout, stderr = decode(exc.stdout), decode(exc.stderr)
    except OSError as exc:
        status, returncode, stdout, stderr = "failed", None, "", str(exc)
    record.update(execution_status=status, returncode=returncode,
                  wall_seconds=time.perf_counter() - start, finished_at=_utc(),
                  source_unchanged_during_run=script.is_file() and
                  _hash(script) == record["source_sha256"])
    (run_dir / "stdout.log").write_text(stdout, encoding="utf-8")
    (run_dir / "stderr.log").write_text(stderr, encoding="utf-8")
    for index, out in enumerate(out_paths):
        after = _fingerprint(out)
        info = {"path": out.relative_to(root).as_posix(), "exists": after is not None,
                "fresh": after is not None and after != before[out]}
        if after is not None:
            snap = run_dir / ("output_%02d" % index + out.suffix)
            shutil.copy2(out, snap)
            info.update(sha256=_hash(snap), size_bytes=snap.stat().st_size,
                        snapshot=snap.relative_to(root).as_posix())
        record["outputs"].append(info)
    _json(run_dir / "run.json", record)
    return {"status": status, "run_id": run_id, "returncode": returncode,
            "wall_seconds": record["wall_seconds"], "outputs": record["outputs"],
            "stdout_tail": stdout[-2500:], "stderr_tail": stderr[-2500:],
            "record": str((run_dir / "run.json").relative_to(root)),
            "notice": "Execution completed is not a numerical-check pass. Call gp_audit."}


def gp_audit(runtime, run_id):
    """Recompute snapshot hashes and execute explicit result checks."""
    root = _root(runtime)
    record_path = _record_path(root, run_id)
    record = _load(record_path)
    errors, warnings, checked = [], [], []
    if record.get("execution_status") != "ok" or record.get("returncode") != 0:
        errors.append("The experiment did not exit successfully")
    if not record.get("source_unchanged_during_run", False):
        errors.append("The top-level script changed during execution")
    source = _path(root, record["source_snapshot"], must_exist=True)
    if _hash(source) != record["source_sha256"]:
        errors.append("Source snapshot hash mismatch")
    snapshots = {}
    for info in record.get("outputs", []):
        name = info["path"]
        if not info.get("exists") or not info.get("fresh"):
            errors.append("Missing or stale output: " + name)
            continue
        try:
            snapshot = _path(root, info["snapshot"], must_exist=True)
            if _hash(snapshot) != info["sha256"]:
                errors.append("Output snapshot hash mismatch: " + name)
                continue
            if snapshot.suffix.lower() == ".json":
                snapshots[name] = _load(snapshot)
            current = _path(root, name)
            if not current.is_file() or _hash(current) != info["sha256"]:
                warnings.append("Current output changed; audit uses the saved run snapshot: " + name)
        except (ValueError, KeyError, OSError) as exc:
            errors.append(name + ": " + str(exc))
    if not record.get("outputs"):
        errors.append("No declared outputs")
    for c in record.get("checks", []):
        try:
            actual = _pointer(snapshots[c["file"]], c["pointer"])
            passed = _compare(actual, c["op"], c["expected"])
            checked.append(dict(c, actual=actual, passed=bool(passed)))
            if not passed:
                errors.append("Result check failed: " + c["file"] + c["pointer"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            errors.append("Cannot evaluate result check: " + str(exc))
    numerical_pass = not errors and bool(checked) and all(c["passed"] for c in checked)
    result = {"run_id": run_id, "audited_at": _utc(), "artifact_audit_passed": not errors,
              "numerical_checks_passed": numerical_pass, "checks": checked,
              "errors": errors, "warnings": warnings,
              "notice": "Checks concern these saved outputs only, not a mathematical proof or benchmark claim."}
    _json(record_path.parent / "audit.json", result)
    return result


def gp_record_claim(runtime, claim, scope, kind="hypothesis", run_ids=None,
                    derivation="", supersedes=None):
    """Record a scoped claim; numerical labels require passing checks."""
    root = _root(runtime)
    if kind not in {"hypothesis", "derived_unreviewed", "numerically_checked"}:
        raise ValueError("Unsupported claim kind")
    if not str(claim).strip() or not str(scope).strip():
        raise ValueError("A nonempty claim and explicit scope are required")
    run_ids = list(run_ids or [])
    if kind == "derived_unreviewed" and not str(derivation).strip():
        raise ValueError("A derivation is required; the label remains unreviewed")
    if kind == "numerically_checked":
        if not run_ids:
            raise ValueError("Numerical claims require actual run IDs")
        for run_id in run_ids:
            if not gp_audit(runtime, run_id)["numerical_checks_passed"]:
                raise ValueError("The referenced run has no passing numerical checks: " + run_id)
    else:
        for run_id in run_ids:
            _load(_record_path(root, run_id))
    item = {"claim_id": _id("claim"), "created_at": _utc(), "claim": str(claim),
            "scope": str(scope), "kind": kind, "run_ids": run_ids,
            "derivation": str(derivation), "supersedes": list(supersedes or [])}
    ledger = _base(root) / "claims.jsonl"
    with ledger.open("a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n")
    return dict(item, notice="Label validity is checked; semantic truth and novelty are not automatically proved.")


def gp_stage_report(runtime, title, run_ids, claim_ids=None, next_steps=None):
    """Write and read back a stage report from existing evidence records."""
    root = _root(runtime)
    if not str(title).strip():
        raise ValueError("A report title is required")
    run_ids = list(run_ids or [])
    claim_ids = list(claim_ids or [])
    if not run_ids and not claim_ids:
        raise ValueError("A report requires at least one existing run or claim")
    claims = {}
    ledger = _base(root) / "claims.jsonl"
    if ledger.exists():
        for line in ledger.read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            claims[item["claim_id"]] = item
    for claim_id in claim_ids:
        if claim_id not in claims:
            raise ValueError("Unknown claim ID: " + claim_id)
        for run_id in claims[claim_id]["run_ids"]:
            if run_id not in run_ids:
                run_ids.append(run_id)
    runs, audits = [], []
    for run_id in run_ids:
        runs.append(_load(_record_path(root, run_id)))
        audits.append(gp_audit(runtime, run_id))
    lines = ["# " + str(title), "", "生成时间：" + _utc(), "",
             "## 执行与证据状态", "",
             "以下状态来自执行记录、文件快照与明确的检查条件。模型未在此工具中判定数学正确性、创新性或大规模性能。", ""]
    for r, a in zip(runs, audits):
        lines += ["### " + r["run_id"], "",
                  "- 脚本：`" + r["script"] + "`",
                  "- 执行状态：" + r["execution_status"] + "；返回码：" + str(r.get("returncode")),
                  "- 墙钟时间：%.6f 秒" % r["wall_seconds"],
                  "- 源码快照 SHA256：`" + r["source_sha256"] + "`",
                  "- 声明配置：`" + json.dumps(r["declared_config"], ensure_ascii=False) + "`",
                  "- 文件审计通过：" + str(a["artifact_audit_passed"]),
                  "- 明确数值检查通过：" + str(a["numerical_checks_passed"])]
        for output in r["outputs"]:
            lines += ["- 产物：`" + output["path"] + "`；fresh=" + str(output["fresh"]) +
                      "；SHA256=`" + str(output.get("sha256", "无")) + "`"]
        for check in a["checks"]:
            lines += ["- 检查：`" + check["file"] + check["pointer"] + "`，实际值=" +
                      repr(check["actual"]) + "，条件=" + check["op"] + " " +
                      repr(check["expected"]) + "，通过=" + str(check["passed"])]
        for error in a["errors"]:
            lines += ["- 未通过：" + error]
        for warning in a["warnings"]:
            lines += ["- 版本提示：" + warning]
        lines += [""]
    lines += ["## 结论状态", ""]
    for claim_id in claim_ids:
        c = claims[claim_id]
        lines += ["### " + claim_id, "", "类别：" + c["kind"], "",
                  "结论陈述：" + c["claim"], "", "适用范围：" + c["scope"], ""]
        if c["derivation"]:
            lines += ["待独立审阅的推导：" + c["derivation"], ""]
        if c["kind"] == "numerically_checked":
            valid_now = all(gp_audit(runtime, rid)["numerical_checks_passed"] for rid in c["run_ids"])
            lines += ["当前引用证据仍通过检查：" + str(valid_now), ""]
    lines += ["## 待完成事项", ""]
    for step in list(next_steps or []):
        lines += ["- " + str(step)]
    if not next_steps:
        lines += ["未提供下一步，不据此宣称项目已全部完成。"]
    report_id = _id("stage")
    dest = _base(root) / "stages" / (report_id + ".md")
    dest.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(lines) + "\n"
    dest.write_text(content, encoding="utf-8")
    readback = dest.read_text(encoding="utf-8")
    if readback != content:
        raise IOError("Report readback mismatch")
    return {"status": "written_and_read_back", "path": dest.relative_to(root).as_posix(),
            "size_bytes": dest.stat().st_size, "sha256": _hash(dest),
            "run_count": len(runs), "claim_count": len(claim_ids),
            "all_numerical_checks_passed": bool(audits) and
            all(a["numerical_checks_passed"] for a in audits)}


HANDLERS = {f.__name__: f for f in
            [gp_status, gp_execute, gp_audit, gp_record_claim, gp_stage_report]}
