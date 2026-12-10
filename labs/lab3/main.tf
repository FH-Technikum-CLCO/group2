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

# Suffix for globally unique Azure names (Storage Account, Key Vault, Web App).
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
# Azure Key Vault + Session Signing Secret (used by Web App via Managed Identity)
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
# Azure App Service Plan + Linux Web App (FastAPI)
# ------------------------------------------------------------------------------
resource "azurerm_service_plan" "this" {
  name                = "asp-${var.project}-${var.environment}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  os_type             = "Linux"
  sku_name            = var.app_service_sku
  tags                = local.tags
}

resource "azurerm_linux_web_app" "this" {
  name                = "app-${var.project}-${var.environment}-${random_string.suffix.result}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  service_plan_id     = azurerm_service_plan.this.id
  https_only          = true

  identity {
    type = "SystemAssigned"
  }

  site_config {
    always_on           = var.app_service_sku != "F1"
    minimum_tls_version = "1.2"
    ftps_state          = "Disabled"
    app_command_line    = "python -m uvicorn main:app --host 0.0.0.0 --port 8000"

    application_stack {
      python_version = "3.12"
    }
  }

  app_settings = {
    SCM_DO_BUILD_DURING_DEPLOYMENT        = "true"
    WEBSITES_PORT                         = "8000"
    STORAGE_TABLE_ENDPOINT                = azurerm_storage_account.this.primary_table_endpoint
    TODOS_TABLE_NAME                      = azurerm_storage_table.todos.name
    USERS_TABLE_NAME                      = azurerm_storage_table.users.name
    KEY_VAULT_URL                         = azurerm_key_vault.this.vault_uri
    SESSION_SECRET_NAME                   = azurerm_key_vault_secret.session_secret.name
    APPLICATIONINSIGHTS_CONNECTION_STRING = azurerm_application_insights.this.connection_string
    OTEL_SERVICE_NAME                     = "group2-lab3-todo"
  }

  tags = local.tags
}

# ------------------------------------------------------------------------------
# Least-Privilege RBAC for the Web App's System-Assigned Managed Identity
# ------------------------------------------------------------------------------
resource "azurerm_role_assignment" "webapp_table_data" {
  scope                = azurerm_storage_account.this.id
  role_definition_name = "Storage Table Data Contributor"
  principal_id         = azurerm_linux_web_app.this.identity[0].principal_id
}

resource "azurerm_role_assignment" "webapp_kv_secrets" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_linux_web_app.this.identity[0].principal_id
}
