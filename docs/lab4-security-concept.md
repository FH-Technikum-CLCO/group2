# Lab 4 – Security Concept for Lab 3 (Group 2)

Cloud Computing (CLCO), FH Technikum Wien. Repository: `FH-Technikum-CLCO/group2`.
This document captures our **Lab 4 Security Concept** applied to our deployed **Lab 3 Multi-User ToDo Application** (FastAPI on Azure Container Apps, Azure Container Registry, Azure Table Storage, Azure Key Vault, Log Analytics Workspace, and Application Insights in `germanywestcentral`). All sensitive Azure IDs, secrets, and connection strings remain outside this document.

---

## Scope & Target System

- **Application:** Multi-user ToDo web app (`labs/lab3/app/`, FastAPI + Python 3.12, containerized via `Dockerfile`).
- **Azure Resources (`rg-group2-lab3`, `germanywestcentral`):**
  - Azure Container Apps (`app-group2-lab3` on `cae-group2-lab3`, HTTPS-only ingress, `min_replicas = 0`)
  - Azure Container Registry (`acrgroup2lab3<suffix>`, `Basic`, `admin_enabled = false`)
  - Azure Storage Account (`stgroup2lab3<suffix>`, Table Storage `users` & `todos`, `allow_nested_items_to_be_public = false`)
  - Azure Key Vault (`kv-group2-lab3-<suffix>`, RBAC authorization, `session-secret`)
  - User-Assigned Managed Identity (`id-group2-lab3-app`) + least-privilege RBAC
  - Log Analytics Workspace (`log-group2-lab3`) + Application Insights (`appi-group2-lab3`)
- **CI/CD:** GitHub Actions (`.github/workflows/lab3-terraform.yml`) using OIDC federated credentials (`id-group2-github`), remote state (`lab3.tfstate`), and manual approval gate (`azure-apply`, no `-auto-approve`).

---

## 1. Regulations, Standards & Threats (Block 1)

### 1.1 Applicable Regulations & Standards

| Regulation / Standard | Applies to Lab 3? | Why it matters for our app | What we already cover | What would be needed for production |
|---|---|---|---|---|
| **GDPR (DSGVO)** | **Yes** | The app stores personal data: user accounts (`username` + password hash in `users`) and user-created ToDo items (`todos`). | Data minimisation (no email, phone, or real name collected), EU data residency (`germanywestcentral`), TLS 1.2+ in transit, Azure SSE at rest, users can delete individual ToDos. | Privacy policy & legal basis, self-service account deletion (*Right to erasure*, Art. 17), data retention/TTL policy, and documented 72-hour breach reporting process to the Austrian *Datenschutzbehörde*. |
| **US CLOUD Act** | **Yes (indirectly)** | Microsoft is a US-headquartered cloud provider; US authorities can legally compel access to data even when hosted in the EU (`germanywestcentral`). | Risk acknowledged and documented; minimal personal data stored. | Customer-Managed Keys (CMK) with strict key control, application-level encryption of sensitive payloads, or an EU sovereign cloud provider for regulated workloads. |
| **Cyber Resilience Act (CRA)** | **Partially (if released commercially)** | Applies to software products with digital elements placed on the EU market (reporting duties since 09/2026, full enforcement 12/2027). | Secure-by-default configuration (IaC, non-root container, HTTPS-only), automated vulnerability scanning & dependency updates (Block 3). | Formal vulnerability disclosure policy, SBOM generation per release, and mandatory ENISA/CSIRT incident reporting within 24 hours. |
| **NIS2 / NISG 2026** | **No (directly)** | Austrian cybersecurity law (in force since 10/2026) targeting essential/important entities (energy, health, finance, digital infrastructure, etc.) — a university demo app is out of scope. | We still adopt its core principles: risk-based controls, least-privilege IAM, and centralized logging/monitoring (Application Insights + Log Analytics). | Formal ISMS, supply-chain security audits, and statutory 24h/72h incident reporting if operated for an in-scope organization. |
| **Standards: ISO/IEC 27001, SOC 2, Cyber Trust Austria & MCSB** | **Benchmark / Reference** | Customers and auditors expect structured security controls, documentation, and evidence (e.g., Cyber Trust Austria for Austrian NISG 2026 supply chains). | Azure infrastructure itself is ISO 27001 / SOC 2 certified (Shared Responsibility Model); our IaC, PR reviews, and **Microsoft Cloud Security Benchmark (MCSB)** via Azure Policy / Defender for Cloud (Free Tier) establish verifiable technical evidence. | Formal policies, regular penetration tests, access reviews, and external certification audits. |

