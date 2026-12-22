"""Build Markdown schemas shipped with this extension (no LLM calls)."""
import json
from pathlib import Path

string = {"type": "string"}
strings = {"type": "array", "items": string}
definitions = {
    "gp_status": (
        "Read compact GP project goal, recent execution records, scoped claims and reports.", {}, []),
    "gp_execute": (
        "Run a project-local short experiment and snapshot source, outputs, logs and checks. Execution success alone is not a numerical-check pass.",
        {"path": string, "outputs": dict(strings, minItems=1, maxItems=16),
         "args": strings, "config": {"type": "object"}, "timeout_seconds": {"type": "integer"},
         "checks": {"type": "array", "items": {"type": "object", "properties": {
             "file": string, "pointer": string,
             "op": {"type": "string", "enum": ["eq", "le", "lt", "ge", "gt"]},
             "expected": {}}, "required": ["file", "pointer", "op", "expected"],
             "additionalProperties": False}}}, ["path", "outputs"]),
    "gp_audit": (
        "Recompute run-snapshot hashes and evaluate previously declared JSON checks. No mathematics or benchmark correctness is inferred.",
        {"run_id": string}, ["run_id"]),
    "gp_record_claim": (
        "Record a scoped hypothesis, unreviewed derivation, or numerical claim. Numerical labels require a referenced run with passing explicit checks.",
        {"claim": string, "scope": string,
         "kind": {"type": "string", "enum": ["hypothesis", "derived_unreviewed", "numerically_checked"]},
         "run_ids": strings, "derivation": string, "supersedes": strings}, ["claim", "scope"]),
    "gp_stage_report": (
        "Generate and read back a stage report from actual runs and scoped claims, including failures, hashes, check values and next steps.",
        {"title": string, "run_ids": strings, "claim_ids": strings, "next_steps": strings}, ["title", "run_ids"]),
}
dest = Path(__file__).resolve().parent / "payload" / "definitions"
dest.mkdir(parents=True, exist_ok=True)
for name, (description, properties, required) in definitions.items():
    metadata = {"name": name, "handler": name, "description": description,
                "parameters": {"type": "object", "properties": properties,
                               "required": required, "additionalProperties": False}}
    hint = "\n\n## Usage Hint\n- " + description + "\n"
    if name == "gp_execute":
        hint += "- Declare numerical checks before execution, using JSON pointers. Declare every evidence output. Use ordinary project files, not managed memory or ledger files. Maximum timeout is 120 seconds.\n"
    elif name == "gp_record_claim":
        hint += "- Supply explicit scope. derived_unreviewed requires a derivation. numerically_checked requires real passing run IDs, and is not a theorem proof.\n"
    elif name == "gp_stage_report":
        hint += "- Include failed runs too. This writes and reads back its ordinary report in one call. Report generation is not a claim that the whole research project is complete.\n"
    (dest / (name + ".md")).write_text("<!--\n" + json.dumps(metadata, ensure_ascii=False, indent=2) +
                                      "\n-->\n# " + name + hint, encoding="utf-8")
print("Generated", len(definitions), "native tool definitions")
