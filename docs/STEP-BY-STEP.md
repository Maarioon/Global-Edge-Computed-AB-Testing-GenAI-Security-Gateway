# Global Edge-Computed A/B Testing & GenAI Security Gateway: step-by-step guide

> Follow this document from top to bottom and you will have the whole project running on your own machine, understand every moving part, and know exactly what to change to build your own version. Commands are given for **Windows PowerShell** and for **macOS / Linux (bash)** wherever they differ.

## Contents

1. [What you are building](#what-you-are-building)
2. [Prerequisites](#prerequisites)
3. [Get the code](#get-the-code)
4. [Project map: what every file is for](#project-map-what-every-file-is-for)
5. [Set up your local environment](#set-up-your-local-environment)
6. [Build and understand it, step by step](#build-and-understand-it-step-by-step)
7. [Deploy the infrastructure](#deploy-the-infrastructure)
8. [Verify it works](#verify-it-works)
9. [How the CI pipeline protects you](#how-the-ci-pipeline-protects-you)
10. [Make it your own](#make-it-your-own)
11. [Troubleshooting](#troubleshooting)
12. [Clean up](#clean-up)
13. [Further reading](#further-reading)

## What you are building

CloudFront and WAF in front of a private Bedrock backend: experiment headers stamped at the edge, prompts validated, and the model reached only over PrivateLink.

**The problem it solves.** Generative AI features need to be fast worldwide without exposing the model backend to the internet. This design makes security and routing decisions at the edge and keeps the model call on the AWS network.

![Architecture](architecture.svg)

*Figure 1: the architecture you will assemble. The same diagram, with a written walkthrough of every box and arrow, is in [architecture.md](architecture.md).*

| | |
|---|---|
| Difficulty | Intermediate |
| Time to reproduce | 3 to 5 hours including cloud deployment |
| What you need | Git, Python 3.11+, Terraform 1.5+, AWS CLI v2 |
| Cloud cost | Deploying the Terraform creates billable AWS resources; see [Clean up](#clean-up). Running the tests costs nothing. |

**How much has been verified.** The unit tests pass (7 tests on the last run). `terraform validate` passes for the Terraform in this repo, but it has **not** been applied to a real AWS account by the author, so read the plan carefully before you apply. Anything not listed here is a design described in the documentation rather than something measured.

## Prerequisites

Install each tool below, then run its check command. Every check should print a version number rather than an error.

| Tool | Windows (PowerShell) | macOS (Homebrew) | Check |
|---|---|---|---|
| Git | `winget install --id Git.Git -e` | `brew install git` | `git --version` |
| Python 3.12+ | `winget install --id Python.Python.3.12 -e` | `brew install python@3.12` | `python --version` |
| Terraform 1.6.0+ | `winget install --id Hashicorp.Terraform -e` | `brew install hashicorp/tap/terraform` | `terraform version` |
| AWS CLI v2 | `winget install --id Amazon.AWSCLI -e` | `brew install awscli` | `aws --version` |

On Linux use your package manager (`apt`, `dnf`, ...) or the vendor's download page for the same tools.

**An AWS account** is also required for the deployment steps. Create one at <https://aws.amazon.com>, then create an IAM user or SSO profile for yourself (do not use the root user for daily work), and configure it:

```bash
aws configure sso        # recommended: short-lived credentials
# or: aws configure         # access key + secret for an IAM user
aws sts get-caller-identity   # prints the account you are about to change
```
Always run that last command before `terraform apply`. It prints the account ID and ARN that Terraform will act on. **Never paste that account ID into a public repository, issue or screenshot.**

## Get the code

```bash
git clone https://github.com/Maarioon/Global-Edge-Computed-AB-Testing-GenAI-Security-Gateway.git
cd Global-Edge-Computed-AB-Testing-GenAI-Security-Gateway
```
Look around before you run anything:

```bash
ls            # macOS / Linux
dir           # Windows
```
## Project map: what every file is for

| Path | What it is |
|---|---|
| `.editorconfig` | Editor formatting rules |
| `.github/workflows/ci.yml` | GitHub Actions pipeline (lint, test, validate on every push and pull request) |
| `.gitignore` | Files Git must never track (virtualenvs, state, secrets) |
| `LICENSE` | MIT license |
| `README.md` | Project overview |
| `conftest.py` | pytest configuration so tests can import the project from the repo root |
| `docs/architecture.md` | Documentation |
| `docs/architecture.svg` | Architecture diagram (vector) |
| `edge/ab_function.js` | Supporting file |
| `gateway/__init__.py` | Package marker |
| `gateway/experiment.py` | Same hash as edge/ab_function.js (djb2, 32-bit) so tests can reason about the split. |
| `gateway/handler.py` | Private backend handler: validate, select the variant's model config, call Bedrock. |
| `requirements-dev.txt` | Python dependencies |
| `terraform/.terraform.lock.hcl` | Pinned provider checksums (commit this file) |
| `terraform/main.tf` | Terraform configuration (9 resources, 1 variables) |
| `terraform/versions.tf` | Terraform and provider version pins |
| `tests/__init__.py` | Package marker |
| `tests/test_gateway.py` | Unit tests (4 test functions) |

## Set up your local environment

**Step 1. Create an isolated Python environment** so this project's packages do not mix with anything else on your machine.

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
If PowerShell refuses to run the script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and retry.

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```
Your prompt now starts with `(.venv)`. Everything you install from here stays inside this folder.

**Step 2. Install the dependencies.**

```bash
pip install -r requirements-dev.txt
```
`requirements-dev.txt` lists exactly what is needed:

```text
pytest>=8
```
**Step 3. Run the tests.** This is the quickest way to prove your environment is correct.

```bash
python -m pytest -v
```
What you should see: every test line ending in `PASSED`, and a final summary like:

```text
7 passed, 1 warning in 0.06s
```
## Build and understand it, step by step

This is the heart of the guide. Each step explains **what** you are building, **why** it is designed that way, and shows the real code from this repository so you can copy the approach for your own project.

### Step 1. Edge: CloudFront with an AWS WAF web ACL (core rule set, known-bad-inputs, 100...

**What and why.** **Edge**: CloudFront with an AWS WAF web ACL (core rule set, known-bad-inputs, 100 requests per 5 minutes per IP). A CloudFront Function assigns a sticky experiment group and writes the `x-experiment-group` header.

**Implemented in Terraform.** This step is infrastructure, so it is built by these resources (see the full variable and resource tables in [Deploy the infrastructure](#deploy-the-infrastructure)):

| Resource | Name | Purpose |
|---|---|---|
| `aws_wafv2_web_acl` | `edge` | Web application firewall rules |

To build this step yourself: copy the resource blocks into your own `.tf` file, change the names, run `terraform validate`, then `terraform plan` and read the plan before applying.

**Checkpoint 1.** Re-read the files above and confirm you can explain what each one does before moving on. If a test fails, the failure message names the exact function and the expected value.

### Step 2. Private transit: a VPC with isolated private subnets and an interface endpoint for...

**What and why.** **Private transit**: a VPC with isolated private subnets and an interface endpoint for `bedrock-runtime` with private DNS, so no traffic uses a public IP.

**Implemented in Terraform.** This step is infrastructure, so it is built by these resources (see the full variable and resource tables in [Deploy the infrastructure](#deploy-the-infrastructure)):

| Resource | Name | Purpose |
|---|---|---|
| `aws_vpc` | `home` | Virtual private network |
| `aws_subnet` | `private` | Subnet inside a VPC |
| `aws_vpc_endpoint` | `bedrock` | Private connection to an AWS service (PrivateLink / gateway endpoint) |

To build this step yourself: copy the resource blocks into your own `.tf` file, change the names, run `terraform validate`, then `terraform plan` and read the plan before applying.

**Checkpoint 2.** Re-read the files above and confirm you can explain what each one does before moving on. If a test fails, the failure message names the exact function and the expected value.

### Step 3. Handler: a function in the private subnets validates the prompt, picks the...

**What and why.** **Handler**: a function in the private subnets validates the prompt, picks the model/prompt variant from the experiment header and calls Bedrock. The IAM role allows only `bedrock:InvokeModel` on the chosen model ARN.

**Implemented in Terraform.** This step is infrastructure, so it is built by these resources (see the full variable and resource tables in [Deploy the infrastructure](#deploy-the-infrastructure)):

| Resource | Name | Purpose |
|---|---|---|
| `aws_vpc` | `home` | Virtual private network |
| `aws_subnet` | `private` | Subnet inside a VPC |
| `aws_vpc_endpoint` | `bedrock` | Private connection to an AWS service (PrivateLink / gateway endpoint) |
| `aws_iam_role` | `handler` | IAM role that a service or user assumes |
| `aws_iam_role_policy` | `invoke` | Inline permissions attached to a role |

To build this step yourself: copy the resource blocks into your own `.tf` file, change the names, run `terraform validate`, then `terraform plan` and read the plan before applying.

**Checkpoint 3.** Re-read the files above and confirm you can explain what each one does before moving on. If a test fails, the failure message names the exact function and the expected value.

### Step 4. Supporting files that wire the pieces together

**What and why.** Supporting files that wire the pieces together

**Files for this step:** `gateway/experiment.py`, `gateway/handler.py`

`gateway/experiment.py` explained: Same hash as edge/ab_function.js (djb2, 32-bit) so tests can reason about the split.

| Name | Kind | Signature | Notes |
|---|---|---|---|
| `djb2` | def | `(s: str) -> int` | see source |
| `variant_for` | def | `(visitor: str) -> str` | see source |

**Reading guide.** Read the code in this order; each entry says what the function takes, what it decides, what it calls and what it gives back, so you can follow the logic before reading the lines.

- `djb2` (line 4)
  - **Takes** `s` (`str`)
  - **Calls** `ord`
  - **Returns** `h`
- `variant_for` (line 11)
  - **Takes** `visitor` (`str`)
  - **Calls** `djb2`
  - **Returns** `'control' if djb2(visitor) % 2 == 0 else 'treatment-v2'`

<details>
<summary><code>gateway/experiment.py</code> (12 lines) &mdash; click to read the full file</summary>

```python
"""Same hash as edge/ab_function.js (djb2, 32-bit) so tests can reason about the split."""


def djb2(s: str) -> int:
    h = 5381
    for ch in s:
        h = ((h << 5) + h + ord(ch)) & 0xFFFFFFFF
    return h


def variant_for(visitor: str) -> str:
    return "control" if djb2(visitor) % 2 == 0 else "treatment-v2"
```

</details>

`gateway/handler.py` explained: Private backend handler: validate, select the variant's model config, call Bedrock.

| Name | Kind | Signature | Notes |
|---|---|---|---|
| `BadRequest` | class | `(ValueError)` | see source |
| `validate` | def | `(prompt) -> str` | Raises: `BadRequest('prompt is required')`; `BadRequest('prompt too long')`; `BadRequest('prompt rejected by policy')` |
| `handle` | def | `(event: dict, bedrock) -> dict` | see source |

**Reading guide.** Read the code in this order; each entry says what the function takes, what it decides, what it calls and what it gives back, so you can follow the logic before reading the lines.

- `validate` (line 19)
  - **Takes** `prompt`
  - **Decides on** `not isinstance(prompt, str) or not prompt.strip()`; `len(prompt) > MAX_PROMPT_CHARS`; `any((b in low for b in BLOCKED))`
  - **Calls** `any`, `BadRequest`
  - **Returns** `prompt.strip()`
  - **Raises** `BadRequest('prompt is required')`; `BadRequest('prompt too long')`; `BadRequest('prompt rejected by policy')`
- `handle` (line 30)
  - **Takes** `event` (`dict`), `bedrock`
  - **Calls** `invoke_model`, `loads`, `validate`, `read`, `dumps`
  - **Returns** `{'statusCode': 200, 'headers': {'x-experiment-group': group}, 'body': `; `{'statusCode': 400, 'body': json.dumps({'error': str(e)})}`

<details>
<summary><code>gateway/handler.py</code> (42 lines) &mdash; click to read the full file</summary>

```python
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
```

</details>

**Checkpoint 4.** Run `python -m pytest -v` again; the tests that exercise these files must still pass. If a test fails, the failure message names the exact function and the expected value.

## Deploy the infrastructure

> **Read this first.** The commands below create real AWS resources in your account, and some of them cost money while they exist. `terraform plan` is free and changes nothing, so always run it and read it before `apply`. When you finish experimenting run `terraform destroy` (see [Clean up](#clean-up)).

### Terraform root: `terraform`

Files: `main.tf`, `versions.tf`. Providers: aws.

**Variables you can set**

| Variable | Type | Default | Meaning |
|---|---|---|---|
| `model_arn` | `string` | `"arn:aws:bedrock:us-east-1::foundation-model/anthropic.claud` | see the file |

**Resources it creates and why each exists**

| Resource | Name | Purpose |
|---|---|---|
| `aws_vpc` | `home` | Virtual private network |
| `aws_subnet` | `private` | Subnet inside a VPC |
| `aws_security_group` | `handler` | Stateful firewall rules |
| `aws_security_group` | `endpoint` | Stateful firewall rules |
| `aws_security_group_rule` | `endpoint_in` | Supporting resource; see the file |
| `aws_vpc_endpoint` | `bedrock` | Private connection to an AWS service (PrivateLink / gateway endpoint) |
| `aws_iam_role` | `handler` | IAM role that a service or user assumes |
| `aws_iam_role_policy` | `invoke` | Inline permissions attached to a role |
| `aws_wafv2_web_acl` | `edge` | Web application firewall rules |

**Step 1. Move into the folder and download the providers**

```bash
cd terraform
terraform init
```
`init` downloads the provider plugins and prepares the working directory. It is safe to run repeatedly.

**Step 2. Format and validate** (catches typos and wrong argument names without touching AWS)

```bash
terraform fmt -check
terraform validate
```
You should see `Success! The configuration is valid.`

**Step 3. (Optional) override variables.** Create `terraform.tfvars` next to the `.tf` files. It is git-ignored, so values stay private:

```hcl
model_arn = "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-3-sonnet-20240229-v1:0"
```
**Step 4. Preview the changes**

```bash
terraform plan -out tfplan
```
Read the list. `+` means create, `~` update in place, `-` destroy. On a first run you should see only `+` lines. If you see anything you do not understand, stop and ask before continuing.

**Step 5. Apply exactly the plan you reviewed**

```bash
terraform apply tfplan
```
**Step 6. Confirm the result**

```bash
terraform output
terraform state list
```
<details>
<summary><code>terraform/main.tf</code> (152 lines) &mdash; click to read the full file</summary>

```hcl
provider "aws" {
  region = "us-east-1"
}

variable "model_arn" {
  type    = string
  default = "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-3-sonnet-20240229-v1:0"
}

data "aws_availability_zones" "az" {
  state = "available"
}

resource "aws_vpc" "home" {
  cidr_block           = "10.40.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "home-vpc" }
}

resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = aws_vpc.home.id
  cidr_block        = cidrsubnet(aws_vpc.home.cidr_block, 8, count.index)
  availability_zone = data.aws_availability_zones.az.names[count.index]
  tags              = { Name = "private-${count.index}" }
}

resource "aws_security_group" "handler" {
  name   = "gateway-handler"
  vpc_id = aws_vpc.home.id
  egress {
    description     = "HTTPS to the Bedrock endpoint only"
    from_port       = 443
    to_port         = 443
    protocol        = "tcp"
    security_groups = [aws_security_group.endpoint.id]
  }
}

resource "aws_security_group" "endpoint" {
  name   = "bedrock-endpoint"
  vpc_id = aws_vpc.home.id
}

resource "aws_security_group_rule" "endpoint_in" {
  type                     = "ingress"
  security_group_id        = aws_security_group.endpoint.id
  from_port                = 443
  to_port                  = 443
  protocol                 = "tcp"
  source_security_group_id = aws_security_group.handler.id
}

resource "aws_vpc_endpoint" "bedrock" {
  vpc_id              = aws_vpc.home.id
  service_name        = "com.amazonaws.us-east-1.bedrock-runtime"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.private[*].id
  security_group_ids  = [aws_security_group.endpoint.id]
  private_dns_enabled = true
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "handler" {
  name               = "edge-ai-gateway-backend"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy" "invoke" {
  role = aws_iam_role.handler.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["bedrock:InvokeModel"], Resource = var.model_arn }]
  })
}

resource "aws_wafv2_web_acl" "edge" {
  name  = "genai-edge"
  scope = "CLOUDFRONT"
  default_action {
    allow {}
  }
  rule {
    name     = "core"
    priority = 1
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "core"
      sampled_requests_enabled   = true
    }
  }
  rule {
    name     = "bad-inputs"
    priority = 2
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "bad-inputs"
      sampled_requests_enabled   = true
    }
  }
  rule {
    name     = "rate-limit"
    priority = 3
    action {
      block {}
    }
    statement {
      rate_based_statement {
        limit              = 100
        aggregate_key_type = "IP"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "rate-limit"
      sampled_requests_enabled   = true
    }
  }
  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "genai-edge"
    sampled_requests_enabled   = true
  }
}
```

</details>

<details>
<summary><code>terraform/versions.tf</code> (9 lines) &mdash; click to read the full file</summary>

```hcl
terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }
}
```

</details>

## Verify it works

The tests are the executable specification of the behaviour. Run them all, then one file or one test while you work:

```bash
python -m pytest -v
python -m pytest tests/ -k <word-in-test-name> -v
```
| Test file | Test | What it proves |
|---|---|---|
| `tests/test_gateway.py` | `test_variant_is_stable_and_roughly_even` | Variant is stable and roughly even. |
| `tests/test_gateway.py` | `test_handler_uses_variant_config` | Handler uses variant config. |
| `tests/test_gateway.py` | `test_bad_prompts_are_rejected_before_bedrock` | Bad prompts are rejected before bedrock. |
| `tests/test_gateway.py` | `test_invalid_json_is_400` | Invalid json is 400. |

To see that a test genuinely protects behaviour, break the code on purpose (for example change a threshold constant), run the tests, watch the matching test fail with a clear message, then undo the change.

**Further checks suggested by the project:**

- `pytest` covers variant assignment (stable, roughly 50/50), prompt validation and the handler against a fake Bedrock client.
- After deploying, `curl` the distribution twice with the same cookie and confirm the same `x-experiment-group`; send an oversized or malicious prompt and confirm a 4xx from WAF or the handler.

## How the CI pipeline protects you

`.github/workflows/ci.yml` runs automatically on every push and pull request on GitHub, so nobody can merge code that breaks the checks. Its steps, in order:


Open the **Actions** tab of your fork to watch it run. A red cross means a step failed; click it to read the log, fix the cause locally with the same command, and push again.

<details>
<summary><code>.github/workflows/ci.yml</code> (28 lines) &mdash; click to read the full file</summary>

```yaml
name: ci
on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12", cache: pip }
      - run: pip install -r requirements-dev.txt
      - run: python -m pytest -q

  terraform:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: hashicorp/setup-terraform@v3
        with: { terraform_version: 1.9.8 }
      - run: terraform -chdir=terraform fmt -check -recursive
      - run: terraform -chdir=terraform init -backend=false -input=false
      - run: terraform -chdir=terraform validate
```

</details>

## Make it your own

Follow this checklist to turn the project into your own, not a copy of mine:

1. **Fork or copy.** Click *Fork* on GitHub (or `git clone` then delete `.git` and run `git init`) so history starts clean.
2. **Rename identifiers.** Search for the project's resource and package names and replace them with yours: `git grep -n "<old-name>"`.
3. **Set your own values.** Put your region, domain names and sizing in `terraform.tfvars`; nothing account-specific is committed. Never commit state files or credentials.
4. **Change one resource at a time.** Edit a `.tf` file, run `terraform plan`, read the diff, apply, and commit. Small steps are easy to roll back.
5. **Keep the tests green.** They are your safety net when you change thresholds, schemas or rules.
6. **Update the diagram** in `docs/architecture.svg` and the notes in `docs/architecture.md` whenever the design changes, so the documentation stays true.
7. **Never commit secrets or account IDs.** Use environment variables or a secret manager; `.gitignore` already excludes common secret files.

### Design decisions you should understand before changing anything

| Challenge | Approach |
|---|---|
| Random assignment per request | Hashing a stable visitor id gives a sticky group; the function sets a cookie so users do not flip variants |
| Prompt abuse | Length and content checks in the handler plus WAF managed rules and rate limiting |
| Public exposure | No public IPs, endpoint security group allows 443 only from the handler |
| Over-broad model access | IAM allows invoke on one model ARN, not `bedrock:*` |

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `python` is not recognized | Python not on PATH | Reinstall and tick *Add python.exe to PATH*; or use `py` on Windows |
| `ModuleNotFoundError` when running tests | Virtual environment not active or dependencies not installed | Activate `.venv`, then re-run the install command |
| PowerShell: *running scripts is disabled* | Execution policy | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `pytest` collects 0 tests | Wrong directory | Run it from the repository root, where `conftest.py` lives |
| `Error: No valid credential sources found` | AWS credentials missing or expired | `aws sso login` or `aws configure`, then `aws sts get-caller-identity` |
| `AccessDenied` during apply | The IAM identity lacks permission | Attach the permissions the failing service needs; the message names the action |
| `BucketAlreadyExists` / name taken | S3 and some other names are global | Add a unique suffix variable to the name |
| `Error acquiring the state lock` | A previous run was interrupted | Confirm nobody else is running, then `terraform force-unlock <ID>` |
| Plan wants to destroy something unexpectedly | Resource renamed or moved | Use `terraform state mv` or a `moved` block instead of recreating |
| Provider download fails (`PROTOCOL_ERROR`, timeout) | Flaky network | Re-run `terraform init`; set `TF_PLUGIN_CACHE_DIR` to cache providers |

## Clean up

Destroy cloud resources as soon as you finish so they stop costing money:

```bash
terraform destroy
```
Review the list, type `yes`, and wait. Afterwards check the AWS console (or `terraform state list`, which should be empty). Some resources such as KMS keys are scheduled for deletion after a waiting period; that is normal.

Leave the Python environment with `deactivate` and delete the `.venv` folder when you no longer need it.

## Further reading

- [Terraform AWS provider docs](https://registry.terraform.io/providers/hashicorp/aws/latest/docs)
- [pytest documentation](https://docs.pytest.org/)
- [AWS documentation](https://docs.aws.amazon.com/)
- [Amazon Bedrock documentation](https://docs.aws.amazon.com/bedrock/)
- [GitHub Actions documentation](https://docs.github.com/actions)

- Architecture write-up for this repo: [architecture.md](architecture.md)