> **Shared Responsibility Note:** Microsoft secures the physical data centres, hypervisor, and managed Azure platform services. **We** remain responsible for our FastAPI code, authentication & authorization logic, container image dependencies, Terraform configuration, RBAC assignments, and user data.

---

### 1.2 Three Most Relevant OWASP Top 10:2025 Risks & Mitigations

Based on **OWASP Top 10:2025 for Web Applications**, these are the three highest-impact risks for our Lab 3 ToDo application and cloud architecture:

#### 1. `A01:2025` – Broken Access Control
- **Threat in Lab 3:**
  - *Application layer (IDOR / unauthorized API access):* A logged-in user (User B) tries to read, toggle, or delete User A's ToDos by guessing/reusing a `todo_id`, or an unauthenticated attacker calls `/api/todos` directly.
  - *Cloud/IAM layer (overprivileged workload identity):* If the Container App or CI/CD identity holds broader Azure permissions than necessary, a compromise of the container or pipeline turns into full subscription compromise.
- **Mitigations (implemented):**
  - Every `/api/todos*` and `/api/auth/me` route enforces server-side authentication via `CurrentUserDep` (`labs/lab3/app/auth.py`), returning `401 Unauthorized` without a valid signed session cookie.
  - Every storage read/write/delete is scoped to `PartitionKey = current_user` (`labs/lab3/app/storage.py`); cross-user `PATCH`/`DELETE` attempts return `404 Not Found` (verified by automated isolation tests in `tests/test_app.py`).
  - Runtime identity `id-group2-lab3-app` uses strict resource-level least-privilege RBAC (`AcrPull` on ACR, `Storage Table Data Contributor` on Storage Account, `Key Vault Secrets User` on Key Vault).
- **Planned / Production Hardening:**
  - Narrow CI/CD identity `id-group2-github` permissions from subscription scope down to resource-group scope where feasible (see Block 4).

#### 2. `A02:2025` – Security Misconfiguration
- **Threat in Lab 3:**
  - Accidentally leaving storage containers publicly readable, allowing plain HTTP traffic, enabling static ACR admin credentials, running the Docker container as `root`, or introducing manual portal drift that bypasses security defaults.
- **Mitigations (implemented):**
  - 100% Infrastructure as Code in `labs/lab3/main.tf` with secure defaults:
    - Storage Account: `https_traffic_only_enabled = true`, `min_tls_version = "TLS1_2"`, `allow_nested_items_to_be_public = false`.
    - Container Registry: `admin_enabled = false` (passwordless `AcrPull` only).
    - Key Vault: `rbac_authorization_enabled = true`, `soft_delete_retention_days = 7`.
    - Container App: `allow_insecure_connections = false` (HTTPS-only ingress).
  - Container hardening in `labs/lab3/app/Dockerfile`: minimal `python:3.12-slim` image, non-root user `appuser` (UID `10001`), `.dockerignore` excludes tests and dev dependencies.
  - Cookie hardening in `labs/lab3/app/auth.py`: `HttpOnly`, `SameSite=Lax`, and `Secure` enabled automatically behind HTTPS proxy (`X-Forwarded-Proto`).
- **Planned / Lab 4 Hardening:**
  - Enforce guardrails at the Azure control plane with **Azure Policy** (Block 2) and catch IaC/container misconfigurations automatically on every PR with **Trivy** (Block 3).

#### 3. `A03:2025` – Software Supply Chain Failures *(New in OWASP Top 10:2025)*
- **Threat in Lab 3:**
  - Known CVEs in Python packages (`requirements.txt`, transitive dependencies) or OS packages inside `python:3.12-slim`.
  - Compromised third-party GitHub Actions referenced by mutable version tags (e.g., the March 2026 `trivy-action` tag-hijacking incident where attackers stole CI credentials).
  - Unverified Terraform provider binaries.
- **Mitigations (implemented):**
  - Terraform provider cryptographic hashes are pinned in `labs/lab3/.terraform.lock.hcl`.
  - Production deployments require PR review (`main` branch protection) plus manual `azure-apply` approval (no `-auto-approve`).
