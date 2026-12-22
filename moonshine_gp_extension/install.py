"""Install the GP research extension into an existing editable Moonshine checkout."""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
BEGIN = "        # BEGIN MOONSHINE GP EXTENSION 0.1\n"
END = "        # END MOONSHINE GP EXTENSION 0.1\n"
HOOK = BEGIN + (
    "        from moonshine.tools.gp_tools import HANDLERS as gp_handlers\n"
    "        self._handler_map.update(gp_handlers)\n"
) + END
NAMES = ["gp_status", "gp_execute", "gp_audit", "gp_record_claim", "gp_stage_report"]


def install(repo, home, project="nonsmooth-gp", dry_run=False):
    repo = Path(repo).expanduser().resolve()
    home = Path(home).expanduser()
    home = home.resolve() if home.is_absolute() else (repo / home).resolve()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,80}", project):
        raise ValueError("Use a simple project slug such as nonsmooth-gp")
    registry = repo / "tools" / "registry.py"
    if not registry.is_file() or not (repo / "pyproject.toml").is_file():
        raise ValueError("--repo must point at the Moonshine source folder containing pyproject.toml")
    raw = registry.read_bytes()
    had_bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    if BEGIN in text and END in text:
        patched = text
    else:
        marker = "        self._register_from_markdown()"
        if text.count(marker) != 1 or "self._handler_map = {" not in text:
            raise ValueError("Unsupported ToolRegistry structure; no source files were modified")
        patched = text.replace(marker, HOOK + marker, 1)
    compile(patched, str(registry), "exec")
    writes = {registry: (b"\xef\xbb\xbf" if had_bom else b"") + patched.encode("utf-8")}
    writes[repo / "tools" / "gp_tools.py"] = (HERE / "payload" / "gp_tools.py").read_bytes()
    writes[home / "agents" / "installed" / "nonsmooth-gp-researcher" / "AGENT.md"] = (
        HERE / "payload" / "AGENT.md").read_bytes()
    for src in sorted((HERE / "payload" / "definitions").glob("gp_*.md")):
        writes[home / "tools" / "definitions" / src.name] = src.read_bytes()
    project_root = home / "projects" / project
    goal_path = project_root / "workspace" / "gp_agent_goal.json"
    if not goal_path.exists():
        writes[goal_path] = (HERE / "payload" / "gp_agent_goal.json").read_bytes()
    # Copies a runnable test, without replacing the user's existing experiments.
    writes[project_root / "workspace" / "gp_extension_acceptance.py"] = (
        HERE / "payload" / "gp_extension_acceptance.py").read_bytes()
    writes[project_root / "references" / "notes" / "gp_agent_acceptance.md"] = (
        HERE / "payload" / "acceptance_task.md").read_bytes()
    settings = home / "config" / "settings.json"
    if settings.is_file():
        config = json.loads(settings.read_text(encoding="utf-8-sig"))
        exposure = config.get("exposure", {})
        include = exposure.get("tools_include", [])
        exclude = exposure.get("tools_exclude", [])
        if any(name in exclude for name in NAMES):
            raise ValueError("A GP tool is explicitly excluded; inspect exposure settings first")
        if include:
            config.setdefault("exposure", {})["tools_include"] = list(dict.fromkeys(include + NAMES))
            writes[settings] = json.dumps(config, ensure_ascii=False, indent=2).encode("utf-8")
    changed = {p: b for p, b in writes.items() if not p.is_file() or p.read_bytes() != b}
    summary = {"repo": str(repo), "home": str(home), "project": project,
               "files_to_change": [str(p) for p in changed],
               "dry_run": dry_run, "core_hook": "ToolRegistry registers five additional native handlers",
               "unchanged": "Provider settings, API keys, run budgets and existing experiments are preserved"}
    if dry_run or not changed:
        summary["status"] = "dry_run" if dry_run else "already_installed"
        return summary
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    backup = home / "backups" / ("gp_extension_" + stamp)
    backup.mkdir(parents=True)
    manifest = []
    for index, target in enumerate(changed):
        existing = target.is_file()
        snapshot = backup / ("file_%02d.bak" % index)
        if existing:
            shutil.copy2(target, snapshot)
        manifest.append({"target": str(target), "existed": existing,
                         "backup": str(snapshot) if existing else None})
    (backup / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    completed = []
    try:
        # Source hook goes last, after its module and definitions are ready.
        ordered = sorted(changed, key=lambda p: p == registry)
        for target in ordered:
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + ".gp-install.tmp")
            temp.write_bytes(changed[target])
            os.replace(temp, target)
            completed.append(target)
    except Exception:
        lookup = {Path(m["target"]): m for m in manifest}
        for target in reversed(completed):
            m = lookup[target]
            if m["existed"]:
                shutil.copy2(m["backup"], target)
            elif target.exists():
                target.unlink()
        raise
    summary.update(status="installed", backup_manifest=str(backup / "manifest.json"))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default=".")
    parser.add_argument("--home", default="moonshine-home")
    parser.add_argument("--project", default="nonsmooth-gp")
    parser.add_argument("--dry-run", action="store_true")
    options = parser.parse_args()
    try:
        print(json.dumps(install(options.repo, options.home, options.project, options.dry_run),
                         ensure_ascii=False, indent=2))
    except Exception as exc:
        print("INSTALL FAILED: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
