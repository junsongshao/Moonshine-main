<!--
{
  "name": "gp_stage_report",
  "handler": "gp_stage_report",
  "description": "Generate and read back a stage report from actual runs and scoped claims, including failures, hashes, check values and next steps.",
  "parameters": {
    "type": "object",
    "properties": {
      "title": {
        "type": "string"
      },
      "run_ids": {
        "type": "array",
        "items": {
          "type": "string"
        }
      },
      "claim_ids": {
        "type": "array",
        "items": {
          "type": "string"
        }
      },
      "next_steps": {
        "type": "array",
        "items": {
          "type": "string"
        }
      }
    },
    "required": [
      "title",
      "run_ids"
    ],
    "additionalProperties": false
  }
}
-->
# gp_stage_report

## Usage Hint
- Generate and read back a stage report from actual runs and scoped claims, including failures, hashes, check values and next steps.
- Include failed runs too. This writes and reads back its ordinary report in one call. Report generation is not a claim that the whole research project is complete.
