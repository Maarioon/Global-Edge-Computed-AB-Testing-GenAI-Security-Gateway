# Global Edge-Computed A/B Testing & GenAI Security Gateway

CloudFront and WAF in front of a private Bedrock backend: experiment headers stamped at the edge, prompts validated, and the model reached only over PrivateLink.

![Architecture](docs/architecture.svg)

## Problem

Generative AI features need to be fast worldwide without exposing the model backend to the internet. This design makes security and routing decisions at the edge and keeps the model call on the AWS network.

## Architecture

- **Edge**: CloudFront with an AWS WAF web ACL (core rule set, known-bad-inputs, 100 requests per 5 minutes per IP). A CloudFront Function assigns a sticky experiment group and writes the `x-experiment-group` header.
- **Private transit**: a VPC with isolated private subnets and an interface endpoint for `bedrock-runtime` with private DNS, so no traffic uses a public IP.
- **Handler**: a function in the private subnets validates the prompt, picks the model/prompt variant from the experiment header and calls Bedrock. The IAM role allows only `bedrock:InvokeModel` on the chosen model ARN.

| Component | Role |
|---|---|
| `edge/ab_function.js` | CloudFront Function: deterministic, cookie-sticky variant assignment |
| `gateway/handler.py` | Request validation, variant to model config, Bedrock call (client injected) |
| `gateway/experiment.py` | Python mirror of the bucketing hash, used to test the JS logic's expected split |
| `terraform/` | VPC, endpoint, security groups, WAF web ACL, handler IAM role |

## Operational challenges and how this design handles them

| Challenge | Approach |
|---|---|
| Random assignment per request | Hashing a stable visitor id gives a sticky group; the function sets a cookie so users do not flip variants |
| Prompt abuse | Length and content checks in the handler plus WAF managed rules and rate limiting |
| Public exposure | No public IPs, endpoint security group allows 443 only from the handler |
| Over-broad model access | IAM allows invoke on one model ARN, not `bedrock:*` |

## Getting started

```bash
pip install -r requirements-dev.txt && python -m pytest
cd terraform && terraform init -backend=false && terraform validate
```

## How to prove it works

- `pytest` covers variant assignment (stable, roughly 50/50), prompt validation and the handler against a fake Bedrock client.
- After deploying, `curl` the distribution twice with the same cookie and confirm the same `x-experiment-group`; send an oversized or malicious prompt and confirm a 4xx from WAF or the handler.

## Layout

```
edge/        CloudFront Function
gateway/     handler and experiment logic
terraform/   network, endpoint, WAF, IAM
tests/
```

## License

MIT
