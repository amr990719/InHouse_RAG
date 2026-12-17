# Multi-tenant SaaS architecture (decisions)

The product is rented to independent companies. Tenant = `organizations.id` (personal orgs too).
Control plane (ours, Supabase): users, tenants, memberships, plans, subscriptions, usage, audit.
Data plane (per tenant): vector collection (platform Qdrant by default, or tenant-supplied Qdrant), files under a tenant prefix.

## Decisions

- Isolation is structural: code that touches tenant data gets an object bound to one tenant
  (`TenantVectors`, `TenantFiles`) built from a verified `TenantContext`. No tenant id or collection
  argument exists on those objects. The `owner_id` filter stays as defence in depth; a foreign hit raises.
- Vector layout: every tenant always has its own collection on the platform Qdrant,
  `t_{tenant_uuid_hex}__{model_slug}__{dim}`: derived (no row needed), created lazily with payload indexes, used for
  ingest, search and delete. Offboarding drops it. The shared `chunks__{model}__{dim}` collection is legacy and read-only
  (`app.cli migrate-vectors` copies a tenant's points out with the same ids; `--delete-source` removes them from legacy
  only after point-id verification; tenants with documents still `uploaded`/`processing` are refused unless `--force`,
  which cannot be combined with `--delete-source`;
  `app.cli vector-report` shows counts). Switching later to a shared collection with JWT filter claims stays possible. Tenant-supplied Qdrant is a `tenant_data_sources` row.
  pgvector BYO is out of scope (raw TCP SSRF surface). A down data source never falls back to the platform store.
- Embeddings are computed by the platform; tenant DBs only store vectors.
- Roles: two per workspace, `admin` and `member`. Admins are set only by operators (`POST/DELETE
  /admin/tenants/{id}/admins`, audited, never the last one); company admins add and remove members only
  (403 `admin_role_operator_only` otherwise). Every member reads all folders and documents and chats over
  them; only admins write (folders, uploads, deletes, models, settings, billing, data source). Chats stay
  private to their user, admins included. A self-signup user is `admin` of their own workspace.
- Agents: a company member may only use platform agents and the workspace's org agents (created by its
  admins); personal BYOK agents exist only in a self-signup user's own workspace.
  `tenants.egress_policy` defaults to `platform_only` for companies.
- Default LLM: `platform_gpu` kind, an OpenAI-compatible vLLM endpoint on our GPU node.
- SSRF: tenant URL protection today is the in-app `core/net_guard.py` guard (https, no private/metadata IPs,
  connect-time pinning, no redirects) for agent endpoints and data sources. The `egress` compose service exists, but
  the backend does not consume `EGRESS_PROXY_URL` or wire traffic through it yet.
- Plans (table `plans`, seeded): `starter`, `business` (+ `free` for personal orgs). Limits: projects, documents,
  storage MB, members, monthly credits, BYO vector DB, custom LLM. Trial 14 days, no card. `past_due` grace 7 days,
  then read-only. Counts are computed live; only credits use an atomic counter. `ENFORCE_PLANS=false` first.
- Billing: manual ledger (`payments`, `subscription_requests`); operators record offline payments. No payment provider.
- Operators: `users.is_operator`, routes under `/admin` return 404 to others, every action audited, never read content.
- Limit errors: HTTP 402 `{detail:{code,limit,used,max,plan,upgrade_to,message}}` (`limit_exceeded`, `plan_required`,
  `subscription_inactive`), 403 `tenant_read_only` / `tenant_suspended`, 409 `data_source_unhealthy`.
- Deployment (full guide: `docs/deployment.md`): one machine, one shared control plane (caddy, web, api, worker, egress,
  platform Qdrant, managed Supabase) plus **one collection per company** on the platform Qdrant, created with the company in the operator
  console (a company's own Qdrant can still be attached with `app.cli tenant attach-source --internal`). Chat and embedding
  models (vLLM on GPU, or Ollama on CPU) run on the same machine on that network, which has no internet; weights are
  fetched once by a separate `bootstrap` container. A company's Qdrant URL and key are rows in `tenant_data_sources`
  (key encrypted with `INHOUSE_MASTER_KEY`), never env. `--internal` is CLI-only and only for hosts under
  `INTERNAL_DATA_DOMAIN`; tenant-typed URLs still pass the SSRF guard. A per-company web/api stack was rejected: users,
  billing and the operator console are shared, so it would only add cost. JSON logs with `tenant_id` and never
  message/document text, additive-only schema changes, images built in CI, migrate then deploy.

## Waves

1. Wave 1 (parallel): (A) isolation core + schema + container, (B) net_guard + agent registry fix, (C) deploy images/runtime.
2. Wave 2: billing/plans services and enforcement, data sources API, admin API, then API client regeneration.
3. Wave 3: frontend (foundation, public site + settings, operator console), CI/CD workflows, observability.
