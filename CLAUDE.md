# inhouse

AI study and knowledge app: users upload documents into note groups, chat with them via agentic RAG
(answers cite file and page), and later generate summaries, flashcards and quizzes. Chat agents are
abstracted (local, managed, BYOK, custom endpoint); infrastructure is abstracted (Qdrant, Supabase)
behind ports. No online payments: companies pay offline and an operator records it (manual ledger). Status: M1-M7 done, plus stored multi-chat, model picker and external models; see milestone list in the
bootstrap prompt.

## Run it

- Config: `cp .env.example .env`, fill Supabase values (local stack or hosted dev project; URL and keys go only in the backend env).
- Local Supabase (Docker, config in `supabase/config.jsonc`, data kept in volumes): `npx supabase@3.8.0 start`,
  stop with `npx supabase@3.8.0 stop` (never `--no-backup` or `db reset`: they delete the data). Default keys on all interfaces: keep the firewall closed (README section 5).
  Studio :54323, invitation mailbox :54324. The schema still comes only from `apply-schema`, not from `supabase/migrations`.
- Stack: `docker compose up` (add `--profile local-llm` for Ollama). API at `http://localhost:8000/api/v1/health`.
- Backend: `cd backend && uv sync && uv run python -m app.dev` (auto-reload; `uvicorn --reload` can hang on Windows, see `app/dev.py`). Restart it after an `.env` change.
- Demo company, no database needed: `cd backend && uv run python -m app.demo` (memory adapters, local Ollama, state in
  `backend/.demo/`, `--fresh` starts over; documents in `demo/documents/<folder>/`). Then start the web app.
- Backend checks: `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports && uv run pytest`
- Integration tests (real Supabase dev project with schema applied, Email confirmation OFF, plus Qdrant):
  `docker compose up -d qdrant && cd backend && uv run pytest -m integration`
