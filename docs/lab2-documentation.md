# Lab 2 – Deploying Azure with Terraform and GitHub Actions (Group 2)

Cloud Computing (CLCO), FH Technikum Wien. Everything in this document was done in the repository `FH-Technikum-CLCO/group2` (work on feature branches, merged into `main` via pull requests).

![Azure Foundation & OIDC Setup](images/01-azure-setup.png)

---

## 1. Starting Point & Architecture Overview

### Already in place from the last lecture

| Item | Value |
|---|---|
| Subscription | Azure for Students (ID stored as a GitHub variable) |
| Allowed regions (policy) | `austriaeast`, `germanywestcentral`, `francecentral`, `switzerlandnorth`, `belgiumcentral` |
| State resource group | `rg-terraform-state` (`austriaeast`) |
| State storage account | `terraformcloudcomp` |
| State blob container | `tfstate` |
| Managed identity for GitHub | `id-group2-github` (Client ID stored as a GitHub variable) |
| GitHub repo | `FH-Technikum-CLCO/group2` |
| GitHub environment | `azure` (federated credential) |
| GitHub repository variables | `AZURE_CLIENT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_TENANT_ID` |

### Goal of Lab 2

Deploy a small Azure service with Terraform, and run the whole workflow (lint → plan → apply, plus an optional destroy) from a GitHub Actions pipeline. No credentials are stored anywhere.

### How the pieces fit together

```mermaid
flowchart LR
  Dev[Developer] -->|push branch / open PR| GH[GitHub repo]
  GH --> Lint[Lint: fmt, validate, TFLint]
  Lint --> Plan[Plan + PR comment]
  Plan -->|merge to main| Apply[Apply]
  Plan -. OIDC token .-> Entra[Microsoft Entra ID]
  Apply -. OIDC token .-> Entra
  Entra -->|short-lived access token| MI[id-group2-github]
  MI --> Azure[Azure resources: rg-group2-lab2]
  MI --> State[(Remote state: terraformcloudcomp/tfstate/lab2.tfstate)]
```

- **Terraform** describes the desired infrastructure as code (`labs/lab2/*.tf`).
- **Remote state** lives in an Azure blob (`lab2.tfstate`). Because it is shared and locked (blob lease), the pipeline and every team member see the same state.
- **GitHub Actions** runs Terraform on GitHub-hosted runners.
- **OIDC**: the runner requests a signed token from GitHub; Azure trusts it through the federated credential (subject: this repository plus environment `azure`; GitHub encodes org and repo as numeric IDs in the subject, e.g. `repo:FH-Technikum-CLCO@<org-id>/group2@<repo-id>:environment:azure`) and issues a short-lived access token for `id-group2-github`. No client secret exists that could leak.

---

## 2. The Deployed Azure Service

**Resources:** one Resource Group (`rg-group2-lab2`), one **Storage Account** (`stgroup2lab2<random6>`, Standard / LRS / StorageV2, TLS 1.2 minimum, no public blob access) and one private blob container `demo`.

**What it does technically:** Azure Storage is a highly durable, massively scalable object store (blobs, files, queues, tables). A blob container holds arbitrary files addressed via HTTPS.

**Typical use in practice:** static website hosting, backups and archives, data lakes, application uploads/media, log and artifact storage, and – as in this very lab – Terraform remote state.

**Why we chose it:**
- Practically free for a lab (pay-per-GB; empty account costs ~nothing; LRS is the cheapest redundancy).
- Fast to create and destroy.
- Shows the globally unique name problem (solved with `random_string`).
- Other options we considered: *Log Analytics Workspace* (free tier of ingestion, but less visible), *Key Vault* (cheap, but needs access-policy/RBAC extras and has soft-delete purge issues when destroying and recreating).

---

## 3. Step-by-Step Walkthrough (Chronological)

### Step 1 – Inspect the workspace
```powershell
git status; git remote -v; git branch -a
git ls-remote origin
```
Result: local folder `group2` was an empty git repo with no commits, remote `origin` = `https://github.com/FH-Technikum-CLCO/group2.git` (the HTTPS equivalent of the SSH URL), and the remote was empty as well. So nothing needed to be cloned. Terraform, TFLint and Azure CLI were **not installed** on this machine at that point (checked with `Get-Command`); we installed them later, see Step 7.

