# Group 2 – Cloud Computing (CLCO)

Repository of Group 2 for the course *Cloud Computing* at FH Technikum Wien.
Infrastructure is deployed on Microsoft Azure with Terraform and automated with GitHub Actions.

## Repository structure

| Path | Content |
|---|---|
| `labs/lab2/` | Terraform configuration for Lab 2 (resource group + storage account) |
| `.github/workflows/lab2-terraform.yml` | CI/CD pipeline: lint, plan, apply, manual destroy |
| `docs/lab2-documentation.md` | Detailed "how we did this" documentation of Lab 2 |
| `docs/images/` | Screenshots used in the documentation |

## Lab 2 at a glance

- **Service:** Azure Resource Group `rg-group2-lab2` with a Storage Account (Standard, LRS, TLS 1.2, no public access) and a private blob container.
- **Region:** `austriaeast` (the subscription policy only allows `austriaeast`, `germanywestcentral`, `francecentral`, `switzerlandnorth`, `belgiumcentral`).
- **Remote state:** Azure Storage account `terraformcloudcomp`, container `tfstate`, key `lab2.tfstate`, in resource group `rg-terraform-state`. Access via Microsoft Entra ID (RBAC), no storage keys.
- **Authentication:** GitHub Actions authenticates to Azure via OIDC (workload identity federation) using the managed identity `id-group2-github`. No secrets are stored.
- **Versions:** Terraform `>= 1.9, < 2.0`, provider `hashicorp/azurerm ~> 4.0`.

## Pipeline

```
Pull request  ->  Lint  ->  Plan (comment on PR)
Push to main  ->  Lint  ->  Plan  ->  Apply
Manual run    ->  Destroy (requires typing "destroy")
```

| Job | Runs on | Description |
|---|---|---|
| Lint | PR, push to `main` | `terraform fmt -check`, `terraform validate`, TFLint (azurerm ruleset) |
| Plan | PR, push to `main` | OIDC login, `terraform plan`, result in job summary and PR comment |
| Apply | push to `main` only | `terraform apply -auto-approve` |
| Destroy | manual (`workflow_dispatch`) | `terraform destroy -auto-approve` after confirmation input |

The pipeline only triggers when files in `labs/lab2/` or the workflow file change.

### GitHub configuration required

- Environment: `azure`
- Repository **variables** (not secrets): `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`
- Federated credential on the managed identity for `FH-Technikum-CLCO/group2`, entity *Environment* `azure`
- Roles for the managed identity: *Contributor* (subscription) and *Storage Blob Data Contributor* (state storage account)

## Working with this repository

1. Create a branch and make changes in `labs/lab2/`.
2. Open a pull request to `main`. Lint and Plan run; review the plan in the PR comment.
3. Merge. The push to `main` runs Apply.
4. To remove all resources: *Actions → Lab 2 - Terraform → Run workflow* and enter `destroy`.

### Local usage (optional)

Requires Terraform >= 1.9, TFLint and Azure CLI.

```bash
az login
cd labs/lab2
terraform init -backend-config=backend.hcl
terraform fmt -check -recursive
terraform validate
tflint --init && tflint
terraform plan
```

Do not commit state files, plan files or `*.tfvars` (they are in `.gitignore`).

## Documentation

See [docs/lab2-documentation.md](docs/lab2-documentation.md) for architecture, step-by-step walkthrough, troubleshooting and manual steps.
