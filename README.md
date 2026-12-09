# Serverless URL Shortener (AWS Lambda + API Gateway + DynamoDB, Terraform)

[![CI](https://github.com/WAELTOUKEBRI/serverless-url-shortener/actions/workflows/ci.yml/badge.svg)](https://github.com/WAELTOUKEBRI/serverless-url-shortener/actions/workflows/ci.yml)

A small serverless API that shortens URLs, built to practise the serverless part of my AWS labs as real, reproducible code.

```
client ──► API Gateway (REST API, Lambda proxy) ──► Lambda (Python 3.12) ──► DynamoDB
                                                        │
                                                        └── function logs (CloudWatch Logs)
```

| Route | Result |
|---|---|
| `GET /health` | `200 {"status": "ok"}` |
| `POST /links` with `{"url": "https://..."}` | `201 {"code": "...", "path": "/<code>"}` |
| `GET /{code}` | `301` redirect to the stored URL, or `404` |

## Design choices

- **Least-privilege IAM**: the function may only `GetItem`/`PutItem` on its own table and write to its own log group.
- **No silent overwrite**: codes are written with a conditional put (`attribute_not_exists`) and regenerated on collision.
- **Input validation**: only `http(s)` URLs up to 2048 characters; malformed codes never reach DynamoDB.
- **Operability**: function logs with a retention period, stage throttling, point-in-time recovery on the table.
- **REST API rather than HTTP API**: the HTTP API (API Gateway v2) is not part of LocalStack's free plan, so the project uses the REST API with Lambda proxy integration. The handler accepts both event formats.
- **One codebase, two targets**: the same Terraform deploys to LocalStack (`use_localstack = true`) or to an AWS account.

## Run it locally with LocalStack

Requirements: Docker, Terraform >= 1.6, Python 3.12+, and [LocalStack](https://www.localstack.cloud/) running (`localstack start -d`).

```bash
# Unit tests and lint
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
ruff check . && pytest -q

# Deploy, test end to end, destroy
cd terraform
terraform init
terraform apply -var-file=localstack.tfvars -auto-approve
../scripts/smoke_test.sh "$(terraform output -raw base_url)"
terraform destroy -var-file=localstack.tfvars -auto-approve
```

## CI pipeline (GitHub Actions)

Every push runs three jobs:

| Job | What it does |
|---|---|
| `checks` | Ruff lint and format check, unit tests, `terraform fmt` and `terraform validate` |
| `security` | Gitleaks on the **full git history**, Trivy misconfiguration scan of the Terraform (fails on HIGH/CRITICAL) |
| `e2e` | Starts LocalStack, `terraform apply`, runs the end-to-end smoke test, then `terraform destroy` |

Supply chain: every action is pinned to a full commit SHA and every tool image to a fixed version, because version tags can be rewritten (as in the March 2026 `trivy-action` compromise).

## Status

- Unit tests and the end-to-end smoke test run against LocalStack, locally and in CI.
- Not yet deployed to a real AWS account.
