# inhouse

A document chat for companies that runs on their own machine. Documents live in **folders**; everyone chats only
with the folders they were given access to, plus private folders of their own. Answers come from those files and
show the **file and page** they were taken from. It runs on the web and on mobile.

**See it in five minutes, without a database:** the demo company in [section 3](#demo-company).

## Contents

1. [What it does](#1-what-it-does)
2. [Architecture](#2-architecture)
3. [Local setup](#3-local-setup)
4. [Environment variables](#4-environment-variables)
5. [Supabase and Qdrant setup](#5-supabase-and-qdrant-setup)
6. [How the app works](#6-how-the-app-works)
7. [Document processing flow](#7-document-processing-flow)
8. [Codebase structure](#8-codebase-structure)
9. [Tests and checks](#9-tests-and-checks)
10. [Troubleshooting](#10-troubleshooting)
11. [Known limitations](#11-known-limitations)
12. [Deployment](#12-deployment)

## 1. What it does

- **Library:** create folders and upload PDF, Word (`.docx`), `.csv`, `.txt` or `.md` files (up to 20 MB). On the
  web you can drag and drop files. Each file shows a status: Queued, Indexing, Ready or Failed.
- **Chat with your documents:** ask questions and get a streamed answer with sources (file and page), over one
  folder or over every folder you may read. You can keep many separate chats, and delete them.
- **Chunking agent:** nobody sets chunk sizes. Each file is split by its structure, then an agent tests the split
  with questions it writes itself and changes it only when a second set of questions confirms the change. The
  library shows how each file was split, why, and what was measured.
- **Models:** the **built-in local model** (open source, runs through Ollama, no API key) is the default.
  You can add your own key for **Claude, ChatGPT, Gemini or Grok** and pick that model in the message box.
  A wrong, revoked or out-of-quota key shows up as a clear error in the chat.
- **Access:** a company admin puts people into departments, fills the folders and grants each folder to
  departments or single people (Settings > Access, with a "check access" view that explains every decision).
  Admins set things up and do not chat. Members can also keep private folders nobody else sees. Chats stay
  private to their author.
- **Safety:** the model only ever receives text the person may read, so no trick question can reach another
  department's files. Guardrails check each question before it reaches a model; `app.cli guard-lab` tests which
  extra check works best with your model.

Answers are written by a background task, so you can leave a chat while the model is still answering and
come back later (or press Stop to keep the partial text). Web and mobile (Expo / React Native) have the same
features, except drag and drop (web only).

## 2. Architecture

Two rules shape the whole codebase:

1. **Only the backend touches data.** The web and mobile apps never talk to Supabase, Qdrant or file
   storage. They only call our FastAPI backend. A CI script enforces this
   ([`scripts/check-no-frontend-data-access.sh`](scripts/check-no-frontend-data-access.sh)).
2. **The backend depends on interfaces ("ports"), not on vendors.** Supabase, Qdrant and the model
   providers live in `adapters/`. Swapping one means writing a new adapter. An import check enforces this
   (`uv run lint-imports`).

```mermaid
flowchart LR
    subgraph Clients
        Web["Web app<br/>Next.js"]
        Mobile["Mobile app<br/>Expo / React Native"]
    end

    BFF["Next.js server routes<br/>/api/session and /api/proxy<br/>keep tokens in HTTP-only cookies"]

    subgraph Backend["FastAPI backend (backend/app)"]
        API["REST + SSE API<br/>api/v1"]
        Logic["Services, RAG, chat graph<br/>(LangGraph)"]
        Worker["Outbox worker<br/>in the same process"]
        API --> Logic
    end

    subgraph Supabase
        PG[("Postgres<br/>tables + outbox")]
        Auth["Auth"]
        Store["Storage<br/>private bucket"]
    end

    Qdrant[("Qdrant<br/>vectors")]
    Ollama["Ollama<br/>local chat + embedding models"]
    External["External models<br/>Claude, ChatGPT, Gemini, Grok"]

    Web --> BFF --> API
    Mobile -->|"bearer token"| API
    Logic --> PG
    Logic --> Auth
    Logic --> Store
    Logic --> Qdrant
    Logic --> Ollama
    Logic -.->|"user's own API key"| External
    Worker --> PG
    Worker --> Store
    Worker --> Qdrant
    Worker --> Ollama
```

| Piece | Technology | Role |
|---|---|---|
| Web app | Next.js 16 (App Router), Tailwind v4, Redux Toolkit + RTK Query | UI. Its own server routes sign users in and forward API calls. |
| Mobile app | Expo SDK 58, React Navigation, Redux Toolkit + RTK Query | Same features. Calls the backend directly with a bearer token. |
| Backend | Python 3.12, FastAPI, LangChain, LangGraph | API, document processing, chat. |
| Customer data | Supabase (Postgres, Auth, Storage) | Users, groups, documents, chats, files. Used only from the backend. |
| Vectors | Qdrant | Stores document chunks as embeddings and searches them. |
| Local models | Ollama | Default chat model and the embedding model. |
| Background work | A worker inside the backend | Indexes and deletes documents. There is no Redis or job queue. |

## 3. Local setup

### Prerequisites

| Tool | Version | Used for |
|---|---|---|
| [Docker](https://docs.docker.com/get-docker/) | recent, with Compose v2 | Qdrant and Ollama (and optionally the backend) |
| [uv](https://docs.astral.sh/uv/) | recent | Python environment (installs Python 3.12+ for you) |
| [Node.js](https://nodejs.org/) | 22 | Web and mobile apps |
| [pnpm](https://pnpm.io/installation) | 9 | Frontend workspace |
| [Supabase](https://supabase.com/) | local stack in Docker, or a hosted project | Database, auth, storage |
| Xcode or Android Studio | optional | Only to run the mobile app in a simulator |

Docker Desktop needs enough memory for the local models: the defaults are `llama3.1:8b` (chat) and
`qwen3-embedding:8b` (embeddings), about 10 GB on disk. Give Docker at least 8 GB of RAM. With less, use a
smaller `PLATFORM_LOCAL_MODEL` (for example `llama3.2:3b`) and a smaller embedding model.

### Steps

**1. Configure the environment.**

```bash
cp .env.example .env
```

Then fill in the Supabase values and `INHOUSE_MASTER_KEY` (see [section 4](#4-environment-variables) and
[section 5](#5-supabase-and-qdrant-setup)). Generate the master key like this:

```bash
cd backend && uv sync
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

**2. Start Qdrant and the local models.**

```bash
# from the repository root
docker compose up -d qdrant
docker compose --profile local-llm up -d ollama ollama-pull
```

The first run downloads the embedding model (about 4.7 GB) and the chat model (about 4.9 GB). Follow it with
`docker compose logs -f ollama-pull`. `ollama-pull` exits when the models are ready.

**3. Create the database tables.**

```bash
cd backend
uv run python -m app.cli apply-schema      # safe to run again at any time
```

**4. Start the backend** (http://localhost:8000, API docs at http://localhost:8000/docs).

```bash
cd backend
uv run python -m app.dev
```

Check it: `curl localhost:8000/api/v1/health` should print `{"status":"ok", ...}`. The document-indexing
worker starts together with the backend.

**5. Start the web app** (http://localhost:3000).

```bash
cd frontend
pnpm install
cd apps/web && pnpm dev
```

**6. (Optional) Start the mobile app.**

```bash
cd frontend
pnpm --filter @inhouse/mobile start        # then press "i" for the iOS simulator or "a" for Android
```

The simulator reaches the backend at `localhost:8000`. For an Android emulator or a real phone, see
`EXPO_PUBLIC_API_URL` in [section 4](#4-environment-variables).

**7. Try it.** Open http://localhost:3000, create an account, create a folder in **Library**, drop in a
PDF, wait for **Ready**, then open **Chat**.

### Demo company

A company with departments, seven folders and 14 documents in English, German and Arabic. It needs only Ollama: the
database, files and search index live in the process (saved in `backend/.demo/`), so your real data is not touched.

```bash
ollama pull qwen3:4b-instruct && ollama pull qwen3-embedding:0.6b   # once
cd backend && uv run python -m app.demo                             # --fresh starts over
cd frontend/apps/web && pnpm dev                                    # second terminal, then http://localhost:3000
```

The first command prints the accounts (an admin, one person per department, a newcomer without a department and the
operator). Sign in as two different people and ask both the same question. The files are in `demo/documents/`;
[demo/README.md](demo/README.md) lists where each one comes from.

> **Running the backend in Docker instead.** `docker compose --profile local-llm up -d` starts Qdrant,
> Ollama, the model download and the backend container together. The container reads `.env` and talks to
> `qdrant` and `ollama` over the Compose network. Use this if you only work on the frontend.

## 4. Environment variables

The backend reads **`.env` in the repository root** (or in `backend/`). Only the Supabase values and
`INHOUSE_MASTER_KEY` are required. Everything else has a default.

### Required

| Variable | What it is for |
|---|---|
| `SUPABASE_URL` | `http://127.0.0.1:54321` for the local stack, or your project URL, `https://<project-ref>.supabase.co`. |
| `SUPABASE_PUBLISHABLE_KEY` | Public ("anon") API key. Used for user sign-in and in tests. |
| `SUPABASE_SECRET_KEY` | Secret ("service role") API key. The backend uses it for all data access. **Never expose it to a client.** |
| `SUPABASE_DB_URL` | Postgres connection string. Only used by `apply-schema` to create the tables. |
| `INHOUSE_MASTER_KEY` | Encrypts users' API keys in the database. Generate it with the command in step 1. If you lose it, stored keys cannot be read. |

### Backend settings with defaults

| Variable | Default | What it is for |
|---|---|---|
| `ENVIRONMENT` | `development` | In `development`, sign-ups are confirmed without email, and custom endpoints may use `http://localhost`. |
| `AUTO_CONFIRM_SIGNUPS` | on in development | Create accounts already confirmed (no email step). Set `false` to use Supabase's email confirmation. |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | Browser origins allowed to call the API (JSON list). |
| `MAX_UPLOAD_BYTES` | `20971520` (20 MB) | Largest accepted upload. |
| `VECTOR_STORE` | `qdrant` | Vector store adapter (`qdrant` or `memory`). |
| `DATA_STORE` | `supabase` | Database adapter (`supabase` or `memory`). |
| `FILE_STORAGE` | `supabase` | File storage adapter (`supabase` or `memory`). |
| `AUTH_PROVIDER` | `supabase` | Auth adapter (`supabase` or `memory`). The `memory` options are for tests: data disappears on restart. |
| `QDRANT_URL` | `http://localhost:6333` | Where Qdrant is. Compose overrides this inside containers. |
| `QDRANT_API_KEY` | empty | Only for a hosted Qdrant that needs a key. |
| `EMBEDDING_PROVIDER` | `ollama` | Embedding backend (`ollama`, `openai` for vLLM on our own machine, or `fake` for tests). |
| `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY` | empty | Only for `EMBEDDING_PROVIDER=openai`: the vLLM embedding server and its key (empty key = `PLATFORM_GPU_API_KEY`). |
| `PLATFORM_GPU_BASE_URL`, `PLATFORM_GPU_MODEL`, `PLATFORM_GPU_API_KEY` | empty | Our own vLLM chat server. When set it is the default model for every chat. |
| `INTERNAL_DATA_DOMAIN` | empty | Alias suffix of per-company Qdrant servers (`tenant.internal` in the prod compose). Operators only. |
| `EMBEDDING_MODEL` | `qwen3-embedding:8b` | Embedding model. Also names the Qdrant collection. |
| `EMBEDDING_DIMENSIONS` | `4096` | Vector size. Must match the model (4096 for `qwen3-embedding:8b`, 768 for `nomic-embed-text`). |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Where Ollama is. Compose overrides this inside containers. |
| `PLATFORM_LOCAL_MODEL` | `llama3.1:8b` | The built-in chat model every user gets. It must be pulled in Ollama. |
| `RETRIEVAL_LIMIT` | `12` | How many chunks chat fetches when a group is too big to send whole. |
| `RETRIEVAL_MAX_CHARS` | `16000` | Budget for document text sent to the model per question. |
| `AUTOPILOT_MODEL` | `local` | Model that writes the chunking agent's test questions and grades answers: `local`, `managed` (only for companies that allow it) or `off`. |
| `AUTOPILOT_QUESTIONS`, `AUTOPILOT_MAX_SECONDS` | `24`, `240` | Test size and time limit per document. |
| `GUARD_MODEL_CHECK` | `off` | A model also checks each question: `off`, `short` or `examples`. `app.cli guard-lab` finds the best one. |
| `ANSWER_SOURCES` | `false` | Number the excerpts, let the model cite `[n]` and send a sources list. |
| `MANAGED_PROVIDER`, `MANAGED_MODEL`, `MANAGED_API_KEY` | empty | Optional platform-provided hosted model. Only offered if all three are set. |
| `MANAGED_CREDITS_PER_1K_TOKENS` | `1.0` | Credits charged per 1,000 tokens for that managed model. Local and user-key models are free. |

> If you change `EMBEDDING_MODEL` or `EMBEDDING_DIMENSIONS`, update `.env`, restart the backend and run
> `cd backend && uv run python -m app.cli reindex`. It queues every indexed or failed document; the running
> backend re-embeds them into a new collection. The old collection stays in Qdrant until you delete it.

### Web app (not read from the root `.env`)

Set these in `frontend/apps/web/.env.local` or in your shell. Both are optional.

| Variable | Default | What it is for |
|---|---|---|
| `BACKEND_URL` | `http://localhost:8000` | Where the Next.js server finds the backend. Server-side only. |
| `COOKIE_SECURE` | on in production builds | Set `false` only to run a production build over plain `http://localhost`. |

### Mobile app

| Variable | Default | What it is for |
|---|---|---|
| `EXPO_PUBLIC_API_URL` | `http://localhost:8000` | Backend address as the device sees it. Android emulator: `http://10.0.2.2:8000`. Real phone: your computer's LAN address. Put it in `frontend/apps/mobile/.env`. |

Because the frontend must never hold data-store credentials, a CI check fails if `supabase`, `qdrant` or
their variable names appear anywhere under `frontend/`.

## 5. Supabase and Qdrant setup

### Supabase (database, auth, storage)

Use **one** of the two options below. The code is the same: only the four `SUPABASE_*` values in `.env` differ.

#### Option A: local (everything stays on your machine)

The Supabase CLI runs Postgres, the REST API, Auth and Storage in Docker. The configuration is in
[`supabase/config.jsonc`](supabase/config.jsonc); services the app does not use are switched off.

```bash
# from the repository root
npx supabase@3.8.0 start            # first run downloads the images
npx supabase@3.8.0 status -o env    # prints the URL and keys
```

The ports (54321-54324) listen on every network interface and the local keys and password are public defaults, so
the firewall is what keeps other devices out. Do not allow Docker through it on a shared network.

Put these in `.env`, then create the tables:

| `.env` | Value from `status -o env` |
|---|---|
| `SUPABASE_URL` | `API_URL` (`http://127.0.0.1:54321`) |
| `SUPABASE_PUBLISHABLE_KEY` | `PUBLISHABLE_KEY` |
| `SUPABASE_SECRET_KEY` | `SECRET_KEY` |
| `SUPABASE_DB_URL` | `DB_URL` |
| `SUPABASE_URL_IN_DOCKER` | `http://host.docker.internal:54321`, only used when the backend runs in Docker Desktop |

```bash
cd backend && uv run python -m app.cli apply-schema
```

- Tables, users and files: http://127.0.0.1:54323 (Studio). Invitation emails are not sent, they land in
  http://127.0.0.1:54324.
- `npx supabase@3.8.0 stop` stops it and **keeps** the data (in Docker volumes). `stop --no-backup` and `db reset`
  **delete** it.
- Back up: `npx supabase@3.8.0 db dump --local --data-only -f backup.sql` (uploaded files are not included).
- For development only. Production still uses a hosted project (`docs/deployment.md`).

#### Option B: hosted project

1. Create a project at supabase.com. Free projects are paused after a period without use.
2. In **Project Settings → API Keys**, copy the project URL, the **publishable** key and the **secret**
   key into `.env`.
3. Press **Connect** and copy the Postgres connection string into `SUPABASE_DB_URL`. Use the **Session
   pooler** string (port 5432). The direct `db.<ref>.supabase.co` host is IPv6-only and fails on many
   networks.
4. Create the tables:

   ```bash
   cd backend && uv run python -m app.cli apply-schema
   ```

   [`backend/app/adapters/supabase/schema.sql`](backend/app/adapters/supabase/schema.sql) is the single
   source of truth for the schema. It is idempotent: edit it and run the command again. There is no
   migration tool. It creates:
   - tables `users`, `organizations`, `memberships`, `groups`, `documents`, `chats`,
     `chat_messages`, `agent_configs`, `usage_records`, `outbox_events`;
   - five SQL functions used for multi-step changes in one transaction (`create_document_with_event`,
     `mark_document_deleting_with_event`, `delete_group_with_events`, `requeue_documents`,
     `claim_outbox_events`);
   - a private storage bucket named `documents`;
   - Row Level Security on every table **with no policies**, so only the backend's secret key can read or
     write data. The publishable key cannot read any table.

You do not need to change Supabase's email settings in development: the backend creates accounts already
confirmed (`AUTO_CONFIRM_SIGNUPS`). For production, turn that off and use Supabase's email confirmation.

### Qdrant (vectors)

```bash
docker compose up -d qdrant        # http://localhost:6333, dashboard at /dashboard
curl localhost:6333/readyz         # "all shards are ready"
```

Data lives in the `qdrant_data` Docker volume. You do not create anything by hand: on startup the backend
creates a collection per company the first time it writes or searches, named
`t_<company id>__<model>__<dimensions>` (for the defaults, `t_…__qwen3_embedding_8b__4096`), with cosine distance.
(The old shared `chunks__<model>__<dimensions>` collection is legacy: see `app.cli migrate-vectors` and `vector-report`.)
A company can have its own Qdrant server instead (admin settings). Each point is one text chunk with a payload of
`owner_id`, `group_id`, `document_id`, `text`, `page` and `metadata` (`filename`, chunk number, and the
section role, number and title). `owner_id` is the **organization** id (for a personal account it equals the
user id). Every search is filtered by it and by folder, and hits from other folders are dropped again before
the model sees them.

The `egress` compose service exists, but the backend does not consume `EGRESS_PROXY_URL` or wire traffic through it
yet. Tenant URL protection today is the in-app SSRF guard in `net_guard`.

### Ollama (local models)

```bash
docker compose --profile local-llm up -d ollama ollama-pull
docker exec inhouse-ollama-1 ollama list           # see which models are installed
docker exec inhouse-ollama-1 ollama pull llama3.2:3b   # optional: a smaller, faster model
```

To use another model, pull it, set `PLATFORM_LOCAL_MODEL` in `.env`, and restart the backend. Docker on a
Mac runs Ollama on the CPU only, so expect a 1 to 2 minute wait for the first answer while a model loads,
and a few seconds afterwards. You can also run Ollama natively on the host (it then uses the GPU): install
it, pull the same models, stop the `ollama` container, and keep `OLLAMA_BASE_URL=http://localhost:11434`.

## 6. How the app works

**Startup.** `backend/app/main.py` builds the *container* (`app/container.py`), which reads the settings,
picks the adapters (Supabase, Qdrant, Ollama), makes sure the Qdrant collection exists, and wires services.
It then starts the **outbox worker** in the background. If the settings are incomplete, the API still
serves `/health` and logs `container not configured`.

**Organizations and access.** Every account is an organization: a workspace of its own, or a company
(created by operators only, `POST /admin/tenants`). Groups are the folders. Two roles: `admin` (set only by operators)
manages all shared folders and does not chat; a `member` reads the folders open to the company or granted to them or
their department, and writes in their own private folders. Every route that touches a folder, document or chat goes
through `AccessService` (`services/access.py`), whose `decide()` is the only rule set: no access gives 404, too low
a level gives 403.

**Sign-in.**
- *Web:* the browser posts to the Next.js route `/api/session/sign-in` (`frontend/apps/web/src/app/api/session`).
  That route calls the backend `/auth/sign-in` and stores the tokens in **HTTP-only cookies**, so page
  scripts never see them.
- *Mobile:* the app calls the backend directly and keeps the tokens in the device's secure storage
  (`frontend/apps/mobile/src/session.ts`, built on `SessionManager` in `frontend/packages/auth`).

**API calls.**
- *Web:* the browser only talks to its own origin. `/api/proxy/api/v1/*`
  (`frontend/apps/web/src/app/api/proxy`) adds the bearer token from the cookie, refreshes it when it
  expires, and forwards the request to FastAPI. It blocks `/auth/*` and path tricks.
- *Mobile:* sends `Authorization: Bearer <token>` straight to FastAPI.
- Both use the same typed client in `frontend/packages/api-client`, **generated from the backend's OpenAPI
  schema**.
- On every request the backend verifies the token (`api/deps.py`) and checks that the data belongs to the
  user.

**Chat.** When you send a message, `POST /api/v1/chats/{id}/messages` (`backend/app/api/v1/chat.py`):

```mermaid
flowchart TD
    A["POST /chats/id/messages"] --> B["Save your message<br/>chat repository"]
    B --> C["Chat graph (workflows/chat.py)"]
    C --> D["1. Input guardrail<br/>length, prompt-injection check"]
    D -->|blocked| Z["Short refusal"]
    D -->|ok| E["2. Resolve model<br/>agents/registry.py"]
    E --> F["3. Retrieve<br/>embed the question, search Qdrant<br/>owner + group filter"]
    F --> G["4. Generate<br/>stream tokens from the model"]
    G --> H["5. Output guardrail"]
    H --> I["Server-sent events to the app<br/>title, token, sources, done"]
    I --> J["Save the answer, its sources<br/>or the error"]
    Z --> I
```

- **Which model:** the model you picked for this message, else the one the chat last used, else the
  built-in local model (`agents/registry.py`). Keys for external models are decrypted only here.
- **Background answer:** the answer is written by `services/chat_runs.py`, not by the HTTP request. The
  message is saved as `generating`, its text is updated about once a second, and a client that comes back
  polls `GET /chats/{id}` until it is `done`. `POST /chats/{id}/stop` stops it and keeps the partial text.
  Only one answer runs per chat (409 otherwise).
- **Which text:** if the whole folder fits in the model's budget, all of it is sent in page order (so
  questions like "summarize this" work). Otherwise the best-matching chunks are sent
  (`select_context` in `workflows/chat.py`), ranked by meaning and by keywords (`rag/rank.py`). A chat over all
  folders works out the readable folders again for every message.
- **Sources:** only the excerpts the answer cites are returned.
- **Errors:** a bad key, revoked key, quota or rate limit is classified in `agents/errors.py` and sent as
  an `error` event with a clear message. It is saved in the chat so it is still there when you reopen it.

**Background work.** Anything that must change several systems (database, files, Qdrant) is recorded as a
row in the `outbox_events` table in the same transaction as the database change. The worker
(`backend/app/workers/outbox.py`) polls that table every 2 seconds, claims events with `FOR UPDATE SKIP
LOCKED`, applies them, and retries failures with backoff (5 attempts). This keeps Postgres and Qdrant
consistent without a message queue.

## 7. Document processing flow

What happens when you upload a file:

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant App as Web or mobile app
    participant API as FastAPI documents.py
    participant Svc as DocumentService
    participant Sto as Supabase Storage
    participant DB as Supabase Postgres
    participant W as Outbox worker
    participant Ol as Ollama embeddings
    participant Q as Qdrant

    U->>App: Drop or pick a file
    App->>API: POST /groups/id/documents (multipart)
    API->>Svc: upload(owner, group, filename, bytes)
    Svc->>Svc: Check group owner, type, size
    Svc->>Sto: Save original file
    Svc->>DB: RPC create_document_with_event
    Note over DB: One transaction writes the documents row<br/>(status uploaded) and an outbox event
    API-->>App: 201 status uploaded
    loop every 2 seconds
        W->>DB: RPC claim_outbox_events
    end
    DB-->>W: document.uploaded event
    W->>DB: status processing
    W->>Sto: Download the file
    W->>W: Extract text per page, split into chunks
    W->>Ol: Embed chunks in batches of 32
    Ol-->>W: Vectors (4096 numbers each)
    W->>Q: Upsert chunks with owner, group, document, page
    W->>DB: status indexed (or failed with a reason)
    App->>API: Poll the document list
    API-->>App: status indexed, shown as Ready
```

| Step | What happens | Code |
|---|---|---|
| 1. Request | Accepts the multipart upload and reads at most the size limit. Decodes the file name (the mobile app percent-encodes it). | [`backend/app/api/v1/documents.py`](backend/app/api/v1/documents.py) |
| 2. Validate and store | Checks the group belongs to you, the file type (`.pdf`, `.docx`, `.csv`, `.txt`, `.md`), that it is not empty or too large. Saves the file at `<owner>/<group>/<document>/original.<ext>`. | [`services/documents.py`](backend/app/services/documents.py), [`adapters/supabase/storage.py`](backend/app/adapters/supabase/storage.py) |
| 3. Record and queue | One SQL function inserts the document row and the outbox event atomically. The response returns right away with status `uploaded`. | [`adapters/supabase/repositories.py`](backend/app/adapters/supabase/repositories.py), `create_document_with_event` in [`schema.sql`](backend/app/adapters/supabase/schema.sql) |
| 4. Pick up | The worker claims due events and leases them for 5 minutes so two backend instances never take the same one. The worker is started in `main.py`. | [`workers/outbox.py`](backend/app/workers/outbox.py), `claim_outbox_events` in `schema.sql` |
| 5. Parse | Reads the text page by page. PDFs use `pypdf`. Files with no text (scans) fail with a clear message. | [`rag/parse.py`](backend/app/rag/parse.py) |
| 5b. Structure | For multi-page documents the local model reads the pages in groups and labels each as cover, section opener, table of contents or content, with a section number and title. These go into every chunk's metadata and the chat shows excerpts under section headers. About 40 s per 6 pages on CPU; a failed group only loses its structure. | [`rag/structure.py`](backend/app/rag/structure.py) |
| 6. Chunk | Picks a recipe from the file's structure: one piece per table row, by heading, by page, or running text. Every piece says which document and heading it belongs to. | [`rag/recipes.py`](backend/app/rag/recipes.py), [`rag/autopilot.py`](backend/app/rag/autopilot.py) |
| 7. Embed | Turns the chunks into vectors with the embedding model (`qwen3-embedding:8b` through Ollama), 32 at a time. | [`rag/ingest.py`](backend/app/rag/ingest.py), [`adapters/agents/embeddings.py`](backend/app/adapters/agents/embeddings.py) |
| 8. Store vectors | Upserts each chunk into Qdrant with a stable ID (so a retry overwrites instead of duplicating), plus owner, group, document, page and file name. | [`adapters/qdrant/vector_store.py`](backend/app/adapters/qdrant/vector_store.py) |
| 9. Finish | Sets the document to `indexed`. If you deleted it meanwhile, the new vectors are removed again. Unreadable files become `failed` with a reason. Temporary errors retry with backoff (5 attempts), then fail. | `document_uploaded_handler` in [`workers/outbox.py`](backend/app/workers/outbox.py) |

After that a second event, `document.tune`, starts the **chunking agent** in a worker loop of its own, so uploads never
wait for it. The file can already be used. The agent writes questions whose answers are word for word in the document
(single facts, and whole rules or lists), throws away those with a second right answer elsewhere in the document,
searches with the rest as the chat does, looks at what was missed and why, and tries other recipes. A new recipe replaces the
old one only when it wins clearly, also on questions kept aside. The result is one of three: *improved*, *kept* (nothing tried was clearly
better) or *rule* (not tested, with the reason).

Deleting a document or group follows the same pattern: the API marks it `deleting` and queues an event, and
the worker removes the Qdrant points, the stored file and finally the database row
(`document_deleting_handler`).

## 8. Codebase structure

```text
inhouse/
├── README.md                  this file
├── CLAUDE.md                  conventions and rules for contributors and AI assistants
├── docker-compose.yml         Qdrant, Ollama (profile local-llm), model download, backend image
├── .env.example               copy to .env
├── .github/workflows/ci.yml   lint, types, tests, import rules, "no data access in frontend" check
├── scripts/                   check-no-frontend-data-access.sh
├── backend/
│   ├── pyproject.toml         dependencies, ruff, mypy, pytest, import-linter rules
│   ├── Dockerfile
│   ├── app/
│   │   ├── main.py            FastAPI app, starts the container and the outbox worker
│   │   ├── container.py       wiring: picks adapters from settings, builds services
│   │   ├── cli.py             `apply-schema`, `export-openapi` and `reindex`
│   │   ├── api/               HTTP layer: deps.py (auth), errors.py, v1/ routers
│   │   ├── services/          business logic: documents, agents, credits, access, background chat runs
│   │   ├── workflows/         chat.py: the LangGraph chat graph
│   │   ├── rag/               parse, structure, chunk, ingest (document processing), retrieval
│   │   ├── agents/            model registry, error classification, credit policy, usage
│   │   ├── guardrails/        input and output checks
│   │   ├── workers/           outbox.py: background worker and its handlers
│   │   ├── ports/             interfaces only (repositories, vector store, files, auth, agents)
│   │   ├── adapters/          implementations of the ports
│   │   │   ├── supabase/      repositories, auth, storage, schema.sql
│   │   │   ├── qdrant/        vector store
│   │   │   ├── agents/        LangChain models and embeddings (Ollama, Claude, OpenAI, Gemini, Grok...)
│   │   │   └── memory/        in-memory fakes used by unit tests
│   │   ├── domain/models.py   plain data models shared by all layers
│   │   └── core/              settings, API-key encryption, log redaction, health probes
│   └── tests/                 unit/ (fast, no services) and integration/ (real Supabase + Qdrant)
└── frontend/                  pnpm workspace
    ├── DESIGN_NOTES.md        colours, type and layout rules
    ├── apps/
    │   ├── web/               Next.js: src/app (library, chat, agents, team pages and API routes), src/components, src/server
    │   └── mobile/            Expo: App.tsx, src/screens, src/components, src/session.ts
    └── packages/
        ├── api-client/        typed API client generated from OpenAPI, chat streaming, provider list
        ├── store/             Redux store shared by both apps
        ├── auth/              session handling: web cookies, mobile SessionManager
        └── ui-tokens/         shared colours, fonts, spacing (also generates the Tailwind theme)
```

How the layers fit together: a request enters `api/` → calls a `service` or the chat `workflow` → which
use `ports` → implemented by `adapters` → chosen in `container.py`. Business code never imports Supabase,
Qdrant or a model SDK directly. That rule is checked by `uv run lint-imports`.

**Common changes**

- *Add a database table or column:* edit `schema.sql` (keep it idempotent), add it to the matching
  repository in `ports/repositories.py`, `adapters/supabase/repositories.py` and
  `adapters/memory/repositories.py`, then run `apply-schema`.
- *Change an API endpoint:* edit the router in `api/v1/`, then regenerate the client:

  ```bash
  cd backend && uv run python -m app.cli export-openapi > ../frontend/packages/api-client/openapi.json
  cd ../frontend && pnpm --filter @inhouse/api-client generate
  ```

  CI fails if the committed client is out of date.
- *Add a model provider:* add its name to `BYOK_PROVIDERS` in `domain/models.py` and a case in
  `adapters/agents/models.py`.
- *Change colours or fonts:* edit `packages/ui-tokens/src/index.ts`, then
  `pnpm --filter @inhouse/ui-tokens build:css`.

## 9. Tests and checks

```bash
# Backend (from backend/)
uv run ruff check . && uv run ruff format --check .
uv run mypy                    # strict types
uv run lint-imports            # only adapters may import vendor SDKs
uv run pytest                  # unit tests: no Supabase, Qdrant or Ollama needed
uv run pytest -m integration   # needs .env filled in and Qdrant running; creates and deletes test users

# Frontend (from frontend/)
pnpm lint && pnpm typecheck
pnpm --filter @inhouse/auth test
pnpm --filter @inhouse/api-client test

# From the repository root
bash scripts/check-no-frontend-data-access.sh
```

## 10. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `failed to resolve host 'db.<ref>.supabase.co'` | Your network has no IPv6. Use the **Session pooler** connection string for `SUPABASE_DB_URL`. |
| Backend log says `container not configured` | A required variable is missing in `.env` (usually the Supabase keys). `/health` still works and shows what is down. |
| Document stays on **Queued** or **Indexing** | The worker needs Ollama for embeddings. Check `docker compose ps`, that `qwen3-embedding:8b` is pulled, and the backend log. It retries 5 times, then shows **Failed**. |
| **Failed: No text was found** | The PDF is a scan (images). OCR is not supported yet. |
| First chat answer takes 1 to 2 minutes | Ollama is loading the model on the CPU. Later answers are fast. |
| Ollama crashes or Docker kills it | Not enough Docker memory for the model. Raise it in Docker Desktop or use a smaller `PLATFORM_LOCAL_MODEL`. |
| Qdrant connection refused | Run `docker compose up -d qdrant`. |
| Web sign-in does nothing in a production build | Cookies are `Secure`. Over plain http, start with `COOKIE_SECURE=false`. |
| `pnpm` errors about Corepack | Install pnpm 9 directly (`npm install -g pnpm@9`) instead of using Corepack. |
| Mobile app shows odd errors after a code change | Expo hot reload can re-run modules. Reload the app (shake menu → Reload). |
| Mobile app cannot reach the backend | Set `EXPO_PUBLIC_API_URL` (see section 4). Android emulators use `10.0.2.2`. |

## 11. Known limitations

- Scanned PDFs, tables inside PDFs, Excel and PowerPoint files are not supported (no OCR).
- Answer quality depends on the model. The default local model (`llama3.1:8b`) is weaker than hosted ones on
  long summaries; your own provider key helps. On a Mac, Docker runs Ollama on the CPU, so answers are slow.
- Keywords rank the best 200 pieces of the vector search again; there is no keyword index in Qdrant yet. In a folder with
  many more pieces, a rare word may not be among those 200.
- Changing the embedding model needs `app.cli reindex`; the old Qdrant collection is not deleted automatically.
- Stopping a chat answer only reaches the backend instance that started it.
- Deleting a *user account* does not yet remove that user's vectors, files and rows. Deleting documents and
  groups does.
- Production sign-up should use email confirmation (`AUTO_CONFIRM_SIGNUPS=false`), which is not set up here.
- Members can only be added if their account already exists (no invitations by email).
- There are no online payments: companies pay offline and an operator records the payment (see "Billing (manual)" in CLAUDE.md). Flashcards/quizzes are out of scope so far. Credits are only recorded for the
  optional managed model.

## 12. Deployment

One machine: caddy, web, api, worker, platform Qdrant and the model runtime (vLLM on GPU, Ollama on CPU) on a network
without internet, plus one Qdrant server per company. Add a company in the operator console (`/admin/tenants/new`).
Runtime choice, env and secrets, first-deployment steps and security notes are in [docs/deployment.md](docs/deployment.md).