- **Planned / Lab 4 Hardening (implemented in Block 3):**
  - Enable **Dependabot** (`.github/dependabot.yml`) for Python (`pip`), Docker, Terraform, and GitHub Actions (configured with per-ecosystem `groups:` to avoid PR floods and explicit `ignore:` rules for breaking major bumps).
  - Add automated **Trivy** security scanning workflow (`.github/workflows/lab4-security-scan.yml`) on every PR and push.
  - **Pin third-party GitHub Actions to full commit SHAs** rather than mutable version tags to prevent supply-chain tag hijacking (implemented in `lab4-security-scan.yml`, updated to `v7.0.1` via PR #22; Lab 2/Lab 3 pipelines were also upgraded to Node.js 24-compatible major action versions such as `actions/checkout@v7` and `azure/login@v3` in PR #22).

> **Additional Controls Already Covered (Honorable Mentions):**
> - **`A04` Cryptographic Failures & `A07` Authentication Failures:** Passwords are hashed with stdlib `hashlib.scrypt` (`N=16384, r=8, p=1`) + 16-byte random per-user salt and verified in constant time (`hmac.compare_digest`); session cookies are signed with a 48-character Terraform-generated secret stored in Azure Key Vault. *Known production improvement:* add login rate-limiting / brute-force protection.
> - **`A09` Security Logging & Alerting Failures:** Azure Monitor OpenTelemetry streams live HTTP requests, errors, and dependency traces to Application Insights (`appi-group2-lab3`) + Log Analytics (`log-group2-lab3`).

---

## 2. Azure Policy (Block 2)

### 2.1 Existing Subscription Baseline & RBAC Observation
Read-only inspection (`az policy assignment list`) of our Lab 3 deployment subscription showed:
- **Existing assignment:** `sys.regionrestriction` (*Allowed resource deployment regions*, `Default`) — pre-assigned by Azure for Students (this is why Lab 3 is standardized on `germanywestcentral`).
- **RBAC governance note (Lecture 4, Slide 20):** The `Contributor` role explicitly excludes `Microsoft.Authorization/*/Write` and `Microsoft.Authorization/*/Delete`. Assigning Azure Policies therefore requires **`Owner`** or **`Resource Policy Contributor`** on the deployment subscription (executed by the subscription owner or after granting `Resource Policy Contributor`).

### 2.2 Selected Built-in Policies for the Deployment Subscription

> **Status:** **Assigned & active** on the Group 2 deployment subscription via `labs/lab4/assign-policies.ps1` (all 4 `Deny` assignments verified via `az policy assignment list` and on-demand compliance scan triggered). All existing Lab 2, Lab 3, and remote-state resources were pre-checked as compliant before assignment so nothing is disrupted.

We selected **four free Built-in Azure Policies** directly aligned with our Lab 3 resources (`stgroup2lab3*`, `kv-group2-lab3-*`, `acrgroup2lab3*`) and our top OWASP 2025 risks (`A01`, `A02`):

| Policy Display Name | Built-in Definition ID | Effect | OWASP / Reg. Link | Why we chose it & how it helps | Lab 3 Compliance |
|---|---|---|---|---|---|
| **Storage account public access should be disallowed** | `4fa4b6c0-31ca-4c0d-b10d-24b96f62a751` | `Deny` | `A02`, GDPR | Blocks creating or modifying any storage account that allows anonymous public blob/container access—preventing accidental data leaks at the Azure control plane even if someone misconfigures Terraform or clicks in the Portal. | Compliant — all 3 storage accounts (Lab 2, Lab 3, remote state) report `allowBlobPublicAccess = false` |
| **Secure transfer to storage accounts should be enabled** | `404c3081-a854-4457-ae30-26a93ef643f9` | `Deny` | `A02`, `A04`, GDPR | Rejects storage accounts that allow unencrypted HTTP traffic, guaranteeing HTTPS/TLS in transit for all Table/Blob requests. | Compliant — all 3 storage accounts report `enableHttpsTrafficOnly = true` |
| **Azure Key Vault should use RBAC permission model** | `12d4fa5e-1f9f-4c21-97a9-b99b3c6611b5` | `Deny` | `A01`, `A02` | Blocks legacy Vault Access Policies and enforces modern Entra ID RBAC on all Key Vaults, ensuring least-privilege, auditable secret access (`Key Vault Secrets User`). | Compliant (`rbac_authorization_enabled = true`) |
| **Container registries should have local admin account disabled.** | `dc921057-6b28-4fbe-9b83-f7bec05db6c2` | `Deny` | `A01`, `A02` | Prevents enabling static ACR admin username/password credentials, enforcing passwordless Managed Identity pulls (`AcrPull`) for Container Apps. | Compliant — Lab 3 ACR reports `adminUserEnabled = false` |

> **Why `Deny` instead of `Audit`?**
> - `Audit` only flags non-compliant resources *after* deployment (reactive).
> - `Deny` acts as a **preventive guardrail** at the Azure Resource Manager control plane: any non-compliant Terraform apply or manual Portal change is blocked immediately before the misconfiguration reaches production.
> - Existing resources already in the subscription are **not** disrupted by `Deny`; they are evaluated and shown as *Compliant* or *Non-compliant* in **Azure Portal → Policy → Compliance** (and **Microsoft Defender for Cloud** Free Tier).

### 2.3 Reproducible Assignment Commands (Subscription Scope)

Executed by the subscription `Owner` (or a teammate granted `Resource Policy Contributor`) on the Group 2 deployment subscription:

```powershell
# Select the Group 2 deployment subscription (contains rg-group2-lab3)
az account set --subscription "<group2-subscription-id>"

# 1. Disallow public access on Storage Accounts (Deny)
az policy assignment create `
  --name "lab4-deny-storage-public-access" `
  --display-name "Lab 4: Disallow public access on Storage Accounts" `
  --policy "4fa4b6c0-31ca-4c0d-b10d-24b96f62a751" `
  --params '{"effect": {"value": "Deny"}}'

# 2. Require HTTPS secure transfer on Storage Accounts (Deny)
az policy assignment create `
  --name "lab4-deny-storage-http" `
  --display-name "Lab 4: Require HTTPS secure transfer on Storage Accounts" `
  --policy "404c3081-a854-4457-ae30-26a93ef643f9" `
  --params '{"effect": {"value": "Deny"}}'

# 3. Require RBAC permission model on Key Vaults (Deny)
az policy assignment create `
  --name "lab4-deny-kv-non-rbac" `
  --display-name "Lab 4: Require RBAC permission model on Key Vaults" `
  --policy "12d4fa5e-1f9f-4c21-97a9-b99b3c6611b5" `
  --params '{"effect": {"value": "Deny"}}'

# 4. Require local admin account disabled on Container Registries (Deny)
az policy assignment create `
  --name "lab4-deny-acr-admin" `
  --display-name "Lab 4: Disable local admin account on Container Registries" `
  --policy "dc921057-6b28-4fbe-9b83-f7bec05db6c2" `
  --params '{"effect": {"value": "Deny"}}'

# Trigger on-demand compliance evaluation & verify assignments
az policy state trigger-scan --no-wait
az policy assignment list --query "[].{name:name, displayName:displayName, enforcementMode:enforcementMode}" -o table
```

*(For the 17.12 live presentation: open **Azure Portal → Policy → Compliance** on the deployment subscription to show all 4 policies live and demonstrate that `rg-group2-lab3` resources are evaluated as **Compliant**.)*

---

## 3. Repository Scanning & Findings (Block 3)

### 3.1 Scanners Configured in the Repository

We added two free, open-source/built-in scanners covering Terraform IaC, Dockerfile, Python/OS dependencies, and leaked secrets:

| Tool | Scope | Configuration | Supply-Chain Hardening (OWASP `A03:2025`) |
|---|---|---|---|
| **Trivy (`v0.77.0`)** | Terraform IaC (`labs/lab3/main.tf`), `Dockerfile`, repository secrets (blocking `--exit-code 1`), and built Docker container image (OS + resolved Python `site-packages` CVEs) | `labs/lab4/trivy.yaml` + `.github/workflows/lab4-security-scan.yml` | `actions/checkout` is **pinned to a full commit SHA**. Trivy itself is installed directly from the official GitHub release and **verified via SHA-256 checksum** instead of using a mutable third-party `trivy-action` version tag (mitigating supply-chain attacks like the March 2026 `trivy-action` tag-hijacking incident). |
| **Dependabot** | Automated vulnerability & version update PRs for `pip` (`/labs/lab3/app`), `docker` (`/labs/lab3/app`), `terraform` (`/labs/lab3`), and `github-actions` (`/`) | `.github/dependabot.yml` | Free, built directly into GitHub (no external action or org license required, unlike `gitleaks-action` on organization repositories). |

### 3.2 Real Scan Results on `labs/lab3` (Trivy `v0.77.0`)

Running `trivy config --config labs/lab4/trivy.yaml labs/lab3` and `trivy fs --config labs/lab4/trivy.yaml --scanners secret --exit-code 1 .` produced the following results:

- **Repository-wide Secret Scan:** **0 findings** — confirms no Azure keys, tokens, or connection strings are stored in the repository.
- **`labs/lab3/app/Dockerfile`:** **0 misconfigurations** — already uses minimal `python:3.12-slim` and runs as non-root `appuser` (UID `10001`).
- **Python `requirements.txt` scan observation:** `trivy fs` skips `requirements.txt` when packages use open version ranges (`>=...`) instead of exact `==` pins. To ensure resolved Python dependencies and OS libraries are still scanned for CVEs, `.github/workflows/lab4-security-scan.yml` builds the Docker image and runs `trivy image` against the installed environment (complemented by Dependabot).
- **`labs/lab3/main.tf` (Terraform IaC):** **5 real misconfiguration findings** (`2 CRITICAL`, `3 MEDIUM`):

| Check ID | Severity | Resource (`labs/lab3/main.tf`) | What Trivy Found | Evaluation & Decision (Student Lab vs. Production) |
|---|---|---|---|---|
| **`AZU-0012`** | `CRITICAL` | `azurerm_storage_account.this` | No `network_rules` block defined; default action allows access from all networks. | **Consciously accepted in Student Lab (mitigated by Entra ID RBAC + TLS 1.2 + `allow_nested_items_to_be_public = false`).** Locking Storage behind Private Endpoints + VNet requires Container Apps VNet integration + Private Endpoints (~€7/month each) and blocks GitHub-hosted runners from running Terraform `azurerm_storage_table` operations without self-hosted runners. **Production fix:** VNet + Private Endpoint (`public_network_access_enabled = false`). |
| **`AZU-0013`** | `CRITICAL` | `azurerm_key_vault.this` | Key Vault `network_acls` default action does not block access by default. | **Consciously accepted in Student Lab (mitigated by `rbac_authorization_enabled = true` and `Key Vault Secrets User` RBAC).** Same reason as `AZU-0012`: GitHub-hosted runners need control/data-plane access during `terraform plan`/`apply` to manage `session-secret`. **Production fix:** `network_acls { default_action = "Deny", bypass = "AzureServices" }` + Private Endpoint + private runner. |
| **`AZU-0016`** | `MEDIUM` | `azurerm_key_vault.this` | `purge_protection_enabled = false` (line 67). | **Intentional in Student Lab.** Enabling purge protection makes deleted Key Vaults un-purgeable for 7–90 days, blocking clean `terraform destroy` and name reuse during coursework. **Production fix:** Set `purge_protection_enabled = true` to prevent malicious/accidental permanent secret deletion. |
| **`AZU-0057`** | `MEDIUM` | `azurerm_storage_account.this` | Storage Analytics logging is not enabled on the storage account. | **Accepted in Student Lab (partially mitigated by Application Insights dependency telemetry).** Application Insights already traces outbound Table Storage calls from FastAPI. **Production fix:** Add `azurerm_monitor_diagnostic_setting` forwarding Storage `StorageRead`/`StorageWrite`/`StorageDelete` logs to `log-group2-lab3`. |
| **`AZU-0061`** | `MEDIUM` | `azurerm_storage_account.this` | `infrastructure_encryption_enabled` (double encryption) is not enabled. | **Accepted in Student Lab.** Azure Storage already encrypts all data at rest with AES-256 (SSE); infrastructure encryption adds a second hardware-level encryption layer that requires recreating the storage account (`ForceNew`). **Production fix:** Enable `infrastructure_encryption_enabled = true` at initial creation for regulated workloads. |

> **Key DevSecOps Takeaway:** Running real scanners and automated dependency bots shows that *blind auto-merging* and *zero warnings* are rarely the goal—the real value is **triage & CI gates**:
> - **Trivy:** Blocks hard failures automatically (leaked secrets = `--exit-code 1`), verifies strong defaults (`Dockerfile` = 0 findings), and documents explicit cost/usability trade-offs (`AZU-0012`, `AZU-0013`, `AZU-0016`).
> - **Dependabot in practice (PRs #10–#22):** Immediately after enabling Dependabot, 12 update PRs opened. CI (`terraform validate`) automatically caught a breaking schema change in PR #16 (`hashicorp/azurerm` `4.81.0` → `5.16.0`, where `azurerm_storage_table` removed `storage_account_name` in favor of `storage_account_id`), so we closed PR #16 (`@dependabot ignore this major version`). We also closed PR #14 (`python:3.13-slim`) to keep Docker aligned with CI Python `3.12`, bundled all 10 verified green updates into PR #22, and added `groups:` + `ignore:` in `.github/dependabot.yml` to prevent future PR floods.

---

## 4. Identity & Network Security (Block 4)

### 4.1 Identity & Access – Who and What Has Access to What?

Following Lecture 4 (*"Identity is the new perimeter"*, Slides 20–23), we separate **human identities**, **workload identities**, and **application end users**, and authenticate all service-to-service and CI/CD access passwordlessly via **Entra ID Managed Identities + Azure RBAC**:

| Identity / Actor | Type | Authentication Method | Scope & Permissions (Least Privilege) | Guardrails |
|---|---|---|---|---|
| **Subscription Owner (account holder of the Azure for Students subscription)** | Human | Entra ID + MFA | `Owner` on deployment subscription | PR review required on `main` (`enforce_admins: true`); manual `azure-apply` gate |
| **Teammates (incl. `Manu-Zaser`, `biancagerstenbauer`)** | Human | Entra ID + MFA | `Contributor` on deployment subscription (verified via `az role assignment list`) + `Storage Blob Data Contributor` on `terraformcloudcomp`; GitHub collaborators and `azure-apply` Required Reviewers | Cannot assign roles or Azure Policies without `Owner` / `Resource Policy Contributor` |
| **Lecturer** | Human | GitHub account | Repository collaborator (review & assessment) | Read/review access to code, workflows, and scan results |
| **`id-group2-github`** (CI/CD Pipeline) | Workload (User-Assigned Managed Identity) | **OIDC Federated Credential** (GitHub environment `azure`, zero stored secrets) | Subscription: `Contributor`, `Role Based Access Control Administrator`, `Key Vault Secrets Officer`; State storage: `Storage Blob Data Contributor` | Restricted to repo `FH-Technikum-CLCO/group2` environment `azure`; no `-auto-approve`; plan SHA-256 fingerprint verified before apply |
| **`id-group2-lab3-app`** (Container App Runtime) | Workload (User-Assigned Managed Identity) | Azure IMDS token (`DefaultAzureCredential` + `AZURE_CLIENT_ID`, zero passwords) | **Resource-scoped only:** `AcrPull` (ACR), `Storage Table Data Contributor` (Lab 3 Storage Account), `Key Vault Secrets User` (Lab 3 Key Vault) | Cannot modify infrastructure, cannot read other subscriptions/RGs, cannot write Key Vault secrets |
| **Unauthenticated Visitor** | Application User | None | `GET /`, `GET /health`, `POST /api/auth/register`, `POST /api/auth/login` only | All `/api/todos*` and `/api/auth/me` return `401 Unauthorized` |
| **Authenticated User** | Application User | Signed `HttpOnly` / `Secure` / `SameSite=Lax` cookie (`todo_session`, 24h TTL) | CRUD on own ToDos only (`PartitionKey = username`) | Passwords hashed with salted `scrypt`; cross-user IDs return `404` |

> **Honest Governance Review (Lecture 4, Slides 22–23):**
> - Our runtime identity (`id-group2-lab3-app`) strictly follows **least privilege at resource scope**.
> - Our CI/CD identity (`id-group2-github`) currently holds `Contributor` and `Role Based Access Control Administrator` at **subscription scope** so Terraform can create resource groups and role assignments. Because Lecture 4 highlights *Overprivileged Workload Identity* as a key attack path, in a production environment we would pre-provision the resource group and narrow `id-group2-github` strictly to `rg-group2-lab3` (smallest scope), and enforce **Entra ID PIM** (just-in-time admin activation) and **Conditional Access** for human admins *(requires Entra ID P1/P2; not included in the Azure Free Tier)*.

---

### 4.2 Network Security – Which Parts Are Public and Which Are Private?

```mermaid
flowchart LR
  subgraph Internet["Public Internet (Untrusted)"]
    Browser["User Browser"]
    GH["GitHub Actions Runner<br/>(OIDC)"]
  end

  subgraph PublicEdge["Public HTTPS Entry (TLS 1.2+ Only)"]
    Ingress["Container App Ingress<br/>app-group2-lab3<br/>Port 443 to 8000<br/>allow_insecure_connections = false"]
  end

  subgraph PrivateApp["Private Runtime & Data Plane (rg-group2-lab3, germanywestcentral)"]
    Container["FastAPI Container<br/>Non-root appuser (UID 10001)<br/>Managed Identity: id-group2-lab3-app"]
    ACR["Azure Container Registry<br/>admin_enabled = false<br/>AcrPull RBAC only"]
    Storage["Azure Table Storage<br/>users and todos<br/>No public blob access, TLS 1.2+"]
    KV["Azure Key Vault<br/>RBAC-only, session-secret"]
    Mon["Application Insights +<br/>Log Analytics Workspace"]
  end

  Browser -->|HTTPS 443 + HttpOnly Cookie| Ingress
  Ingress -->|Internal HTTP :8000| Container
  Container -->|Managed Identity: AcrPull| ACR
  Container -->|Managed Identity: Table Data Contributor| Storage
  Container -->|Managed Identity: KV Secrets User| KV
  Container -->|OpenTelemetry via Secret Conn. String| Mon
  GH -->|OIDC + TLS 1.2+| PrivateApp
```

| Component | Exposure | Reason & Protection Mechanism |
|---|---|---|
| **Container App Ingress (`app-group2-lab3`)** | **Public (HTTPS 443 only)** | Required so users can access the ToDo web UI and REST API over the public internet (`allow_insecure_connections = false`). |
| **Container Process (`todo-app`, Port 8000)** | **Private** | Not directly reachable from the internet; only behind the managed Container Apps Envoy ingress; runs as non-root `appuser` (UID `10001`). |
| **Azure Container Registry (`acrgroup2lab3*`)** | **Public endpoint, private access (RBAC-only)** | `admin_enabled = false`; anonymous pull disabled; only `id-group2-lab3-app` (`AcrPull`) and `id-group2-github` (push during CI) can access images. |
| **Azure Storage Account (`stgroup2lab3*` – `users` & `todos`)** | **Public endpoint, private data (RBAC-only)** | `allow_nested_items_to_be_public = false`, `https_traffic_only_enabled = true`, `min_tls_version = "TLS1_2"`; accessed passwordlessly via Managed Identity (`Storage Table Data Contributor`). |
| **Azure Key Vault (`kv-group2-lab3-*`)** | **Public endpoint, private secrets (RBAC-only)** | `rbac_authorization_enabled = true`; secret value read only at startup by `id-group2-lab3-app` (`Key Vault Secrets User`), never exposed in code or `/health`. |
| **Terraform Remote State (`terraformcloudcomp/tfstate`)** | **Private container (RBAC-only)** | Authenticated via Entra ID (`ARM_USE_AZUREAD = true`), no storage keys; state files never committed to Git. |
| **Log Analytics (`log-group2-lab3`) & Application Insights (`appi-group2-lab3`)** | **Private (Portal/RBAC)** | Queryable only by authorized Entra ID users; telemetry connection string stored as a Container App secret (not plain env var or output). |

### 4.3 Network Trade-off: Public Endpoints + RBAC vs. VNet & Private Endpoints

As covered in Lecture 4 (Slides 25–27) and flagged by Trivy (`AZU-0012`, `AZU-0013`), our data services currently use **public endpoints protected by Entra ID RBAC and TLS 1.2+** rather than **Private Endpoints** inside a VNet.
- **Why in our Student Lab:** Deploying Private Endpoints for Storage, Key Vault, and ACR (~€7/month each + Private DNS Zones + VNet-integrated Container Apps Environment + self-hosted GitHub runner inside the VNet for Terraform) would add unnecessary monthly cost and complexity for a university lab budget.
- **Production Target Architecture:** Place the Container Apps Environment in a dedicated **VNet (`10.0.0.0/16`)** with an **App Subnet (`10.0.1.0/24`)** and **Data Subnet (`10.0.2.0/24`)**, attach an **NSG** (*allow 443 Internet → App, allow App → Data, deny all else*), deploy **Private Endpoints** with `public_network_access_enabled = false` on Storage, Key Vault, and ACR, and execute CI/CD from a VNet-integrated runner.
