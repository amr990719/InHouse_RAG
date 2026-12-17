# Deployment guide

What runs, which env value does what, how to deploy on one machine, where the models come from, and how the vector
database and the SQL database come into existence. Verified: code, unit and integration tests, `docker-compose.prod.yml`
validates and the dev stack runs. **Not run end to end:** the production compose file as a whole and the GPU (vLLM) path.
Do the first deploy on a staging host.

## 1. The product in one paragraph

Companies are created by an operator in the web console (`/admin/tenants/new`: name, admin, users, seats, document packs).
There is no self sign-up (`ALLOW_SIGNUP=false`). Company members read every folder of their company; only the company
admin uploads, deletes and manages settings. Documents are parsed, chunked, embedded and stored in the company's own vector
collection. Chat answers use only that company's excerpts and cite file and page. The company admin chooses the chat models
(platform model, own BYOK keys, custom endpoint) and the **embedding models** (platform catalog, or their own OpenAI, Google
or custom endpoint). Reindex adds a collection for the new model and deletes nothing; chat searches the models the admin
ticked. No online payments: the operator records offline payments.

## 2. Pieces and where each lives

| Piece | What | Where it lives | Who creates it |
|---|---|---|---|
| web | Next.js app, only public service | container (behind caddy) | `docker compose` |
| api | FastAPI backend (HTTP) | container | `docker compose` |
| worker | indexing, deletes, offboarding (outbox) | container, same image as api | `docker compose` |
| SQL database, auth, file storage | users, companies, plans, documents, chats, uploaded files | **Supabase** (managed, outside compose) | you create the project; the schema is applied by a command |
| vector database | Qdrant, one collection per company and embedding model | container + volume `qdrant_data` | compose starts it; the app creates collections itself |
| chat and embedding models | vLLM (GPU) or Ollama (CPU), or a hosted endpoint | containers on a no-internet network, or elsewhere | compose profile, or env values pointing to a hosted endpoint |
| caddy | HTTPS, certificates | container | `docker compose` |

```
internet -> caddy :443 -> web -> api -+-> vllm-chat / vllm-embed (gpu profile)   network `internal`: no internet,
                                      +-> ollama (cpu profile)                  no published ports
                          worker -----+-> qdrant (platform)
api, worker -> network `public`: Supabase and outbound provider calls only
```

## 3. How the databases come into existence

**SQL (Supabase).** Create a Supabase project in the dashboard (one project serves all companies). Put its URL, publishable
key, secret key and the Postgres connection string in `.env`. Then run the schema once; it is idempotent and also applies
upgrades (new columns, tables, functions, the private `documents` bucket, RLS with no policies for `anon`/`authenticated`):

```bash
docker compose -f docker-compose.prod.yml --env-file .env exec api python -m app.cli apply-schema
# or from a checkout: cd backend && uv run python -m app.cli apply-schema
# or paste backend/app/adapters/supabase/schema.sql into the Supabase SQL editor
```

Re-run it after every release that changes `schema.sql` (the change log is in `CLAUDE.md`). Supabase also needs:
Authentication > URL configuration: set **Site URL** to your public address (invite links point there); and an **SMTP
provider** (Authentication > SMTP). The built-in mailer is rate limited and unfit for sending company invitations.

**Vector database (Qdrant).** Nothing to create by hand. The compose file starts one Qdrant (`QDRANT_API_KEY` required).
The app creates collections lazily or when a company is created, named `t_<company id>__<model>__<dimensions>`
(one per embedding model the company uses). A company that brings its own Qdrant (settings, public https) gets
`<its collection>` for the platform default model and `<its collection>__<model>__<dims>` for other models on its server.
Back up the `qdrant_data` volume; vectors can also be rebuilt from the stored files with a reindex.

**Files.** Uploaded files live in the private Supabase bucket `documents` (one copy per document, regardless of how many
embedding models index it).

## 4. Environment values

Copy `.env.example` to `.env` (backend and compose only; the frontend never receives these). Never commit `.env`.

