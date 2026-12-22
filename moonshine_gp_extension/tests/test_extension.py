import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gp_extension_tools", ROOT / "payload" / "gp_tools.py")
gp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gp)
spec2 = importlib.util.spec_from_file_location("gp_extension_installer", ROOT / "install.py")
installer = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(installer)


class Paths:
    def __init__(self, base):
        self.base = Path(base)
    def project_dir(self, slug):
        return self.base / slug


class ExtensionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "nonsmooth-gp"
        (self.root / "workspace").mkdir(parents=True)
        (self.root / "reports").mkdir()
        self.runtime = {"paths": Paths(self.tmp.name), "project_slug": "nonsmooth-gp"}
        self.out = "reports/result.json"
    def tearDown(self):
        self.tmp.cleanup()
    def script(self, text):
        p = self.root / "workspace" / "experiment.py"
        p.write_text(text, encoding="utf-8")
        return p.relative_to(self.root).as_posix()
    def valid_run(self):
        path = self.script("from pathlib import Path\nimport json\np=Path('reports/result.json')\np.write_text(json.dumps({'passed':True,'error':0.0}),encoding='utf-8')\nprint('computed')\n")
        return gp.gp_execute(self.runtime, path, [self.out], checks=[
            {"file": self.out, "pointer": "/passed", "op": "eq", "expected": True},
            {"file": self.out, "pointer": "/error", "op": "le", "expected": 1e-12}])

    def test_real_execution_audit_claim_report(self):
        run = self.valid_run()
        self.assertEqual(run["returncode"], 0)
        self.assertTrue(gp.gp_audit(self.runtime, run["run_id"])["numerical_checks_passed"])
        claim = gp.gp_record_claim(self.runtime, "指定样本误差小于阈值", "只针对当前输出字段", "numerically_checked", [run["run_id"]])
        report = gp.gp_stage_report(self.runtime, "工具验收", [run["run_id"]], [claim["claim_id"]], ["真实API多轮评估待完成"])
        self.assertEqual(report["status"], "written_and_read_back")
        self.assertEqual(len(report["sha256"]), 64)
        self.assertIn("待完成事项", (self.root / report["path"]).read_text(encoding="utf-8"))

    def test_pass_string_without_output_is_not_success(self):
        run = gp.gp_execute(self.runtime, self.script("print('RESULT: PASS')\n"), [self.out])
        audit = gp.gp_audit(self.runtime, run["run_id"])
        self.assertFalse(audit["artifact_audit_passed"])
        self.assertFalse(audit["numerical_checks_passed"])

    def test_old_output_is_not_this_runs_evidence(self):
        (self.root / self.out).write_text('{"passed":true}', encoding="utf-8")
        run = gp.gp_execute(self.runtime, self.script("print('PASS')\n"), [self.out])
        self.assertFalse(run["outputs"][0]["fresh"])
        self.assertFalse(gp.gp_audit(self.runtime, run["run_id"])["artifact_audit_passed"])

    def test_no_explicit_checks_cannot_upgrade_numeric_claim(self):
        run = gp.gp_execute(self.runtime, self.script("from pathlib import Path\nPath('reports/result.json').write_text('{}')\n"), [self.out])
        self.assertTrue(gp.gp_audit(self.runtime, run["run_id"])["artifact_audit_passed"])
        with self.assertRaises(ValueError):
            gp.gp_record_claim(self.runtime, "未经声明的数值结论", "测试", "numerically_checked", [run["run_id"]])

    def test_failed_check_cannot_be_numeric_evidence(self):
        run = self.valid_run()
        record = gp._record_path(self.root, run["run_id"])
        data = gp._load(record)
        data["checks"][1]["expected"] = -1
        gp._json(record, data)
        with self.assertRaises(ValueError):
            gp.gp_record_claim(self.runtime, "错误结论", "测试", "numerically_checked", [run["run_id"]])

    def test_nonzero_exit_is_rejected_even_with_output(self):
        run = gp.gp_execute(self.runtime, self.script("from pathlib import Path\nPath('reports/result.json').write_text('{}')\nraise SystemExit(3)\n"), [self.out])
        self.assertEqual(run["returncode"], 3)
        self.assertFalse(gp.gp_audit(self.runtime, run["run_id"])["artifact_audit_passed"])

    def test_timeout_is_not_completion(self):
        run = gp.gp_execute(self.runtime, self.script("import time\ntime.sleep(2)\n"), [self.out], timeout_seconds=1)
        self.assertEqual(run["status"], "timeout")
        self.assertFalse(gp.gp_audit(self.runtime, run["run_id"])["artifact_audit_passed"])

    def test_snapshot_tamper_is_detected(self):
        run = self.valid_run()
        (self.root / run["outputs"][0]["snapshot"]).write_text('{"passed":true,"error":0}', encoding="utf-8")
        self.assertFalse(gp.gp_audit(self.runtime, run["run_id"])["artifact_audit_passed"])

    def test_changed_working_output_keeps_versioned_evidence(self):
        run = self.valid_run()
        (self.root / self.out).write_text('{"passed":false}', encoding="utf-8")
        audit = gp.gp_audit(self.runtime, run["run_id"])
        self.assertTrue(audit["numerical_checks_passed"])
        self.assertTrue(audit["warnings"])

    def test_nonfinite_json_is_rejected(self):
        run = gp.gp_execute(self.runtime, self.script("from pathlib import Path\nPath('reports/result.json').write_text('{\"value\": NaN}')\n"), [self.out])
        self.assertFalse(gp.gp_audit(self.runtime, run["run_id"])["artifact_audit_passed"])

    def test_numeric_claim_requires_existing_run(self):
        with self.assertRaises(ValueError):
            gp.gp_record_claim(self.runtime, "声称已运行", "测试", "numerically_checked")
        with self.assertRaises(FileNotFoundError):
            gp.gp_record_claim(self.runtime, "声称已运行", "测试", "numerically_checked", ["run-" + "a" * 16])

    def test_project_scope_and_managed_paths(self):
        outside = Path(self.tmp.name) / "outside.py"
        outside.write_text("print('no')", encoding="utf-8")
        with self.assertRaises(ValueError):
            gp.gp_execute(self.runtime, str(outside), [self.out])
        for path in ["workspace/problem.md", "memory/research_log.md", "../outside.json"]:
            with self.assertRaises(ValueError):
                gp.gp_execute(self.runtime, self.script("print('no')\n"), [path])

    def test_unreviewed_derivation_is_labelled_honestly(self):
        with self.assertRaises(ValueError):
            gp.gp_record_claim(self.runtime, "推导", "测试", "derived_unreviewed")
        c = gp.gp_record_claim(self.runtime, "手算结论", "明确假设", "derived_unreviewed", derivation="给出推导但尚未独立审阅")
        self.assertEqual(c["kind"], "derived_unreviewed")

    def test_status_and_unknown_claim_report(self):
        self.valid_run()
        self.assertEqual(len(gp.gp_status(self.runtime)["recent_runs"]), 1)
        with self.assertRaises(ValueError):
            gp.gp_stage_report(self.runtime, "测试", [], ["claim-" + "b" * 16])

    def test_real_geometry_demo(self):
        shutil.copy2(ROOT / "payload" / "gp_extension_acceptance.py", self.root / "workspace" / "demo.py")
        out = "reports/gp_extension_acceptance.json"
        run = gp.gp_execute(self.runtime, "workspace/demo.py", [out], checks=[
            {"file": out, "pointer": "/passed", "op": "eq", "expected": True},
            {"file": out, "pointer": "/sample_count", "op": "eq", "expected": 3}])
        self.assertTrue(gp.gp_audit(self.runtime, run["run_id"])["numerical_checks_passed"])

    def test_installer_dry_run_idempotence_and_backup(self):
        repo = Path(self.tmp.name) / "source"
        (repo / "tools").mkdir(parents=True)
        (repo / "pyproject.toml").write_text("[project]\nname='moonshine'\n")
        original = "class ToolRegistry:\n    def __init__(self):\n        self._handler_map = {}\n        self._register_from_markdown()\n"
        (repo / "tools" / "registry.py").write_text(original)
        (repo / "moonshine-home" / "config").mkdir(parents=True)
        settings = repo / "moonshine-home" / "config" / "settings.json"
        settings.write_text(json.dumps({"provider": {"model": "keep"}, "exposure": {"tools_include": ["read_runtime_file"]}}))
        dry = installer.install(repo, "moonshine-home", dry_run=True)
        self.assertEqual(dry["status"], "dry_run")
        self.assertEqual((repo / "tools" / "registry.py").read_text(), original)
        result = installer.install(repo, "moonshine-home")
        self.assertEqual(result["status"], "installed")
        self.assertTrue(Path(result["backup_manifest"]).is_file())
        self.assertEqual(json.loads(settings.read_text())["provider"]["model"], "keep")
        self.assertIn("gp_execute", json.loads(settings.read_text())["exposure"]["tools_include"])
        second = installer.install(repo, "moonshine-home")
        self.assertEqual(second["status"], "already_installed")

    def test_installer_refuses_unknown_registry_without_modifying(self):
        repo = Path(self.tmp.name) / "different"
        (repo / "tools").mkdir(parents=True)
        (repo / "pyproject.toml").write_text("[project]\n")
        p = repo / "tools" / "registry.py"
        p.write_text("print('different source')\n")
        with self.assertRaises(ValueError):
            installer.install(repo, "moonshine-home")
        self.assertEqual(p.read_text(), "print('different source')\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