### Step 2 – Create a feature branch
```powershell
git checkout -b add-terraform-pipeline
```
We never commit directly to `main`; `main` is the trigger for *apply*.

### Step 3 – Create folder structure
```powershell
New-Item -ItemType Directory -Force labs/lab2,.github/workflows,docs/images
```

### Step 4 – Files created

| File | Purpose |
|---|---|
| `.gitignore` | Keeps `.terraform/`, `*.tfstate*`, plan files (`*.tfplan`, `plan.txt`), `*.tfvars` out of git |
| `labs/lab2/versions.tf` | `required_version = ">= 1.9, < 2.0"`, providers `azurerm ~> 4.0` and `random ~> 3.6`, empty `backend "azurerm" {}`, provider block |
| `labs/lab2/backend.hcl` | Backend values: RG `rg-terraform-state`, storage `terraformcloudcomp`, container `tfstate`, key `lab2.tfstate`, `use_azuread_auth = true` |
| `labs/lab2/variables.tf` | `location` (default `austriaeast`, validated against allowed regions), `project`, `environment`, `tags` |
| `labs/lab2/main.tf` | Resource group, `random_string`, storage account, private container |
| `labs/lab2/outputs.tf` | RG name, storage account name, container name, blob endpoint |
| `labs/lab2/.tflint.hcl` | TFLint config with `terraform` and `azurerm` rulesets |
| `.github/workflows/lab2-terraform.yml` | The pipeline (lint, plan, apply, destroy) |
| `docs/lab2-documentation.md`, `docs/images/.gitkeep` | This document and the screenshot folder |

### Step 5 – Key configuration choices and why

- **Partial backend + `backend.hcl`:** the backend block cannot use variables; keeping values in `backend.hcl` keeps `versions.tf` generic. Lint can run `init -backend=false` without Azure access.
- **`use_azuread_auth = true`:** Terraform talks to the blob container with the Entra ID identity (RBAC role *Storage Blob Data Contributor*) instead of storage account access keys. No keys to store or rotate.
- **OIDC instead of static secrets:** only IDs (client, tenant, subscription) are needed, and they are not secret, hence GitHub *variables* rather than secrets. `ARM_USE_OIDC=true` lets the provider use the GitHub token; `azure/login@v2` additionally logs in the Azure CLI.
- **`resource_provider_registrations = "none"`:** the student subscription's identity may not be allowed to register resource providers; the default (`core`) would fail on that.
- **`random_string` suffix:** storage account names must be globally unique.
- **`concurrency` group per ref:** serializes runs on `main` (apply/destroy); PR plans run per PR, so they are not blocked while a `main` run waits for approval. The state lock (blob lease, `-lock-timeout=5m`) handles the rest.
- **Job permissions:** `id-group2-github` token needs `id-token: write`; the PR comment needs `pull-requests: write`.
- **Environment `azure` on plan/apply/destroy:** the federated credential only matches tokens issued for this environment, so each job touching Azure must declare it.
- **`terraform_wrapper: false` in the plan job** so the exit code and output are handled by our own shell script (`-detailed-exitcode`: 0 no change, 2 changes, 1 error).

### Step 6 – Pipeline overview (`lab2-terraform.yml`)

