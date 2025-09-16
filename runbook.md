
# Runbook (Short)

This document covers two operational procedures: **auto-quarantine steps (CAPTCHA)**
and **auto-replace a node**.

---

## 1) Worker receives CAPTCHA repeatedly (auto-quarantine steps)

**Goal:** stop bad traffic, avoid polluting metrics, and isolate problematic URLs/targets.

**Signals**
- Rising `crawler_error_total` with `status='captcha'`
- Many entries in `/quarantine` endpoint

**Steps**
1. **Inspect recent quarantine**  
   `curl http://worker:8000/quarantine` (or via localhost port-forward in Compose)
2. **Blocklist the target pattern** in the application config (e.g., route rules or queue filter)
3. **Throttle or rotate identity**  
   - Rotate proxy / user-agent if applicable
   - Slow down enqueue rate for that domain (backoff policy)
4. **Scale down workers** temporarily if the error storm affects stability  
   `docker compose up -d --scale worker=1`
5. **Verify recovery** in metrics dashboard (Prometheus/Grafana)  
   Ensure error rate drops; success rate stabilizes.

**Prevention**
- Add domain-level rate limits in the producer
- Alert on `captcha` ratio > X% in N minutes

---

## 2) Replace a bad node (auto-replace)

**Compose (local/dev)**
- Force-recreate a worker container:  
  `docker compose up -d --force-recreate worker`
- Or roll in more capacity:  
  `docker compose up -d --scale worker=3`

**Kubernetes (if deployed there)**
1. **Drain the node** (cordon + drain) to move pods away:  
   `kubectl cordon <node> && kubectl drain <node> --ignore-daemonsets --delete-emptydir-data`
2. **Delete bad pods** (they will be recreated by the Deployment):  
   `kubectl delete pod -l app=worker`
3. **Verify** with:  
   `kubectl get pods -l app=worker -w`
4. **(Optional) Node replacement** via your IaaS (Terraform or cloud auto-scaling group)

**Validation**
- `/healthz` returns 200
- Throughput returns to normal; error counters stable
