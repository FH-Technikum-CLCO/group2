output "resource_group_name" {
  description = "Name of the Lab 3 resource group."
  value       = azurerm_resource_group.this.name
}

output "web_app_name" {
  description = "Globally unique name of the Linux Web App."
  value       = azurerm_linux_web_app.this.name
}

output "web_app_url" {
  description = "HTTPS URL of the deployed ToDo web application."
  value       = "https://${azurerm_linux_web_app.this.default_hostname}"
}

output "storage_account_name" {
  description = "Globally unique name of the Lab 3 storage account."
  value       = azurerm_storage_account.this.name
}

output "storage_table_endpoint" {
  description = "Primary Azure Table Storage endpoint."
  value       = azurerm_storage_account.this.primary_table_endpoint
}

output "key_vault_name" {
  description = "Globally unique name of the Lab 3 Key Vault."
  value       = azurerm_key_vault.this.name
}

output "key_vault_uri" {
  description = "Vault URI of the Lab 3 Key Vault."
  value       = azurerm_key_vault.this.vault_uri
}

output "log_analytics_workspace_name" {
  description = "Name of the Lab 3 Log Analytics Workspace."
  value       = azurerm_log_analytics_workspace.this.name
}

output "application_insights_name" {
  description = "Name of the Lab 3 Application Insights instance."
  value       = azurerm_application_insights.this.name
}
