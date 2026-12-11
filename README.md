# Group 2 – Cloud Computing (CLCO)

Repository of Group 2 for the course *Cloud Computing* at FH Technikum Wien.
Infrastructure is provisioned on Microsoft Azure with **Terraform** (remote state via Entra ID RBAC), deployed passwordlessly with **GitHub Actions (OIDC)**, and protected by **PR reviews** and **manual deployment approvals**.

## Repository structure

| Path | Content |
|---|---|
| `labs/lab2/` | Lab 2 Terraform configuration (Resource Group + Storage Account & private container) |
| `labs/lab3/` | Lab 3 Terraform configuration (Container Apps, ACR, Table Storage, Key Vault, RBAC, Log Analytics & Application Insights) |
| `labs/lab3/app/` | Lab 3 multi-user **FastAPI** ToDo web app (`Dockerfile` + `pytest` suite included) |
| `labs/lab4/` | Lab 4 security scripts & scanner configuration (`assign-policies.ps1`, `trivy.yaml`) |
| `.github/workflows/lab2-terraform.yml` | Lab 2 CI/CD pipeline (lint, plan, manual approval, apply, manual destroy) |
| `.github/workflows/lab3-terraform.yml` | Lab 3 CI/CD pipeline (FastAPI tests, Terraform lint/plan/approve/apply, Docker/ACR Container App deploy + `/health` check, manual destroy) |
| `.github/workflows/lab4-security-scan.yml` | Lab 4 DevSecOps pipeline (SHA-pinned checkout + SHA-256 verified Trivy secret, IaC, Dockerfile & image scans) |
| `.github/dependabot.yml` | Automated dependency update PRs (`pip`, `docker`, `terraform`, `github-actions`) |
| `docs/lab2-documentation.md` | Detailed Lab 2 architecture, walkthrough, and troubleshooting |
| `docs/lab3-documentation.md` | Detailed Lab 3 architecture, walkthrough, AI workflow, and presentation outline |
| `docs/lab3-handoff.md` | Parallel teammate & AI agent handoff specification for PR #2 and PR #3 |
| `docs/lab4-security-concept.md` | Lab 4 security concept for Lab 3 (regulations & OWASP, Azure Policy, Trivy findings, identity & network) |
| `docs/images/` | Screenshots used in the documentation |

## Labs at a glance

### Lab 2 – Terraform & GitHub Actions Foundation
- **Resources:** Resource Group `rg-group2-lab2` (`austriaeast`), Storage Account (Standard, LRS, TLS 1.2, no public blob access), and private container `demo`.
- **Remote state:** `rg-terraform-state` / `terraformcloudcomp` / `tfstate` / `lab2.tfstate` (Entra ID RBAC, no storage keys).

### Lab 3 – Multi-User ToDo Mini App on Azure
- **Region:** `germanywestcentral` (allowed across all teammates' Azure for Students subscriptions).
- **Resources (`rg-group2-lab3`):**
  - **Azure Container Apps (`cae-group2-lab3` / `app-group2-lab3`) + Azure Container Registry (`acrgroup2lab3<suffix>`):** Serverless container hosting (Consumption plan, scales `0–2` replicas, HTTPS-only ingress) running the containerized **FastAPI** ToDo web UI and REST API
  - **Azure Storage Account (Table Storage):** `todos` (partitioned per user via `PartitionKey = username`) and `users`
  - **Azure Key Vault (RBAC):** stores the Terraform-generated `session-secret` used to sign `HttpOnly` session cookies (loaded at runtime via Managed Identity)
  - **User-Assigned Managed Identity (`id-group2-lab3-app`) + Least-Privilege RBAC:** *AcrPull* (ACR), *Storage Table Data Contributor* (Storage Account), and *Key Vault Secrets User* (Key Vault)
  - **Log Analytics Workspace (`log-group2-lab3`) + Application Insights (`appi-group2-lab3`):** Container logs, OpenTelemetry request/dependency telemetry, and Azure *Application Map*
- **Remote state:** `rg-terraform-state` / `terraformcloudcomp` / `tfstate` / `lab3.tfstate` (separate from Lab 2).
- **App features:** User registration/login/logout (`scrypt` + Key Vault-signed `HttpOnly` cookies), strict per-user ToDo isolation, create/toggle/filter (*All / Open / Done*)/delete ToDos, public `/health` endpoint reporting storage, Key Vault, and telemetry status, plus 16 automated `pytest` tests.

## CI/CD Pipelines (No `-auto-approve`)

Both Lab 2 and Lab 3 pipelines use **OIDC** (zero static secrets), **plan fingerprint verification**, and a **manual approval gate** (`azure-apply`) — `-auto-approve` is not used anywhere:

```
Pull request  ->  App Tests (Lab 3) + Lint  ->  Plan (PR comment)
Push to main  ->  App Tests (Lab 3) + Lint  ->  Plan  ->  Approve (azure-apply)  ->  Apply (saved tfplan)  ->  Deploy App + /health (Lab 3)
Manual run    ->  Plan destroy  ->  Approve destroy (azure-apply)  ->  Destroy (saved tfplan)
```

- Pipelines trigger only when relevant paths change (`labs/lab2/**` or `labs/lab3/**` and their workflow files).
- On `main`, if Terraform detects no infrastructure changes (e.g., Python-only PRs in Lab 3), `Approve` and `Apply` are skipped and `Deploy FastAPI App` runs automatically after `App Test`.
- Because this repository is public, raw `tfplan` files are never uploaded as artifacts; only a SHA-256 fingerprint of planned resource actions is passed between `plan` and `apply`/`destroy`.

### GitHub Governance & Configuration

- **Branch Protection on `main`:** Pull Request with at least **1 approving review** required (`enforce_admins: true`), no force-push, no branch deletion.
- **Environments:**
  - `azure` — OIDC federated credential target for `id-group2-github`
  - `azure-apply` — Required Reviewer (`Manu-Zaser`), restricted to branch `main` (gates `apply` and `destroy`)
- **Repository variables (not secrets):** `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`
- **Managed identity roles (`id-group2-github`):** *Contributor*, *Role Based Access Control Administrator*, *Key Vault Secrets Officer* (subscription), and *Storage Blob Data Contributor* (state storage account).

## Local Usage (Optional)

### Terraform checks (Lab 2 or Lab 3)
Requires Terraform `>= 1.9, < 2.0`, TFLint, and Azure CLI (`az login`).

```bash
cd labs/lab3   # or labs/lab2
terraform init -backend-config=backend.hcl
terraform fmt -check -recursive -diff
terraform validate
tflint --init && tflint --format compact
terraform plan
```

### Run & test the Lab 3 FastAPI app locally
Runs locally without Azure credentials using the automatic in-memory fallback repositories:

```bash
cd labs/lab3/app
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
PYTHONPATH=. pytest -v           # Windows PowerShell: $env:PYTHONPATH="."; pytest -v
uvicorn main:app --reload        # http://127.0.0.1:8000
```

Do not commit state files, plan files, `*.tfvars`, `.venv/`, or `local/` (all excluded via `.gitignore`).

## Documentation

- [Lab 2 Documentation](docs/lab2-documentation.md)
- [Lab 3 Documentation](docs/lab3-documentation.md)
- [Lab 3 Teammate & AI Agent Handoff](docs/lab3-handoff.md)
- [Lab 4 Security Concept](docs/lab4-security-concept.md)
