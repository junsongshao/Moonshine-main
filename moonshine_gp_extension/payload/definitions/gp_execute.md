<!--
{
  "name": "gp_execute",
  "handler": "gp_execute",
  "description": "Run a project-local short experiment and snapshot source, outputs, logs and checks. Execution success alone is not a numerical-check pass.",
  "parameters": {
    "type": "object",
    "properties": {
      "path": {
        "type": "string"
      },
      "outputs": {
        "type": "array",
        "items": {
          "type": "string"
        },
        "minItems": 1,
        "maxItems": 16
      },
      "args": {
        "type": "array",
        "items": {
          "type": "string"
        }
      },
      "config": {
        "type": "object"
      },
      "timeout_seconds": {
        "type": "integer"
      },
      "checks": {
        "type": "array",
        "items": {
          "type": "object",
          "properties": {
            "file": {
              "type": "string"
            },
            "pointer": {
              "type": "string"
            },
            "op": {
              "type": "string",
              "enum": [
                "eq",
                "le",
                "lt",
                "ge",
                "gt"
              ]
            },
            "expected": {}
          },
          "required": [
            "file",
            "pointer",
            "op",
            "expected"
          ],
          "additionalProperties": false
        }
      }
    },
    "required": [
      "path",
      "outputs"
    ],
    "additionalProperties": false
  }
}
-->
# gp_execute

## Usage Hint
- Run a project-local short experiment and snapshot source, outputs, logs and checks. Execution success alone is not a numerical-check pass.
- Declare numerical checks before execution, using JSON pointers. Declare every evidence output. Use ordinary project files, not managed memory or ledger files. Maximum timeout is 120 seconds.
