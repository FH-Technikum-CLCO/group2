<#
.SYNOPSIS
    Assigns the four Lab 4 Built-in Azure Policies (Deny) to the target Azure subscription.

.DESCRIPTION
    Requires Owner or Resource Policy Contributor role on the target subscription.
    No subscription IDs or secrets are hardcoded; pass -SubscriptionId or use the active az CLI context.

.EXAMPLE
    .\assign-policies.ps1 -SubscriptionId "<group2-subscription-id>"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$SubscriptionId
)

$ErrorActionPreference = "Stop"

if ($SubscriptionId) {
    Write-Host "Setting active Azure subscription..."
    az account set --subscription $SubscriptionId
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$rgExists = az group exists --name "rg-group2-lab3"
if ($rgExists -ne "true") {
    Write-Warning "Resource group 'rg-group2-lab3' was not found in the active subscription. Pass -SubscriptionId for the Group 2 deployment subscription."
    exit 1
}

$policies = @(
    @{
        Name        = "lab4-deny-storage-public-access"
        DisplayName = "Lab 4: Disallow public access on Storage Accounts"
        Definition  = "4fa4b6c0-31ca-4c0d-b10d-24b96f62a751"
    },
    @{
        Name        = "lab4-deny-storage-http"
        DisplayName = "Lab 4: Require HTTPS secure transfer on Storage Accounts"
        Definition  = "404c3081-a854-4457-ae30-26a93ef643f9"
    },
    @{
        Name        = "lab4-deny-kv-non-rbac"
        DisplayName = "Lab 4: Require RBAC permission model on Key Vaults"
        Definition  = "12d4fa5e-1f9f-4c21-97a9-b99b3c6611b5"
    },
    @{
        Name        = "lab4-deny-acr-admin"
        DisplayName = "Lab 4: Disable local admin account on Container Registries"
        Definition  = "dc921057-6b28-4fbe-9b83-f7bec05db6c2"
    }
)

$paramsFile = [System.IO.Path]::GetTempFileName()
try {
    # Write JSON to a temp file so Windows PowerShell 5.1 does not strip inner double quotes when calling az.cmd
    [System.IO.File]::WriteAllText($paramsFile, '{"effect":{"value":"Deny"}}')

    foreach ($p in $policies) {
        Write-Host "Assigning policy: $($p.DisplayName) ..."
        az policy assignment create `
            --name $p.Name `
            --display-name $p.DisplayName `
            --policy $p.Definition `
            --params "@$paramsFile" | Out-Null
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
}
finally {
    if (Test-Path $paramsFile) { Remove-Item -Force $paramsFile }
}

Write-Host "Triggering on-demand Azure Policy compliance scan..."
az policy state trigger-scan --no-wait

Write-Host "`nActive policy assignments on subscription:"
az policy assignment list --query "[].{name:name, displayName:displayName, enforcementMode:enforcementMode}" -o table
