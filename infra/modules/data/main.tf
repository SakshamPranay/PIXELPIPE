variable "name" { type = string }
variable "kms_key_arn" { type = string }

variable "deletion_protection" {
  type    = bool
  default = false
}

resource "aws_dynamodb_table" "images" {
  name                        = "${var.name}-images"
  billing_mode                = "PAY_PER_REQUEST"
  hash_key                    = "image_id"
  deletion_protection_enabled = var.deletion_protection

  attribute {
    name = "image_id"
    type = "S"
  }

  point_in_time_recovery { enabled = true }

  server_side_encryption {
    enabled     = true
    kms_key_arn = var.kms_key_arn
  }
}

output "table_name" { value = aws_dynamodb_table.images.name }
output "table_arn" { value = aws_dynamodb_table.images.arn }
