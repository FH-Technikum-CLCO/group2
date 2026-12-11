# Terraform and provider version constraints for Lab 3.
# Backend values live in backend.hcl and are passed via
# `terraform init -backend-config=backend.hcl`.
terraform {
  required_version = ">= 1.9, < 2.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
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
  features {
    key_vault {
      purge_soft_delete_on_destroy    = false
      recover_soft_deleted_key_vaults = true
    }
  }

  # Do not try to register every resource provider; the student subscription is restricted.
  resource_provider_registrations = "none"
}