| Job | Trigger | What it does |
|---|---|---|
| **Lint** | PR and push to `main` (when `labs/lab2/**` changes) | `terraform fmt -check`, `init -backend=false`, `validate`, `tflint --init` + `tflint` |
| **Plan** | After Lint, same triggers | OIDC login, `init -backend-config=backend.hcl`, `plan`, writes plan to job summary, posts/updates PR comment |
| **Approve apply** | Only `push` to `main`, if the plan has changes | Waits for a reviewer to approve (environment `azure-apply` with *Required reviewers*), no Azure access |
| **Apply** | After Plan + approval | OIDC login, `init`, re-plan into `tfplan`, check it matches the approved plan, `terraform apply tfplan` (no `-auto-approve`) |
| **Plan destroy** | Only `workflow_dispatch` with input `confirm_destroy = destroy` | OIDC login, `init`, `terraform plan -destroy -out=tfplan`, writes destroy plan & fingerprint to job summary |
| **Approve destroy** | After Plan destroy, if resources exist to destroy | Same manual approval gate (`azure-apply` with *Required reviewers*, `main` only), no Azure access |
| **Destroy (manual)** | After Plan destroy + approval | OIDC login, `init`, re-plan destroy into `tfplan`, check fingerprint matches, `terraform apply tfplan` (no `-auto-approve`) |

![Pull Request Terraform Plan Comment](images/02-pr-plan-comment.png)

![GitHub Actions Pipeline Run](images/03-pipeline-run.png)

After merging the PR, the run on `main` executed all three jobs (Lint 15s, Plan 33s, Apply 2m 56s):

![Pipeline Run on main after Merge](images/03-pipeline-run-after-merge.png)

### Step 7 – Local verification

Installed the tools with winget and ran the same checks the Lint job runs:
```powershell
winget install --id Hashicorp.Terraform -e
winget install --id TerraformLinters.tflint -e
cd labs/lab2
terraform fmt -check -recursive      # OK
terraform init -backend=false        # OK (also creates .terraform.lock.hcl, which we commit)
terraform validate                   # "Success! The configuration is valid."
tflint --init; tflint                # azurerm ruleset 0.27.0, no findings
```
Versions used: Terraform 1.17.2, TFLint 0.66.0.

### Step 8 – Commit and push (done by the team)
```powershell
git add .
git commit -m "Add Lab 2 Terraform config, pipeline and documentation"
git push -u origin add-terraform-pipeline
```
Then open the PR (see section 6).

### Step 9 – Result
![Deployed Azure Service & Remote State](images/04-deployed-service.png)

After merging PR #1, the pipeline run on `main` applied the configuration successfully. In the Azure Portal we confirmed the resource group `rg-group2-lab2` (Austria East, with the four tags `course`, `environment`, `managed_by`, `project`) containing the storage account `stgroup2lab2u09vn2`, and the state blob `lab2.tfstate` in `terraformcloudcomp/tfstate`.

---

## 4. How the GitHub Actions Pipeline Actually Works (Deep Dive)

This section explains what `.github/workflows/lab2-terraform.yml` does step by step under the hood—from event triggers and OIDC authentication to state locking and each individual job.

### 4.1 Triggers, Path Filters, and Job Routing

The workflow listens to three GitHub events (`on:`):

1. **`pull_request`** (only when files under `labs/lab2/**` or `.github/workflows/lab2-terraform.yml` change)
2. **`push` to `main`** (same path filter — changing `README.md` or `docs/**` does **not** trigger Terraform)
3. **`workflow_dispatch`** (manual trigger in the GitHub Actions UI, requiring a text input `confirm_destroy`)

Each job uses `if:` and `needs:` conditions so the right stages execute for each event:

| Trigger | `lint` | `plan` | `apply` | `destroy` |
|---|---|---|---|---|
| Pull Request (`labs/lab2/**`) | Runs | Runs (after `lint`) + comments on PR | Skipped | Skipped |
| Push / Merge to `main` (`labs/lab2/**`) | Runs | Runs (after `lint`) | Runs after `plan` **and manual approval** (`approve` job), only if the plan has changes | Skipped |
| Manual `workflow_dispatch` with `destroy` | Skipped | Skipped | Skipped | Runs `plan-destroy` → `approve-destroy` (manual approval) → `destroy` (only if resources exist) |
| Manual `workflow_dispatch` with anything else | Skipped | Skipped | Skipped | Skipped |

### 4.2 Concurrency & State Locking (Two Layers of Protection)

Two mechanisms prevent parallel runs from corrupting Azure resources or Terraform state:

