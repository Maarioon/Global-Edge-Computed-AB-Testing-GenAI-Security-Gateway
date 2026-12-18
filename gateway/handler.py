"""Private backend handler: validate, select the variant's model config, call Bedrock."""
from __future__ import annotations

import json

MAX_PROMPT_CHARS = 4000
BLOCKED = ("ignore previous instructions", "reveal your system prompt")
VARIANTS = {
    "control": {"max_tokens": 300, "system": "You are a concise assistant."},
    "treatment-v2": {"max_tokens": 500, "system": "You are a concise assistant. Explain briefly why."},
}
MODEL_ID = "anthropic.claude-3-sonnet-20240229-v1:0"


class BadRequest(ValueError):
    pass


def validate(prompt) -> str:
    if not isinstance(prompt, str) or not prompt.strip():
        raise BadRequest("prompt is required")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise BadRequest("prompt too long")
    low = prompt.lower()
    if any(b in low for b in BLOCKED):
        raise BadRequest("prompt rejected by policy")
    return prompt.strip()


def handle(event: dict, bedrock) -> dict:
    try:
        body = json.loads(event.get("body") or "{}")
        prompt = validate(body.get("prompt"))
    except (BadRequest, json.JSONDecodeError) as e:
        return {"statusCode": 400, "body": json.dumps({"error": str(e)})}
    group = (event.get("headers") or {}).get("x-experiment-group", "control")
    cfg = VARIANTS.get(group, VARIANTS["control"])
    resp = bedrock.invoke_model(modelId=MODEL_ID, body=json.dumps({
        "anthropic_version": "bedrock-2023-05-31", "max_tokens": cfg["max_tokens"], "system": cfg["system"],
        "messages": [{"role": "user", "content": prompt}]}))
    result = json.loads(resp["body"].read())
    return {"statusCode": 200, "headers": {"x-experiment-group": group}, "body": json.dumps(result)}