| Variable | Meaning | Production value |
|---|---|---|
| `ENVIRONMENT` | `development` or `production` (compose sets production) | production |
| `ALLOW_SIGNUP` | open self sign-up | **false** (true only to create the very first account, then back) |
| `CORS_ORIGINS` | allowed browser origins, JSON list | your public address, e.g. `["https://app.example.com"]` |
| `MAX_UPLOAD_BYTES` | upload size cap | default 20 MB |
| `RETRIEVAL_LIMIT`, `RETRIEVAL_MAX_CHARS` | excerpts sent to the model | defaults |
| `VECTOR_STORE`, `DATA_STORE`, `FILE_STORAGE`, `AUTH_PROVIDER` | adapters | `qdrant`, `supabase`, `supabase`, `supabase` |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `SUPABASE_DB_URL` | your Supabase project (secret key = service role: backend only) | from the dashboard |
| `QDRANT_URL`, `QDRANT_API_KEY` | platform Qdrant (compose overrides the URL to `http://qdrant:6333`) | generate a long random key |
| `INHOUSE_MASTER_KEY` | Fernet key that encrypts every stored API key (BYOK, custom endpoints, company embedding models, company Qdrant keys) | generate once; **back it up**: losing or changing it makes every stored key unusable |
| `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` | the platform default embedding model (`ollama` or `openai` for vLLM/any OpenAI-compatible endpoint). Dimensions must match the model | see section 6 |
| `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY` | endpoint and key for `EMBEDDING_PROVIDER=openai` (empty key = `PLATFORM_GPU_API_KEY`) | gpu profile: set by compose |
| `EMBEDDING_CATALOG` | extra platform embedding models company admins can choose, JSON list `[{"provider":"ollama","model":"nomic-embed-text","dimensions":768}]`. The model must be installed. **Must be identical on every api and worker replica** (a document that needs an unknown model is retried for ~35 minutes, then fails) | optional |
| `OLLAMA_BASE_URL`, `PLATFORM_LOCAL_MODEL` | CPU path: Ollama address and the built-in chat model (`llama3.1:8b`) | cpu profile: set by compose |
| `PLATFORM_GPU_BASE_URL`, `PLATFORM_GPU_MODEL`, `PLATFORM_GPU_API_KEY` | GPU path: vLLM chat endpoint, model, key. When set it becomes the default platform agent and also reads document structure | gpu profile |
| `MANAGED_PROVIDER`, `MANAGED_MODEL`, `MANAGED_API_KEY`, `MANAGED_CREDITS_PER_1K_TOKENS` | a hosted model you pay for and meter in credits (all three first values required) | optional |
| `RUN_WORKER` | run the indexing worker inside this process | `false` on `api`, `true` on `worker` (compose does this) |
| `LOG_FORMAT` | `text` or `json` | json (compose) |
| `ENFORCE_PLANS`, `TENANT_GRACE_DAYS` | enforce plan limits (seats, documents, storage); days of full access after a payment period ends | decide before go-live; `ENFORCE_PLANS=false` ignores limits |
| `EGRESS_PROXY_URL`, `INTERNAL_DATA_DOMAIN` | reserved: the proxy is not wired into the backend yet; `INTERNAL_DATA_DOMAIN` is for operator-attached internal Qdrant hosts | leave as compose sets them |
| `SITE_ADDRESS` | caddy host name; with a real domain caddy gets a certificate | your domain |
| `VLLM_API_KEY`, `HF_TOKEN` | key between api and vLLM; Hugging Face token to download gated weights | random key; token if needed |
| web only: `BACKEND_URL`, `COOKIE_SECURE` | where web finds the api (compose: `http://api:8000`); `COOKIE_SECURE=false` only to test a production build over plain http | defaults |
| mobile only: `EXPO_PUBLIC_API_URL` | api address the app calls | your public API address |

## 5. First deployment, step by step (one machine)

1. **Host:** Linux with Docker. GPU profile: NVIDIA driver and `nvidia-container-toolkit`. A DNS A record for your domain points to the host; firewall: only 80/443 open.
2. **Supabase:** create the project, set SMTP and Site URL (section 3), copy the four values.
3. **`.env`:** `cp .env.example .env`, fill the table above. Generate the secrets:
   `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` (master key) and `openssl rand -hex 32` (`QDRANT_API_KEY`, `VLLM_API_KEY`). Set `SITE_ADDRESS`, `CORS_ORIGINS`.
4. **Download the model weights once** (the only step where containers need internet):
   `docker compose -f docker-compose.prod.yml --env-file .env --profile bootstrap up model-fetch` (GPU) or `... up ollama-fetch` (CPU).
5. **Start:** `docker compose -f docker-compose.prod.yml --env-file .env --profile gpu up -d --build` (or `--profile cpu`).
6. **Schema:** `docker compose -f docker-compose.prod.yml --env-file .env exec api python -m app.cli apply-schema`.
7. **First operator:** self sign-up is closed, so create the first account in the Supabase dashboard (Authentication > Users > Add user, with a password), then
   `docker compose -f docker-compose.prod.yml --env-file .env exec api python -m app.cli operator grant you@example.com`.
   (Alternative: set `ALLOW_SIGNUP=true`, restart, sign up at `/sign-up`, set it back to `false`, restart.)
