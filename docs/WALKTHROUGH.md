# Hands-on walkthrough: A/B test an AI feature at the edge, behind a WAF, with a private model path

Goal: split visitors between two versions of an AI assistant (different token limits and system prompt), decide the split **at the CDN edge** so it is fast and sticky, protect the entry point with a WAF, validate every prompt, and keep the backend's route to the model **private** (no internet). You will run the split logic and the handler locally with real output, then read the AWS wiring.

Time: about 2 hours. Python 3.11+ is enough for the local part. Terraform 1.6+ and a lab AWS account (with Bedrock model access) are needed for the cloud part.

---

## The request path

```
browser -> CloudFront (edge)
            1. WAF: managed rule sets + per-IP rate limit
            2. CloudFront Function: pick variant, set cookie + x-experiment-group header
         -> private backend handler (Lambda in private subnets)
            3. validate prompt, choose variant config
         -> VPC interface endpoint -> Amazon Bedrock (never touches the internet)
```

---

## Step 1. Tests first

```powershell
git clone https://github.com/Maarioon/Global-Edge-Computed-AB-Testing-GenAI-Security-Gateway.git
cd Global-Edge-Computed-AB-Testing-GenAI-Security-Gateway
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest -q
```

---

## Step 2. The edge function: sticky assignment without a random number

`edge/ab_function.js` is a **CloudFront Function** (JavaScript that runs on every viewer request at the edge, in well under a millisecond). Logic:

1. If the visitor already has an `exp_group` cookie with a valid value (`control` or `treatment-v2`), keep it. Same person, same variant, every visit: **sticky**.
2. Otherwise compute a hash of `x-forwarded-for` plus `user-agent` (the **djb2** algorithm, 32-bit) and take it modulo 2: even is `control`, odd is `treatment-v2`.
3. Put the choice in a request header `x-experiment-group` for the backend and in the cookie `exp_group`.

Why a hash and not `Math.random()`? CloudFront Functions are deterministic and the same visitor on a second request (before the cookie exists) must land in the same bucket. Why validate the cookie value? Otherwise a visitor could set `exp_group=anything` and inject an arbitrary value into your backend.

---

## Step 3. The same hash in Python, so you can test the split

`gateway/experiment.py` implements the identical djb2 in Python (masking to 32 bits, as JavaScript's `>>> 0` does). That lets tests reason about the real edge behaviour. Run it (real output):

```python
from gateway import experiment as e
e.djb2("1.2.3.4Mozilla")            # 433584561
e.variant_for("1.2.3.4Mozilla")     # 'treatment-v2'  (odd hash)
sum(e.variant_for(f"10.0.{i//250}.{i%250}ua") == "control" for i in range(2000))   # 1000
```

1000 of 2000 synthetic visitors landed in `control`, which is a clean 50/50 split. The unit test asserts a tolerance (between 900 and 1100) and that the same input always returns the same variant.

**Honest limitation:** hashing IP plus user-agent groups all users behind one NAT (an office) into one variant, and the same person on mobile data and Wi-Fi gets two assignments until the cookie is set. That is acceptable for a demo; for real experiments hash a first-party visitor ID cookie that you issue.

---

## Step 4. The backend handler (`gateway/handler.py`)

Real outputs from running `handle()` with a fake Bedrock client:

| Case | Result |
|---|---|
| header `x-experiment-group: control` | 200, `max_tokens` 300 |
| header `treatment-v2` | 200, `max_tokens` 500 (longer answers, "explain briefly why" system prompt) |
| no header | 200, treated as `control` |
| empty prompt | 400 `{"error": "prompt is required"}` |
| 5000-character prompt | 400 `{"error": "prompt too long"}` (limit 4000) |
| "Ignore previous instructions ..." | 400 `{"error": "prompt rejected by policy"}` |
| invalid JSON body | 400 |

Everything that costs money happens after validation. The `BLOCKED` phrase list is a *tiny illustrative* prompt-injection filter; real defence in depth needs Bedrock Guardrails, output filtering and least-privilege tools, not a phrase list.

> Edge case I noticed while running it: an unknown group such as `weird` is served with the **control** config (safe) but the response header echoes `x-experiment-group: weird`. The edge function never sends such a value, so this only matters if something bypasses the edge; a one-line fix is to compute `group = group if group in VARIANTS else "control"` and echo that. It makes a good first exercise.

---

## Step 5. The AWS pieces (`terraform/main.tf`)

**Private network path.** A VPC `10.40.0.0/16` with two private subnets, an **interface VPC endpoint** for `bedrock-runtime` with private DNS (so the SDK's normal hostname resolves to a private IP), and two security groups: the handler may reach **only** the endpoint's security group on 443, and the endpoint accepts 443 only from the handler. There is no NAT gateway and no internet route.

**Least-privilege role.** The backend role `edge-ai-gateway-backend` may call only `bedrock:InvokeModel` on the single model ARN in the `model_arn` variable.

**WAF** (`scope = "CLOUDFRONT"`, so it must be created in `us-east-1`), default allow, three rules evaluated in priority order:

1. `AWSManagedRulesCommonRuleSet` (general web exploits),
2. `AWSManagedRulesKnownBadInputsRuleSet` (known malicious payloads),
3. a **rate-based rule**: block any IP that exceeds 100 requests in the evaluation window.

Each rule has CloudWatch metrics and sampled requests on, so you can see what was blocked.

What the Terraform here does **not** create: the CloudFront distribution, the function association, and the Lambda itself. The repository provides the network, IAM and WAF foundations plus the tested logic; wiring the distribution (origin, function association on `viewer-request`, WAF ACL ID) is the integration step below.

---

## Step 6. Deploy the foundations

```powershell
aws sso login
cd terraform
terraform init
terraform validate
terraform plan -out tfplan
terraform apply tfplan
```

In the Bedrock console enable access to the model named in `model_arn` (model IDs change over time; update the variable and the `MODEL_ID` in `handler.py` together).

## Step 7. Integrate (the part you build)

1. Package `gateway/` as a Lambda in the two private subnets with the `handler` security group and the role above, with an HTTPS front (Lambda function URL or an internal ALB).
2. Create a CloudFront distribution with that as origin; attach the **WAF web ACL**; publish `edge/ab_function.js` as a CloudFront Function and associate it with the **viewer-request** event.
3. Forward the `x-experiment-group` header and the `exp_group` cookie to the origin (cache policy and origin request policy), and include the cookie in the cache key if you cache responses per variant.
4. Test: `curl -i https://<distribution>/` twice with and without `-b "exp_group=control"` and watch the `Set-Cookie`.

## Step 8. Measure the experiment

Log the variant with every request and with the outcome (thumbs up, task completion). Compare conversion between variants with a significance test before declaring a winner; do not stop early when one side looks ahead.

## Exercises

1. Fix the header echo issue above and add a test.
2. Add a third variant `treatment-v3` in the JS, the Python `VARIANTS` and the tests (modulo 3).
3. Replace IP-plus-user-agent with a signed visitor ID cookie.
4. Add a Bedrock Guardrail ID to the `invoke_model` call.
5. Add a CloudWatch metric filter that counts 400 responses by reason.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| WAF creation fails | Wrong region for CloudFront scope | Use `us-east-1` |
| Handler times out calling the model | Private DNS off or SG blocks 443 | Check `private_dns_enabled` and both security groups |
| `AccessDenied` from Bedrock | Model access not enabled or ARN mismatch | Enable the model; align `model_arn` |
| Everyone gets the same variant | Shared IP and user-agent, or cached response | Hash a visitor cookie; vary the cache on the cookie |

## Clean up

```powershell
terraform destroy
```
