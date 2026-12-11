# Lab 4 – Security Concept & Controls (Group 2)

This folder holds the operational security scripts and scanner configurations for **Lab 4** applied to our **Lab 3** multi-user ToDo application.

## Files

| File | Purpose |
|---|---|
| `assign-policies.ps1` | Reproducible Azure CLI script to assign the 4 Built-in Azure Policies (`Deny`) on the Group 2 deployment subscription (requires `Owner` or `Resource Policy Contributor`). |
| `trivy.yaml` | Shared Trivy scanner configuration used by `.github/workflows/lab4-security-scan.yml` and local scans. |

Related repository files:
- [docs/lab4-security-concept.md](../../docs/lab4-security-concept.md) — Full Lab 4 Security Concept covering all 4 blocks (Regulations & OWASP, Azure Policy, Scanning Findings, Identity & Network).
- [.github/workflows/lab4-security-scan.yml](../../.github/workflows/lab4-security-scan.yml) — Automated Trivy IaC, Secret, and Container Image scanning pipeline (SHA-pinned actions + SHA-256 verified Trivy binary).
- [.github/dependabot.yml](../../.github/dependabot.yml) — Automated dependency update PRs for `pip`, `docker`, `terraform`, and `github-actions`.

## Local Scan Commands

```powershell
# Secret scan across repository (fails if any secret is found)
trivy fs --config labs/lab4/trivy.yaml --scanners secret --exit-code 1 .

# Terraform IaC & Dockerfile misconfiguration scan on Lab 3
trivy config --config labs/lab4/trivy.yaml labs/lab3
```
