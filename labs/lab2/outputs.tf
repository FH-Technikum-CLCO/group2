output "resource_group_name" {
  description = "Name of the lab resource group."
  value       = azurerm_resource_group.this.name
}

output "storage_account_name" {
  description = "Globally unique name of the storage account."
  value       = azurerm_storage_account.this.name
}

output "storage_container_name" {
  description = "Name of the private demo blob container."
  value       = azurerm_storage_container.demo.name
}

output "primary_blob_endpoint" {
  description = "Primary blob endpoint of the storage account."
  value       = azurerm_storage_account.this.primary_blob_endpoint
}