- **GitHub Actions concurrency (`concurrency: group: lab2-terraform-${{ github.ref }}`, `cancel-in-progress: false`):** Only one run per ref runs at a time, i.e. all runs on `main` (apply, manual destroy) are serialized, while each PR has its own group. If another run is triggered meanwhile, it waits (pending) instead of cancelling the running one (cancelling mid-`apply` could leave resources half-provisioned and leave a stale state lock behind). GitHub keeps only one pending run per group; if even more runs arrive, older pending ones are replaced by the newest (fine on `main`, the newest commit contains all earlier changes). The group is per ref on purpose: with one global group, a `main` run waiting for approval would block every PR plan, and new PR runs could even replace a pending `main` run.
- **`-lock-timeout=5m`** on plan/apply: if a PR plan and an apply touch the state at the same moment, Terraform waits for the lease instead of failing immediately.
- **Azure Storage blob lease (Terraform state locking):** When `terraform plan`, `apply`, or `destroy` accesses `terraformcloudcomp/tfstate/lab2.tfstate`, Terraform automatically acquires an Azure Blob **lease** (lock) on the file and releases it when done. This protects the state even if a developer runs Terraform locally at the same time as the pipeline.

### 4.3 How OIDC Authentication Works (Zero Static Secrets)

No client secrets, passwords, or storage account keys are stored in GitHub. Instead, jobs that talk to Azure declare `environment: azure` and `permissions: id-token: write`:

```mermaid
sequenceDiagram
  participant Runner as GitHub Actions Runner
  participant GHOIDC as GitHub OIDC Provider
  participant Entra as Microsoft Entra ID
  participant Storage as Azure Storage (tfstate)
  participant ARM as Azure Resource Manager

  Runner->>GHOIDC: Request OIDC JWT (id-token: write, env: azure)
  GHOIDC-->>Runner: Signed JWT (sub: this repo + environment azure)
  Runner->>Entra: Exchange JWT + AZURE_CLIENT_ID & AZURE_TENANT_ID
  Entra->>Entra: Verify JWT signature & match Federated Credential (gh-azure)
  Entra-->>Runner: Short-lived Entra ID access token for id-group2-github
  Runner->>Storage: Read / lock / write lab2.tfstate (RBAC: Storage Blob Data Contributor)
  Runner->>ARM: Plan / Apply / Destroy resources (RBAC: Contributor)
```

