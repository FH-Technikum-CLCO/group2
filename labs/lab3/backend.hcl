# Remote state configuration for Lab 3 (separate state key from Lab 2).
# No secrets - access is granted via Azure RBAC.
resource_group_name  = "rg-terraform-state"
storage_account_name = "terraformcloudcomp"
container_name       = "tfstate"
key                  = "lab3.tfstate"
use_azuread_auth     = true
