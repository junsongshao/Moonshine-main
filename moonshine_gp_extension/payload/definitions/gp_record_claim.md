<!--
{
  "name": "gp_record_claim",
  "handler": "gp_record_claim",
  "description": "Record a scoped hypothesis, unreviewed derivation, or numerical claim. Numerical labels require a referenced run with passing explicit checks.",
  "parameters": {
    "type": "object",
    "properties": {
      "claim": {
        "type": "string"
      },
      "scope": {
        "type": "string"
      },
      "kind": {
        "type": "string",
        "enum": [
          "hypothesis",
          "derived_unreviewed",
          "numerically_checked"
        ]
      },
      "run_ids": {
        "type": "array",
        "items": {
          "type": "string"
        }
      },
      "derivation": {
        "type": "string"
      },
      "supersedes": {
        "type": "array",
        "items": {
          "type": "string"
        }
      }
    },
    "required": [
      "claim",
      "scope"
    ],
    "additionalProperties": false
  }
}
-->
# gp_record_claim

## Usage Hint
- Record a scoped hypothesis, unreviewed derivation, or numerical claim. Numerical labels require a referenced run with passing explicit checks.
- Supply explicit scope. derived_unreviewed requires a derivation. numerically_checked requires real passing run IDs, and is not a theorem proof.
