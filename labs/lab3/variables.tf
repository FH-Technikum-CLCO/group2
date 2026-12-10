variable "location" {
  description = "Azure region. Standardized on germanywestcentral (allowed across all teammates' subscriptions)."
  type        = string
  default     = "germanywestcentral"

  validation {
    condition     = contains(["austriaeast", "germanywestcentral", "francecentral", "switzerlandnorth", "belgiumcentral"], var.location)
    error_message = "Location must be one of the regions allowed by subscription policy."
  }
}

variable "project" {
  description = "Short project name used in resource names."
  type        = string
  default     = "group2"
}

variable "environment" {
  description = "Environment name used in resource names and tags."
  type        = string
  default     = "lab3"
}

variable "tags" {
  description = "Additional tags merged into the default tags."
  type        = map(string)
  default     = {}
}