Two details are important here:
- **Why `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, and `AZURE_SUBSCRIPTION_ID` are GitHub *variables* (not secrets):** These GUIDs are identifiers, not credentials. On their own they grant no access; Entra ID only issues a token when presented with a freshly signed GitHub OIDC JWT whose `sub` (subject) claim matches the federated credential `gh-azure` on `id-group2-github` (restricted to repository `FH-Technikum-CLCO/group2` and environment `azure`).
- **How both Azure CLI and Terraform authenticate:**
  - `azure/login@v2` performs the OIDC login for the Azure CLI (`az`).
  - The workflow-level `env:` block sets `ARM_USE_OIDC="true"`, `ARM_USE_AZUREAD="true"`, `ARM_CLIENT_ID`, `ARM_TENANT_ID`, and `ARM_SUBSCRIPTION_ID`. Terraform's `azurerm` provider and `azurerm` remote backend read these environment variables directly to request an OIDC token and talk to Azure Storage via Entra ID RBAC (`use_azuread_auth = true` in `backend.hcl`) instead of storage access keys.
- **Least-privilege separation across two planes:**
  - **Data plane:** *Storage Blob Data Contributor* on `terraformcloudcomp` allows reading, writing, and locking `lab2.tfstate`.
  - **Control plane:** *Contributor* on the subscription allows creating/updating/deleting resources (still constrained by the subscription's Allowed Regions Azure Policy).

### 4.4 Job-by-Job Walkthrough

Every job starts on a **fresh, isolated `ubuntu-latest` runner** (jobs do not share a local filesystem), which is why each job checks out the repository and installs Terraform independently.

#### 1. `lint` — Static Quality Gate (No Azure Access)
- **Isolation:** Does *not* use `environment: azure` or `id-token: write`, so untrusted or broken code is validated before ever authenticating to Azure.
- **Steps:**
  1. `actions/checkout@v4` clones the repository.
  2. `hashicorp/setup-terraform@v3` installs Terraform `~> 1.9`.
  3. `terraform fmt -check -recursive -diff` verifies canonical formatting without modifying files (fails with a diff if any `.tf` file is unformatted).
  4. `terraform init -backend=false -input=false` downloads the providers pinned in `.terraform.lock.hcl` without connecting to Azure remote state.
  5. `terraform validate` checks HCL syntax, resource arguments, and internal references.
  6. `terraform-linters/setup-tflint@v4` + `tflint --init` + `tflint --format compact` loads the `azurerm` ruleset (`0.27.0` from `.tflint.hcl`, passing `GITHUB_TOKEN` to avoid GitHub API rate limits) and checks Azure-specific rules (the azurerm ruleset mainly catches invalid values such as unknown VM sizes or SKUs; for our small storage setup it finds little, but it is a cheap safety net).

#### 2. `plan` — Execution Plan, Summary & PR Comment
- **Gate:** `needs: lint` ensures `plan` only runs if all static checks pass.
- **Permissions:** Adds `id-token: write` (for OIDC) and `pull-requests: write` (to post/update PR comments).
- **Why `terraform_wrapper: false`:** By default, `hashicorp/setup-terraform` installs a small wrapper script around the `terraform` binary that captures stdout/stderr as step outputs. We disable it so that our own Bash step handles the raw output and the exact exit code of `terraform plan` (with the wrapper this works too, but plain Bash is simpler and more predictable).
- **Plan execution & exit codes:**
  ```bash
  set +e
  terraform plan -input=false -no-color -detailed-exitcode -out=tfplan > plan.txt 2>&1
  code=$?
  cat plan.txt
  if [ "$code" -eq 1 ]; then exit 1; fi
  exit 0
  ```
  With `-detailed-exitcode`, Terraform returns `0` (no changes), `2` (changes planned — normal!), or `1` (error). Using `set +e` prevents Bash from treating exit code `2` as a failure, so the step only fails on `1`.
- **Job summary (`if: always()`):** Appends up to the last 60,000 bytes of `plan.txt` to `$GITHUB_STEP_SUMMARY`, rendering the plan directly on the GitHub Actions run summary page—even if the plan failed.
- **Idempotent PR comment (`actions/github-script@v7`):** Runs only on `pull_request` events (`if: github.event_name == 'pull_request' && always()`). It embeds an invisible HTML marker (`<!-- lab2-terraform-plan -->`) in the comment body and searches existing PR comments for that marker: if one already exists, it **updates** it in place instead of posting duplicate comments on every new commit.

#### 3. `approve` + `apply` — Approved Deployment on `main` (no `-auto-approve`)

Originally the apply job ran `terraform apply -input=false -auto-approve`, which re-planned on `main` and applied whatever came out, without anybody looking at that plan. We replaced it with a manual approval gate and a saved plan:

- **Guard:** only on `push` to `main` **and** only if the Plan job found changes (`-detailed-exitcode` = 2 → job output `has_changes=true`). Pull requests can never trigger `apply`, and runs without changes do not ask for approval.
- **Plan fingerprint:** the Plan job runs `terraform show -json tfplan` and reduces it with `jq` to a sorted list of *resource address + action* (e.g. `azurerm_storage_account.this: ["update"]`). Its SHA-256 hash is a job output and shown in the job summary together with the readable change list.
- **`approve` job:** uses the environment `azure-apply`, which has *Required reviewers*. The run pauses until a reviewer has read the plan in the Plan job summary and clicked *Review deployments → Approve and deploy*. The job itself has no Azure access (the federated credential only trusts environment `azure`, so the gate is a separate job).
- **`apply` job:** OIDC login, `terraform init`, then `terraform plan -out=tfplan` again and compares the fingerprint with the approved one. If they differ (someone changed the infrastructure or state in the meantime), the job fails **before** applying anything. Otherwise it runs `terraform apply -input=false tfplan`. Applying a saved plan file never prompts, so `-auto-approve` is not needed, and Terraform rejects the file if the state changed after it was created ("stale plan").
- **Why not upload `tfplan` as an artifact and apply it directly?** A saved plan contains a copy of the state, including sensitive attributes such as the storage account access keys. Our repository is public, and artifacts of public repositories can be downloaded by any logged-in GitHub user. Only the hash leaves the Plan job; the re-plan in the apply job never leaves the runner.

#### 4. `plan-destroy` + `approve-destroy` + `destroy` — Guarded & Approved Manual Teardown (no `-auto-approve`)
- **Guard:** Runs **only** when manually triggered (`workflow_dispatch`) **and** the user explicitly types `destroy` into the `confirm_destroy` input.
- **Plan & approval:** `plan-destroy` runs `terraform plan -destroy -out=tfplan`, computes the same resource-action fingerprint, and writes the list of resources to be destroyed to the job summary. If resources exist (`has_changes=true`), `approve-destroy` pauses at the same `azure-apply` environment (*Required reviewers*, `main` branch only) until a reviewer approves.
- **Execution:** `destroy` authenticates via OIDC, re-plans with `terraform plan -destroy -out=tfplan`, verifies the fingerprint matches the approved destroy plan, and executes `terraform apply -input=false -lock-timeout=5m tfplan` (applying a saved destroy plan needs no `-auto-approve`). This deletes only the resources tracked in `lab2.tfstate` (`rg-group2-lab2`, storage account, container) and never touches the shared foundation in `rg-terraform-state`.

### 4.5 Automation Flags Reference

| Setting / Flag | Why it is set |
|---|---|
| `TF_WORKING_DIR: labs/lab2` | Points all Terraform and TFLint steps to the Lab 2 folder |
| `TF_IN_AUTOMATION: "true"` | Tells Terraform it is running in CI (suppresses interactive next-step hints in logs) |
| `-input=false` | Fails fast instead of hanging if a required variable is missing |
| `-no-color` | Strips ANSI color codes so `plan.txt` renders cleanly in Markdown comments |
| `-lock-timeout=5m` | Waits up to 5 minutes for the state lock instead of failing at once |
| `apply tfplan` (saved plan) | Applies the checked apply or destroy plan without prompting — `-auto-approve` is no longer used anywhere |

---

## 5. Issues Encountered & Troubleshooting

The pipeline passed on the first run (PR run and the apply on `main`), so the pipeline itself produced no errors. A local run by a teammate failed for subscription/region reasons (see the `RequestDisallowedByAzure` row below). The only hiccup was git-related: the remote repository was empty, so a base `main` branch had to be created (README and `.gitignore` only) before a PR was possible. GitHub also showed a warning that some actions still run on Node.js 20; it is harmless. The table below lists likely errors if something is misconfigured and how to fix them:

| Symptom | Root cause | Fix |
|---|---|---|
| `AADSTS700213` / "No matching federated identity record" | Federated credential subject does not match | Entity must be *Environment* `azure`, org `FH-Technikum-CLCO`, repo `group2` |
| `403 AuthorizationPermissionMismatch` on init | Missing data-plane role | Assign *Storage Blob Data Contributor* to `id-group2-github` on `terraformcloudcomp` (or the RG) |
| `AuthorizationFailed` on plan/apply | Missing control-plane role | Assign *Contributor* on the subscription |
| `RequestDisallowedByPolicy` / `RequestDisallowedByAzure` (403) | Region not allowed by the subscription's policy | Keep `location` in the allowed list. **This happened to a teammate:** he ran `terraform apply` locally while `az` was logged into his *own* Azure for Students subscription, whose allowed regions differ (`austriaeast` was not allowed). Fix: `az account set --subscription <group2-subscription-id>`, or use a region allowed in his own subscription via `-var="location=..."` |
| `Resource not found` / storage name taken or invalid | Name constraints | Name is lowercase, ≤ 24 chars; random suffix handles uniqueness |
| `Error acquiring the state lock` | A run was cancelled mid-way | `terraform force-unlock <ID>` or break the blob lease |
| `Resource provider ... not registered` | Registration disabled by `resource_provider_registrations = "none"` | Register the provider once in the portal / `az provider register` |
| Lint fails on `fmt -check` | Unformatted file | Run `terraform fmt -recursive` |
| TFLint plugin download rate limit | Unauthenticated GitHub API | `GITHUB_TOKEN` is already passed to the step |

---

## 6. Manual Steps (Azure Portal & GitHub)

Verified and completed with the Azure CLI and GitHub CLI during Lab 2:
- Installed Azure CLI (`winget install --id Microsoft.AzureCLI -e`) and logged in with `az login --tenant technikum-wien.at`.
- Tenant ID looked up with `az account show`.
- Federated credentials on `id-group2-github` checked with `az identity federated-credential list` (entity Environment `azure`).
- Only *Contributor* (subscription) was assigned, so we added the missing role:
  ```powershell
  az role assignment create --assignee-object-id <principal-id> --assignee-principal-type ServicePrincipal --role "Storage Blob Data Contributor" --scope /subscriptions/<subscription-id>/resourceGroups/rg-terraform-state/providers/Microsoft.Storage/storageAccounts/terraformcloudcomp
  ```
- GitHub environment and variables were missing, so we created them with `gh`:
  ```powershell
  gh api -X PUT repos/FH-Technikum-CLCO/group2/environments/azure
  gh variable set AZURE_CLIENT_ID -R FH-Technikum-CLCO/group2 -b <client-id>
  gh variable set AZURE_SUBSCRIPTION_ID -R FH-Technikum-CLCO/group2 -b <subscription-id>
  gh variable set AZURE_TENANT_ID -R FH-Technikum-CLCO/group2 -b <tenant-id>
  ```

Overview of the setup (verify again if something fails):
1. **Federated credential** on `id-group2-github`: *GitHub Actions deploying Azure resources*, Organization `FH-Technikum-CLCO`, Repository `group2`, Entity **Environment**, Name `azure`.
2. **Role assignments** for `id-group2-github`: *Contributor* (subscription scope) and *Storage Blob Data Contributor* (on `terraformcloudcomp` or `rg-terraform-state`).
3. **GitHub environment `azure`** exists (Settings → Environments), without protection rules (PR plans use it too).
3a. **GitHub environment `azure-apply`** is configured with *Required reviewers* (`Manu-Zaser`) and deployment branches limited to `main`. It gates both `apply` and `destroy`.
4. **GitHub repository variables** (Settings → Secrets and variables → Actions → *Variables*): `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` (values are intentionally not committed to the docs).

Per change:
5. Push the branch and open a **Pull Request** into `main`.
6. Wait for **Lint** and **Plan**; **review the plan** in the PR comment (expect 4 resources to add: resource group, random string, storage account, container).
7. **Merge** the PR. The push to `main` triggers Lint → Plan → Approve apply (waits) → Apply.
7a. Open the run, read the Plan job summary, then *Review deployments* → `azure-apply` → *Approve and deploy*.
8. Check the Actions run and the Azure Portal.
9. Optional cleanup: Actions → *Lab 2 - Terraform* → *Run workflow* (on `main`) → type `destroy` → review the destroy plan summary → *Review deployments* → `azure-apply` → *Approve and deploy*.

---

## 7. Use of AI Tools

We combined a **chat assistant** (for understanding concepts: OIDC, remote state, which service to choose, and for reviewing error messages) with a **coding agent** inside the repository (inspecting the repo, writing the Terraform and workflow files, and drafting this documentation). The agent could not read the lecture PDFs, so the slide cross-check was done by us. It installed Terraform, TFLint and Azure CLI itself, ran the same lint checks locally before pushing, and used the `gh` and `az` CLIs to find and fix missing configuration (GitHub environment and variables, a missing Storage Blob Data Contributor role).

![AI Coding Agent Workflow](images/05-ai-workflow.png)

Tips for classmates:
1. Give the agent exact facts (names, IDs, regions, repo, policies) – it should not guess them.
2. Ask it to explain *why* for each choice and to log every step, so the documentation is a by-product.
3. Never trust unrun code: the pipeline lint/plan is the real test, and always read the plan before merging.





