# Remote state configuration (no secrets - access is granted via Azure RBAC).
resource_group_name  = "rg-terraform-state"
storage_account_name = "terraformcloudcomp"
container_name       = "tfstate"
key                  = "lab2.tfstate"
use_azuread_auth     = true
