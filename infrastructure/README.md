# Infrastructure Directory

This directory contains all infrastructure-as-code for NexaCloud.

## Structure (Phase 8+)

```
infrastructure/
├── terraform/          # Terraform modules for AWS
│   ├── main.tf
│   ├── variables.tf
│   ├── outputs.tf
│   └── modules/
│       ├── ec2/
│       ├── rds/
│       ├── s3/
│       └── iam/
├── prometheus/
│   └── prometheus.yml  # Prometheus scrape config
└── grafana/
    └── dashboards/     # Grafana dashboard JSON exports
```

Terraform and observability configs will be added in Phases 6, 8, and 9.
