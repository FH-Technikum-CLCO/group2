data "azurerm_client_config" "current" {}

locals {
  default_tags = {
    project     = var.project
    environment = var.environment
    course      = "CLCO"
    managed_by  = "terraform"
  }
  tags = merge(local.default_tags, var.tags)
}

# Suffix for globally unique Azure names (Storage Account, Key Vault, Container Registry).
resource "random_string" "suffix" {
  length  = 6
  upper   = false
  special = false
}

resource "azurerm_resource_group" "this" {
  name     = "rg-${var.project}-${var.environment}"
  location = var.location
  tags     = local.tags
}

# ------------------------------------------------------------------------------
# Azure Storage Account + Table Storage (todos & users)
# ------------------------------------------------------------------------------
resource "azurerm_storage_account" "this" {
  name                = "st${var.project}${var.environment}${random_string.suffix.result}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location

  account_tier             = "Standard"
  account_replication_type = "LRS"
  account_kind             = "StorageV2"

  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false

  tags = local.tags
}

resource "azurerm_storage_table" "todos" {
  name                 = "todos"
  storage_account_name = azurerm_storage_account.this.name
}

resource "azurerm_storage_table" "users" {
  name                 = "users"
  storage_account_name = azurerm_storage_account.this.name
}

# ------------------------------------------------------------------------------
# Azure Key Vault + Session Signing Secret (used by Container App via Managed Identity)
# ------------------------------------------------------------------------------
resource "azurerm_key_vault" "this" {
  name                = "kv-${var.project}-${var.environment}-${random_string.suffix.result}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tenant_id           = data.azurerm_client_config.current.tenant_id
  sku_name            = "standard"

  rbac_authorization_enabled = true
  soft_delete_retention_days = 7
  purge_protection_enabled   = false

  tags = local.tags
}

resource "random_password" "session_secret" {
  length  = 48
  special = false
}

resource "azurerm_key_vault_secret" "session_secret" {
  name         = "session-secret"
  value        = random_password.session_secret.result
  key_vault_id = azurerm_key_vault.this.id
}

# ------------------------------------------------------------------------------
# Monitoring & Observability (Log Analytics Workspace + Application Insights)
# ------------------------------------------------------------------------------
resource "azurerm_log_analytics_workspace" "this" {
  name                = "log-${var.project}-${var.environment}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = local.tags
}

resource "azurerm_application_insights" "this" {
  name                = "appi-${var.project}-${var.environment}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  workspace_id        = azurerm_log_analytics_workspace.this.id
  application_type    = "web"
  tags                = local.tags
}

# ------------------------------------------------------------------------------
# Azure Container Registry (private, passwordless via RBAC - admin disabled)
# ------------------------------------------------------------------------------
resource "azurerm_container_registry" "this" {
  name                = "acr${var.project}${var.environment}${random_string.suffix.result}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  sku                 = "Basic"
  admin_enabled       = false
  tags                = local.tags
}

# ------------------------------------------------------------------------------
# User-Assigned Managed Identity + Least-Privilege RBAC for the Container App
# Created BEFORE the Container App so AcrPull, Table Storage, and Key Vault
# permissions are already in place when the app starts (no circular dependency).
# ------------------------------------------------------------------------------
resource "azurerm_user_assigned_identity" "app" {
  name                = "id-${var.project}-${var.environment}-app"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  tags                = local.tags
}

resource "azurerm_role_assignment" "app_table_data" {
  scope                = azurerm_storage_account.this.id
  role_definition_name = "Storage Table Data Contributor"
  principal_id         = azurerm_user_assigned_identity.app.principal_id
}

resource "azurerm_role_assignment" "app_kv_secrets" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.app.principal_id
}

resource "azurerm_role_assignment" "app_acr_pull" {
  scope                = azurerm_container_registry.this.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.app.principal_id
}

# ------------------------------------------------------------------------------
# Azure Container Apps Environment + FastAPI ToDo Container App
# Replaced App Service because Azure for Students has quota = 0 for all App
# Service SKUs (F1/B1/S1/...) across all allowed regions and blocks quota requests.
# ------------------------------------------------------------------------------
resource "azurerm_container_app_environment" "this" {
  name                       = "cae-${var.project}-${var.environment}"
  location                   = azurerm_resource_group.this.location
  resource_group_name        = azurerm_resource_group.this.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.this.id
  tags                       = local.tags

  # Azure automatically attaches a default Consumption workload profile on Consumption environments.
  lifecycle {
    ignore_changes = [workload_profile]
  }
}

resource "azurerm_container_app" "this" {
  name                         = "app-${var.project}-${var.environment}"
  container_app_environment_id = azurerm_container_app_environment.this.id
  resource_group_name          = azurerm_resource_group.this.name
  revision_mode                = "Single"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.app.id]
  }

  registry {
    server   = azurerm_container_registry.this.login_server
    identity = azurerm_user_assigned_identity.app.id
  }

  secret {
    name  = "appinsights-connection-string"
    value = azurerm_application_insights.this.connection_string
  }

  ingress {
    external_enabled           = true
    target_port                = 8000
    allow_insecure_connections = false

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 0
    max_replicas = 2

    container {
      name   = "todo-app"
      image  = "mcr.microsoft.com/k8se/quickstart:latest"
      cpu    = 0.25
      memory = "0.5Gi"

      env {
        name  = "AZURE_CLIENT_ID"
        value = azurerm_user_assigned_identity.app.client_id
      }
      env {
        name  = "STORAGE_TABLE_ENDPOINT"
        value = azurerm_storage_account.this.primary_table_endpoint
      }
      env {
        name  = "TODOS_TABLE_NAME"
        value = azurerm_storage_table.todos.name
      }
      env {
        name  = "USERS_TABLE_NAME"
        value = azurerm_storage_table.users.name
      }
      env {
        name  = "KEY_VAULT_URL"
        value = azurerm_key_vault.this.vault_uri
      }
      env {
        name  = "SESSION_SECRET_NAME"
        value = azurerm_key_vault_secret.session_secret.name
      }
      env {
        name        = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        secret_name = "appinsights-connection-string"
      }
      env {
        name  = "OTEL_SERVICE_NAME"
        value = "group2-lab3-todo"
      }
    }
  }

  depends_on = [
    azurerm_role_assignment.app_table_data,
    azurerm_role_assignment.app_kv_secrets,
    azurerm_role_assignment.app_acr_pull,
  ]

  # Image tag, revision suffix, and Azure-managed runtime/scaling defaults are updated by
  # Azure Container Apps and the CI/CD deploy-app job (`az containerapp update`).
  lifecycle {
    ignore_changes = [
      workload_profile_name,
      registry,
      ingress[0].transport,
      ingress[0].traffic_weight,
      template[0].revision_suffix,
      template[0].cooldown_period_in_seconds,
      template[0].polling_interval_in_seconds,
      template[0].http_scale_rule,
      template[0].container[0].image,
    ]
  }
}
