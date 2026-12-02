# Terraform and provider version constraints.
# The backend is configured partially here; the concrete values live in backend.hcl
# and are passed with `terraform init -backend-config=backend.hcl`.
terraform {
  required_version = ">= 1.9, < 2.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  backend "azurerm" {}
}

# Authentication comes from the environment:
#  - locally: `az login` (Azure CLI)
#  - GitHub Actions: ARM_CLIENT_ID / ARM_TENANT_ID / ARM_SUBSCRIPTION_ID / ARM_USE_OIDC
provider "azurerm" {
  features {}

  # Do not try to register every resource provider; the student subscription is restricted.
  resource_provider_registrations = "none"
}
