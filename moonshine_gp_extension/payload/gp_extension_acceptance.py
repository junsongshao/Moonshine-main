"""One tiny application experiment for acceptance of the agent tools."""
import json
from pathlib import Path


def area(x, y, left, bottom, right, top):
    return max(0.0, min(x + 1, right) - max(x, left)) * max(0.0, min(y + 1, top) - max(y, bottom))


def geometric_penalty(t):
    cells = [(1.0, 1.0)] * 8 + [(t, 1.0)]
    bins = [(0, 0, 4, 4), (4, 0, 8, 4), (0, 4, 4, 8), (4, 4, 8, 8)]
    densities = [sum(area(x, y, *b) for x, y in cells) / 16 for b in bins]
    return sum(max(0.0, d - 0.5) ** 2 for d in densities)


samples = []
for t, expected in [(1.0, 1 / 256), (3.5, 1 / 1024), (4.0, 0.0)]:
    got = geometric_penalty(t)
    samples.append({"t": t, "actual": got, "expected": expected, "error": abs(got - expected)})
max_error = max(s["error"] for s in samples)
result = {"scope": "九单元确定性密度算例，仅检验工具闭环和指定样本",
          "passed": max_error <= 1e-12, "max_abs_error": max_error,
          "sample_count": len(samples), "samples": samples}
out = Path("reports/gp_extension_acceptance.json")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
print(json.dumps(result, ensure_ascii=False))
raise SystemExit(0 if result["passed"] else 1)