- Frontend: `cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm --filter @inhouse/auth test`
- Web dev: backend on :8000, then `cd frontend/apps/web && pnpm dev` (http://localhost:3000). Mobile: `cd frontend/apps/mobile && pnpm start` then press `i` (needs Xcode simulator; Expo Go installs itself).
  Set `EXPO_PUBLIC_API_URL` for Android emulators and phones.
- Regenerate the API client after any backend route/schema change:
  `cd backend && uv run python -m app.cli export-openapi > ../frontend/packages/api-client/openapi.json && cd ../frontend && pnpm --filter @inhouse/api-client generate`
- Regenerate theme CSS after editing tokens: `pnpm --filter @inhouse/ui-tokens build:css`
- Production: `docs/deployment.md` (one machine, `--profile gpu|cpu`). Add a company: operator console `/admin/tenants/new`.
- Frontend data-access check: `bash scripts/check-no-frontend-data-access.sh`
- Apply schema (from M3): `uv run python -m app.cli apply-schema` (needs `SUPABASE_DB_URL`), or paste
  `backend/app/adapters/supabase/schema.sql` into the Supabase SQL editor.

## Folder rules

- `/frontend` and `/backend` never import each other; they talk over HTTP only.
- The frontend never touches Supabase, Qdrant, storage or the database, and never gets their URLs or keys.
- API types in the frontend are generated from the backend OpenAPI schema (`packages/api-client`).
- Business logic, workflows and routes depend only on `app/ports`. Only `app/adapters/*` import vendor SDKs.
- UI is Tailwind with tokens from `packages/ui-tokens` (see `frontend/DESIGN_NOTES.md`). English only in this repo.

## Adding an adapter

Implement the port in `app/adapters/<vendor>/`, register it in `app/container.py`, select it with
env (`VECTOR_STORE`, `DATA_STORE`, `FILE_STORAGE`, `AUTH_PROVIDER`). Agent providers go in
`app/adapters/agents/`.

## Schema changes

No migration tool. Edit `adapters/supabase/schema.sql`, keep it idempotent, record the change below.
Every table has RLS enabled with no policies for `anon`/`authenticated`.

Schema change log:
- Initial schema (users, groups, documents, agent_configs, usage_records, outbox_events, RPC functions, private `documents` bucket).
- Added `groups.agent_config_id` (agent chosen for a note group).
- Added `chats` and `chat_messages`.
- Organizations: `organizations`, `memberships`, `folder_access`, `agent_configs.org_id`. `groups.owner_id` and
  `documents.owner_id` now reference `organizations` (the tenant); a personal user's org id equals the user id and
  is backfilled. RPCs `mark_document_deleting_with_event` and `delete_group_with_events` lost their owner argument.
- Added RPC `requeue_documents()` (reindex command).
- Data note (no schema change; deployment adds none): vectors live in one Qdrant collection per tenant, not in a table; see Library and chat.
- Two roles: `memberships.role` is now `admin|member` (existing `owner` rows become `admin`, CHECK swapped in a DO
  block). `folder_access` table removed from the schema (the old table is left in place until dropped by hand).
- Single-workspace model: no column changes. Deletes the inactive `starter`/`business` plan rows that no
  subscription uses (idempotent). `SIGNUP_MODE` is gone.
- Seat/document-pack pricing: `plans` price-list columns (`price_per_seat_cents`, `doc_pack_size`, `price_per_doc_pack_cents`,
  `min_seats`, `min_doc_packs`, `storage_mb_per_doc_pack`, `credits_per_seat_month`, `provider_seat_price_id`,
  `provider_doc_pack_price_id`), new `standard` plan row, `starter`/`business` set inactive, `subscriptions.seats` and `doc_packs`.
- Seed upsert for plans `starter` and `business` (prices, limits, currency; `provider_price_id`/`active` untouched).
- Multi-tenancy (additive): `tenants` (backfilled), `tenant_data_sources`, `plans` (seeded free/starter/business), `subscriptions`,
  `usage_counters`, `invoices`, `billing_events`, `admin_audit`, RPC `consume_credits`, `users.is_operator`, `usage_records.org_id`;
  document RPC outbox payloads carry `tenant_id`; `subscriptions.provider_event_at` (out-of-order webhook guard).
- Manual billing (replaces online payments): added `payments` (offline payment ledger, unique per tenant and receipt number) and
  `subscription_requests`, both with RLS and no grants. `invoices`, `billing_events`, `plans.provider_*price_id`,
  `subscriptions.provider_customer_id/provider_subscription_id/cancel_at_period_end/provider_event_at` are no longer used or
  created on a fresh database; existing databases keep them (drop by hand when convenient).
- Per-company embedding model: `tenants.embedding_model text` (nullable; an embedding catalog key, null = platform default) and RPC `requeue_tenant_documents(uuid)`.
- Added `tenants.search_models text[]` (null = search every collection of the company; else only those model keys; the write model is always included). Dropped again later (chat searches the group's own models; the column was unused and empty).
- Added RPC `requeue_group_documents(uuid)` (admin reindex of one note group; additive).
- Group embedding models: `groups.embedding_models text[]` (null = company default) and `document_embeddings` (document, group, model key, status pending|indexed|failed; RLS, no grants). One-off for old data: `uv run python -m app.cli backfill-embeddings`.
- Company embedding models: `embedding_models` (RLS, no policies; org_id, provider openai|google|custom, model, dimensions,
  base_url, encrypted key, key_last4, `key` = `{slug}__{dims}` unique per org; max 10 per company).
- Departments and folder access (additive): `departments`, `department_members`, `folder_grants` (composite foreign keys keep
  all three inside one company; RLS, no policies, no grants), `groups.visibility` (company|restricted|private, existing folders stay
  `company`) and `groups.private_to`; `chats.group_id` nullable with `chats.org_id` (a chat over every readable folder) and
  `chats.used_group_ids`; `documents.index_report jsonb`; `claim_outbox_events` got `p_types` (the old two-argument function is dropped).

## Billing (manual)

- No online payments, no Stripe, no webhooks. A company contacts us and pays offline (bank transfer) against a receipt or invoice;
  an operator records it: `POST /admin/tenants/{id}/payments` writes a `payments` row, sets the subscription `active`, provider
  `manual`, `current_period_end` = the paid period's end, and audits. `GET /admin/tenants/{id}/payments` lists them; admins and
  read their own history (no internal notes) at `GET /orgs/{id}/payments`.
- A new company stays `incomplete` (read-only) until its first payment or a manual activation (`activate` on create, or
  `PUT /admin/tenants/{id}/plan`). Companies ask via `POST /orgs/{id}/subscription-requests` (max 5 open); operators list
  `GET /admin/subscription-requests?status=` and close one with `POST /admin/subscription-requests/{id}/handle`.
- Expiry has no job: `effective_plan` treats an `active` subscription past `current_period_end` as `past_due` since that moment,
  full access for `TENANT_GRACE_DAYS`, then read-only. A new payment restores it.
- `GET /plans` and `GET /quote` are a non-binding price estimate; `GET /orgs/{id}/plan` returns status, seats, doc_packs,
  `monthly_total_cents` (estimate), `current_period_end`, `days_left`.

## Agent and consistency rules

- Guardrails always run on our side before and after the model call, for every agent kind: rules first (`guardrails/input.py`),
  then, when `GUARD_MODEL_CHECK` is set, a local model reads the question (`guardrails/model.py`; fails open after 15 s, because
  access control, not the guardrail, is what protects documents).
- `uv run python -m app.cli guard-lab` picks the wording for your model: it attacks the assistant with known and newly written
  jailbreaks and with honest questions that look like attacks, and writes `guard-lab.json`. Run it after changing the chat model.
- Embedding models are chosen per note group (see Library and chat), not per chat.
- Credit policy lives in `agents/policy.py` as config. Default: managed uses credits, local and BYOK do not.
- No queue and no Redis. DB and Qdrant can drift: document states `uploaded -> processing -> indexed | failed -> deleting -> deleted`;
  cross-system writes go through the `outbox_events` table (written in the same RPC as the DB change).
  A worker inside the backend polls it (`OutboxRepo.claim`, SKIP LOCKED, retry with backoff), so
  several backend instances can run safely.
- Local dev and unit tests can use `*=memory` adapters (`DATA_STORE=memory` etc.).

## Web app

- Browser talks only to its own origin. `/api/session/*` signs in/up/out and keeps tokens in HTTP-only
  cookies (`@inhouse/auth`); `/api/proxy/api/v1/*` forwards to the backend with the bearer token
  (auto-refresh on 401) and blocks `/auth/*`. The backend URL is server-side only (`BACKEND_URL`).
- `proxy.ts` only gates pages by cookie presence; the backend verifies every token.
- Data access goes through `@inhouse/api-client` (RTK Query, generated). Styling: Tailwind v4 with
  `@inhouse/ui-tokens/theme.css`. Fonts and icons are self-hosted (no requests to Google).

## Mobile app

- Expo SDK 58, React Navigation, plain React Native components styled from `@inhouse/ui-tokens`
  (antd does not run on RN). Same generated API client and store as web.
- Unlike web, mobile calls the backend directly with a bearer token: `SessionManager` (`@inhouse/auth`)
  keeps the session in `expo-secure-store`, renews it before expiry (one refresh at a time) and the API
  client retries once on 401.
- `frontend/.npmrc` sets `node-linker=hoisted` (Metro needs it) and web/mobile pin the same React version.
  Keep them equal, or hooks break.

## Library and chat

- Upload: `POST /groups/{id}/documents` stores the file and writes a `document.uploaded` outbox event
  (one RPC). The in-process worker then parses (`rag/parse.py`, `rag/blocks.py`: text PDFs, .docx, .csv, .txt, .md), chunks, embeds and
  upserts to the vector store; the document goes `uploaded -> processing -> indexed | failed`. Unreadable
  files fail once with a reason; temporary errors (e.g. embedding server down) retry, then fail.
- Structure: while a multi-page document is indexed, the platform's local model reads its pages in groups
  (`rag/structure.py`) and says whether each is a cover, a section opener, a table of contents or content. Role,
  section number, section title and the section count are stored in every chunk's metadata, and the chat shows
  excerpts under "=== Section 2 of 5: Title ===" headers plus a numbered section list. No code decides what a
  heading is. It costs about 40 s per 6 pages on CPU (background worker), and a failed group only loses its structure.
  Re-run `app.cli reindex` after changing the prompt.
- Chunking agent (`rag/autopilot.py`): nobody sets a chunk size. A file is split at once by a recipe chosen from its structure
  (`rag/recipes.py`: row, heading, page or running text; every piece carries "document > heading"), so it is searchable right
  away. A second event (`document.tune`) then lets a local model write questions with word-for-word answers, searches with them,
  (two of three attempts need a whole rule or list, because single facts are found with any split; a reviewer drops questions with
  a second right answer), finds out why answers were missed, tries other recipes and switches only when one wins clearly (sign test) and also on questions kept aside.
  The result is `documents.index_report` with a status: `improved`, `kept` (nothing tried was clearly better) or `rule` (not
  tested, with the reason). `GET /documents/{id}/index-report`; the library shows it. Settings: `AUTOPILOT_*`.
- Two worker loops (`workers/run.py`): uploads and deletes, and one for the chunking agent, so an upload never waits for a test.
- Ranking (`rag/rank.py`): vectors and keywords (BM25) merged with RRF. A keyword match counts by the share of the question it
  covers, so one shared word in a question asked in another language does not push good passages down. Table rows
  (`metadata.row`) that match only a part of what another row matches are left out (`outdone`): small models mix up people
  with similar names. Documents indexed before this need `app.cli reindex` to get the mark.
- Chats are stored (`chats`, `chat_messages`): any number per folder, plus chats over all folders the user may read
  (`GET/POST /orgs/{id}/chats`; the list of folders is worked out on the server for every message). API:
  `GET/POST /groups/{id}/chats`, `GET/PATCH/DELETE /chats/{id}`, `POST /chats/{id}/messages` (SSE).
  A message is saved with its answer and cited sources, or the provider error. The first message names
  the chat. Deleting a group deletes its chats. The old stateless `/chat` endpoint is gone.
- Answers are written by a background task (`services/chat_runs.py`), not by the HTTP request: leaving the chat does
  not stop them. The assistant message is saved as `status: "generating"` and its text is updated about once a second
  (plus a heartbeat in `updated_at`); clients that return poll `GET /chats/{id}` until it is `done`. A message with no
  heartbeat for a minute is marked interrupted. `POST /chats/{id}/stop` stops it and keeps the partial text. One answer
  at a time per chat (409 otherwise). Stop only reaches tasks of the instance that received it.
- SSE events: `title`, `token` (many), `sources` (once, only cited excerpts), `notice`, `error` (with a
  `code`), `done`. The graph is in `workflows/chat.py` (input guardrail, resolve agent, retrieve, generate,
  output guardrail). Small groups are sent whole in page order; large ones use the best matches
  (`RETRIEVAL_LIMIT`, `RETRIEVAL_MAX_CHARS`). Retrieval is always filtered by owner and group.
- Model choice: each message can carry `agent_id`; the chat remembers it. The apps default to the platform's
  hosted model when one is set (`MANAGED_*`, e.g. Bedrock; listed under "Platform · paid in credits", `hostedModels`
  in `@inhouse/api-client`), else to the built-in local model (`PLATFORM_LOCAL_MODEL`); neither needs a user key. External models are BYOK: Claude (`anthropic`),
  ChatGPT (`openai`), Gemini (`google`), Grok (`xai`, OpenAI protocol). The apps show only these four
  (`EXTERNAL_PROVIDERS` in `@inhouse/api-client`); the backend also accepts `mistral` and `openrouter`.
  Keys are saved without a test call. A bad key shows up as an error in the chat.
- Provider errors are classified in `agents/errors.py` (also from the error body, not only `str(e)`):
  `key_invalid`, `key_revoked`, `permission`, `quota_exceeded`, `rate_limit`, `model_not_found`,
  `unavailable`. Messages are fixed strings, never provider text.
- Forms in the web app use `method="post"` so a native submit can never put a password or key in a URL.
- Vector layout: every tenant has its own collection on the platform Qdrant, `t_{tenant_uuid_hex}__{model_slug}__{dims}`
  (derived, no DB row, created lazily with the owner_id/group_id/document_id indexes by `VectorFactory`). Ingest, search and
  delete all go through it; the `owner_id` filter and the `BoundVectors` post-check stay as defence in depth. A tenant's own
  Qdrant (`tenant_data_sources`, kind `qdrant`) replaces it. The old shared `chunks__{model}__{dims}` collection is legacy:
  never written or created, only read by the migration tool and `vector-report`. Offboarding drops the tenant's collection.
  Move old data (run yourself, after indexing has finished): `uv run python -m app.cli migrate-vectors [--tenant ID]
  [--delete-source] [--force]` (idempotent copy with the same point ids and point-id verification, per-tenant report;
  deletes legacy points only with `--delete-source`; refuses tenants with documents `uploaded`/`processing` unless
  `--force`; `--force` and `--delete-source` cannot be combined), and
  `uv run python -m app.cli vector-report` (collections, counts, leftover legacy points per owner; no text).
- Sign-up: `ALLOW_SIGNUP=false` (default) closes `/auth/sign-up`; accounts come from operator/admin invitations. Set true only to bootstrap the first operator.
- Company embedding models: a company admin adds its own model (OpenAI/Google with a key, or an https OpenAI-compatible endpoint
  via `validate_base_url`) with `POST /orgs/{id}/embedding/models` and removes it with `DELETE .../models/{model_id}` (409 while it
  is the write model; vectors stay, drop them with `DELETE .../embedding/collections/{key}`). Spec keys use an ASCII-lowercase slug (`qwen3-embedding:8b` -> `qwen3_embedding_8b`). Dimensions come from one probe call;
  keys are encrypted and never returned. Rows live in the DB, so every pod sees them: `EmbeddingRegistry.for_tenant(id)` returns the
  platform catalog plus that company's models (key format `{slug}__{dims}`, the platform wins a clash). Ingest, retrieval and the
  embedding API use it. Consent: a company admin must send `consent: true` when adding a company embedding model (422
  otherwise): per-model confirmation that document text may go to that provider; `egress_policy` no longer hides these models.
  Own Qdrant: the platform default model keeps using `ds.collection`; every other model uses `{ds.collection}__{key}` (created lazily
  with that model's dimensions; `ds.embedding_dimensions` applies to the main collection only). Only those names are listed and searched, and sweeps there (document/group delete, offboarding, delete-collection) only delete
  this tenant's points by `owner_id`: no collection on the customer's server is ever dropped; the customer's other collections are never touched. `DELETE .../collections/{key}` works for
  the non-default keys there (empties it); the default key on an own Qdrant gives 409 (it is the customer's main collection).
- Group embedding models: each note group has its own 1-5 models (`groups.embedding_models`, chosen at creation, default = the company's
  default model, materialized so a later company default change does not touch existing groups). The worker indexes every document once per
  group model (one collection copy per model; page structure is read once and shared). An admin adds a model later
  (`POST /groups/{id}/embeddings`: only that copy is built, the other models keep answering) or removes one
  (`DELETE /groups/{id}/embeddings/{key}`: that group's vectors in it are deleted; never the last model). `GET /groups/{id}/embeddings`
  gives each model's state (ready | building indexed/total | failed + error), the company models still available, and `can_chat`
  (at least one model has data, or no documents yet). Chat searches only the group's models (merged with RRF); the apps disable the input
  and point to the admin when `can_chat` is false. `POST /groups/{id}/reindex` redoes every model of the group. Egress: the
  company policy only blocks platform agents that call a third party (`egress_blocked`); a company's own agents and embedding models exist
  because an admin added them with `consent: true` (BYOK agents shared with the company: 400 without it).
- Embeddings: `EMBEDDING_PROVIDER/MODEL/DIMENSIONS` (default Ollama `qwen3-embedding:8b`, 4096, runs locally: no document text leaves the machine). A company admin picks another model from `EMBEDDING_CATALOG` (Agents > Search models); it becomes the default for new groups (existing groups keep their own models), reindex (`POST /orgs/{id}/reindex`, nothing deleted) re-indexes every document with all of its group's models, and chat searches the group's collections and merges them (RRF). Deletes sweep every collection.
  After changing the model: update `.env`, restart the backend, then `uv run python -m app.cli reindex` (queues every indexed or failed
  document; the old collection stays in Qdrant until you delete it).
- Local models: `docker compose --profile local-llm up -d` starts Ollama and pulls the embedding model and
  `PLATFORM_LOCAL_MODEL` (first run downloads about 2.3 GB). Docker on macOS runs Ollama on CPU, so answers are slow.
- Web streams with `streamChat` (fetch + SSE parser in `@inhouse/api-client`); mobile passes `expo/fetch`.

## Agents

- All four kinds run through one `LangChainAgent` (`adapters/agents/`); they differ only in config. Provider
  switch lives in `adapters/agents/models.py`. Provider exceptions are mapped in `agents/errors.py`
  (use `with agent_errors():` around model calls). Token usage: `agents/usage.py`; credits: `agents/policy.py`.
- Platform agents come from env (local Ollama always, managed if `MANAGED_*` are set), not DB rows.
- Amazon Bedrock is a platform-only provider (`MANAGED_PROVIDER=bedrock`, `EMBEDDING_PROVIDER=bedrock`, `AWS_REGION`),
  never a user BYOK choice. It signs in with the platform's Bedrock API key (`AWS_BEARER_TOKEN_BEDROCK`,
  process-wide, never a customer's key) or, without one, the AWS credential chain (`aws login` locally, env keys in containers).
  Clients come from `adapters/agents/bedrock.py`, so credentials are checked per call, not at startup. Output is always
  capped (`BEDROCK_MAX_TOKENS`). AWS errors are mapped by error code in `agents/errors.py`.
- A cheaper model per task: `params = {"task_models": {"router": "<model>"}}` on an agent config.
- Add a provider: add it to `BYOK_PROVIDERS` (domain) and a `case` in `adapters/agents/models.py`.

## Organizations and access

- One user type, one workspace. Users never choose between personal and company. Every account has its own
  workspace (an `organizations` row with id == user id, created on first request, `free` plan); groups, documents
  and chats live in the workspace. A company is just a workspace with more members, created only by operators
  (`POST /admin/tenants`, CLI); there is no user-facing company creation. `owner_id` on groups, documents and
  vector payloads is the workspace id. Groups are the folders.
- The workspace in use (`GET /me.workspace_id`, also `default_org_id`) is the company the user belongs to, else
  their own (`AccessService.workspace_id`). `GET /orgs` lists memberships with `is_workspace`; `kind` is not in the
  API (the DB column stays; `/admin` still shows it to operators). Groups without `org_id` go to the workspace.
- Roles: only `admin` and `member`. Admins exist only because a platform operator made them: `POST /admin/tenants`
  (`owner_email` becomes admin), `POST /admin/tenants/{id}/admins {email}` (invites if no account) and
  `DELETE /admin/tenants/{id}/admins/{user_id}` (never the last one); all audited. A self-signup user is `admin` of
  their own workspace. A company admin adds and removes normal users only (`POST/DELETE /orgs/{id}/members`, seat
  limit 402); any attempt to grant or touch the admin role gives 403 `admin_role_operator_only`.
- Folder access: a folder is `company` (every member reads it), `restricted` (only the departments and people it was granted to)
  or `private` (one member's own: only they see it, not even the admins, who get totals only). A department is a set of people.
  Grants only add access; there is no "deny". `decide()` in `services/access.py` is the only rule set: routes, chat retrieval
  and the admin's "Check access" page all call it. Admins manage company and restricted folders; members read, and write only in
  their private folders. New folders are `restricted` until the admin opens them. Admin API: `/orgs/{id}/departments`,
  `/orgs/{id}/folder-access`, `/orgs/{id}/access-check/{user_id}`; web: Settings > Access.
- A company's admins set up and do not chat (403 `admin_no_chat`, `GET /me` `can_chat: false`). The admin of a personal workspace
  is its only user and chats.
- A chat is hidden while its owner may no longer read a folder whose text it used (`chats.used_group_ids`).
  `GET /me` and `GET /orgs` return `role` (`admin|member`) and `can_write`.
- Admins also own models, settings, billing/plan, payments, subscription requests, data source and the member list.
  Members of a company can use only platform agents and the workspace's org agents; they cannot create agents
  (no personal BYOK in a company; self-signup users keep theirs).
- `services/access.py` (`AccessService.group(user, folder, level)`) is the only access decision. Every route that
  touches a folder, document or chat calls it; no access gives 404, too low a level gives 403. Chats stay private
  to their user (admins cannot read members' chats) and are hidden when the member is removed.
- Retrieval filters by organization and folder in the vector store, then drops any hit from another folder
  before the model sees it (defence in depth). Org agents (`agent_configs.org_id`, admin-created) are usable by
  members; the key stays server-side.

## Security

- BYOK keys: encrypted at rest with `INHOUSE_MASTER_KEY`, never returned (only `key_last4`), never logged.
- The Supabase secret (service role) key lives only in the backend env. The backend checks ownership on every query.
- Vector search always requires `owner_id`, and each tenant's vectors sit in their own collection, so a missing filter still cannot cross tenants.
- Admin rights are granted only by operators (`/admin`); company admins cannot create, change or remove admins.
  Admins manage the workspace but never read other users' chats.
- Custom endpoints require https (http://localhost only in development).

## Deployment

- Full guide: `docs/deployment.md`. One machine: shared caddy/web/api/worker/egress/platform Qdrant plus the models, on a network
  with no internet (`inhouse_internal`); each company has its own collection on the platform Qdrant.
- Models: `--profile gpu` runs vLLM (`PLATFORM_GPU_*`, `EMBEDDING_PROVIDER=openai`, `EMBEDDING_BASE_URL`); `--profile cpu` runs Ollama.
  Weights are fetched once by the `bootstrap` profile (the only containers with internet); model servers run offline.
  When `PLATFORM_GPU_*` is set that agent is the default and also reads page structure while indexing.
- A new company = operator console `/admin/tenants/new` (admin, users, seats, packs; creates the company's collection on the
  platform Qdrant). No script. `POST /admin/tenants` takes `member_emails`; admin plus users must fit in `seats` (else 422).
- `attach-source --internal` is CLI-only and accepts only hosts under `INTERNAL_DATA_DOMAIN` (no SSRF check, no pinned transport for
  those hosts). Tenant-typed URLs keep the full `net_guard` checks. Per-company URLs and keys are never env values.
- The `egress` compose service exists, but the backend does not consume `EGRESS_PROXY_URL` or wire traffic through it yet;
  tenant URL protection today is the in-app SSRF guard in `net_guard`.
- Not run yet: the GPU path. Not done: network-level egress enforcement, HA, provisioning from the operator console.

## Conventions

Python: ruff, mypy strict, pytest. TypeScript: strict, no `any`. Conventional Commits.
