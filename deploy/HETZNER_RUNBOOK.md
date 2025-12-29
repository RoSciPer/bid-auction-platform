# Hetzner Autoscale Runbook (summary)

This runbook describes a low-cost, automatable way to scale the auction platform on Hetzner Cloud.

Goals
- Use mostly free/low-cost resources initially.
- Allow automated horizontal scaling when load increases.
- Keep DB and Redis on single dedicated nodes (or managed services) for reliability.

Approach (recommended)

1) Hetzner Cloud basics
   - Use Hetzner Cloud instances (cx31/cx41 families recommended for app nodes).
   - Use Hetzner Load Balancer or a small Nginx LB instance.
   - Use Hetzner Managed PostgreSQL if available; otherwise, run Postgres on a dedicated cx51 with backups.

2) Kubernetes (recommended for automation)
   - Provision a small k3s/kubernetes cluster on Hetzner (or use Hetzner Kubernetes Service if available).
   - Install Hetzner Cloud Controller Manager (CCM) and Cluster Autoscaler.
   - Deploy app as stateless Deployment behind a Service + Hetzner LoadBalancer.
   - Deploy Redis (or use managed Redis) and Postgres (managed or StatefulSet + PVC).
   - Use Horizontal Pod Autoscaler (HPA) on the Django app and Celery workers.

3) Non-Kubernetes (VM-based autoscale)
   - Use `hcloud` CLI or Terraform to create a pool of identical app VMs from a snapshot image.
   - Run a small monitor that watches Celery queue depth and CPU; when thresholds are reached create new VM(s) via `hcloud server create` and add them to the load balancer backend.
   - After load drops, remove excess VMs via `hcloud server delete`.

4) Autoscaling rules (suggested)
   - App scale-up: CPU > 70% for 2 minutes OR 95th percentile latency > 500ms for 2 minutes.
   - App scale-down: CPU < 30% for 5 minutes and request rate low.
   - Worker scale-up: Celery queue length per worker > 100 (or queue depth > 500 total) → add workers.
   - Worker scale-down: queue depth < 50 and CPU low.

5) Recommended initial sizing
   - Postgres: managed DB or cx51 (8 vCPU, 32GB) + pgbouncer.
   - Redis: cx21 (2 vCPU, 8GB) or managed Redis.
   - App nodes: start with 2 x cx31 (4 vCPU, 8GB).
   - Worker nodes: 1–2 x cx31, autoscaled.

6) Networking & security
   - Use private networks for DB/Redis, expose only LB/public endpoints.
   - Use TLS (Let’s Encrypt) on the load balancer.
   - Enforce firewall rules for management ports.

7) Observability
   - Install Prometheus + Grafana. Collect metrics: HTTP QPS, latency, DB connections, Celery queue depth.
   - Add alerts for high error rates, DB connection saturation, RPC failures.

Example `hcloud` commands (quick manual scaling)

```bash
# create a server from snapshot or image
hcloud server create --type cx31 --name app-01 --image ubuntu-22.04 --ssh-key mykey

# list servers
hcloud server list

# delete when not needed
hcloud server delete app-01
```

Terraform / K8s starter pointers
- Use `terraform-provider-hcloud` to provision networking, load balancer, and instances.
- For k8s, use `k0s` or Hetzner K8s and enable the Hetzner CCM + autoscaler: https://github.com/hetznercloud/terraform-provider-hcloud

Notes
- This runbook is a concise guide — I can generate a full Terraform + K8s manifest set if you want to automate provisioning. Start small, measure, then automate scaling rules.