8. **Check:** `docker compose ... ps` (api healthy; for Supabase and Qdrant status run `docker compose ... exec api python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/api/v1/health').read())"`), then sign in at `https://<SITE_ADDRESS>/sign-in` and open `/admin`.
9. **First company:** `/admin/tenants/new`. Admin and users get invitation mails (they set a password from the link). Without "activate now" the company is read-only until you record its first payment (`/admin/tenants/<id>`).

Updates: `git pull`, `docker compose ... up -d --build`, then `apply-schema` if `schema.sql` changed. With more than one api or worker replica, every replica must run the same image and the same env.

## 6. Models: where they come from

Three ways, mix freely. A company's own models (section 7) are separate from the platform ones.

1. **Own GPU machine (vLLM), recommended for real use.** `--profile gpu`. Set `PLATFORM_GPU_MODEL` (chat, a Hugging Face id),
   `EMBEDDING_PROVIDER=openai`, `EMBEDDING_MODEL` (HF embedding id), `EMBEDDING_DIMENSIONS` (that model's size), `VLLM_API_KEY`.
   Compose wires the endpoints. Weights are downloaded once by the bootstrap step; the model containers have no internet.
   Pin the `vllm/vllm-openai` image tag and check the embedding flag (`--task embed`) on the first run: this path is untested.
2. **CPU (Ollama).** `--profile cpu`. Defaults `llama3.1:8b` (chat) and `qwen3-embedding:8b` (4096 dims). Slow, fine for a demo or a few users.
3. **A hosted endpoint instead of a local model (cheapest to keep running).** Chat: `MANAGED_PROVIDER/MODEL/API_KEY`.
   Embeddings: `EMBEDDING_PROVIDER=openai` with `EMBEDDING_BASE_URL` and `EMBEDDING_API_KEY` pointing to any OpenAI-compatible
   embedding endpoint (for example vLLM on a scale-to-zero GPU service). Then skip the model containers and run only caddy, web, api, worker and qdrant.
   Your documents' text goes to that provider; keep that in mind for the "data stays inside" promise.

Changing the platform default embedding model: change the three `EMBEDDING_*` values, restart, then `exec api python -m app.cli reindex`
(queues all documents; the old collection stays until a company admin deletes it in Agents > Search models).

## 7. What a company admin can do (no operator needed)

Settings > Models: add chat models (BYOK Claude, ChatGPT, Gemini, Grok, or a custom https endpoint). Keys are encrypted and never shown again.
Agents > Search models: pick the default embedding model for new groups (each group keeps its own models, chosen in the Library); add the company's own embedding model (OpenAI, Google,
or a custom OpenAI-compatible https endpoint; the dimensions are detected with a test call); reindex; delete one model's vectors or one company model. Adding a company model needs the admin's consent (`consent: true`: document text may go to that provider); the company
egress policy `platform_only` (the default) only blocks platform agents that call a third party. A company with its own Qdrant gets the same features on its server.

## 8. Before you go live

- Rotate the Supabase keys if they ever appeared in a log or chat; decide `ENFORCE_PLANS`; `ALLOW_SIGNUP=false`; `CORS_ORIGINS` and `SITE_ADDRESS` set to the real domain.
- Back up: the `qdrant_data` volume, the Supabase project (point in time recovery on a paid plan), `INHOUSE_MASTER_KEY`, `.env`.
- Run the checks from `CLAUDE.md` (`ruff`, `mypy`, `lint-imports`, `pytest`, `pytest -m integration`, `pnpm typecheck`, `pnpm --filter ./apps/web build`).

## 9. Security notes

- The model containers and Qdrant sit on the `internal` network (`internal: true`): no internet, no published ports.
- Every company has its own collections; the `owner_id` filter and a post-check on every hit stay as further layers. A company's models, keys and vectors are visible only to that company (tested). A suspended company can do nothing except `/me`.
- The api and worker have outbound access (Supabase, provider calls). Tenant-typed URLs are checked by the in-app SSRF guard (`net_guard`, pinned at connect time); the `egress` proxy exists in compose but is not wired in yet.
- Host root can read every container's env and volume: this is one machine and the operator is trusted.

## 10. Known gaps

- The GPU path and the production compose file as a whole were not run end to end. Real OpenAI/Google/custom embedding calls were tested only against fakes.
- One machine is one failure domain: no HA, no CI/CD, no automatic backups.
- Several api/worker replicas are supported (the outbox uses `SKIP LOCKED`), but `POST /chats/{id}/stop` only reaches the replica that runs the answer (use sticky sessions), and a company suspension reaches all replicas after a short cache delay.
- `/me.workspace_id` picks the user's first company membership; a user who joins a company loses their old personal BYOK agents from view.
