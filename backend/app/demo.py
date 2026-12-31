"""A complete demo company on this computer: `uv run python -m app.demo`.

Nothing outside is used or changed: the database, files and search index live in this process, and
the models run in the local Ollama. The state is kept in `backend/.demo/`, so a restart continues
where the last one stopped; `--fresh` starts over. The seed goes through the public API, the way an
operator and a company admin would do it.

Then start the web app (`cd frontend/apps/web && pnpm dev`) and open http://localhost:3000.
"""

import argparse
import asyncio
import logging
import os
import pickle
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import uvicorn

DOCUMENTS = Path(__file__).parents[2] / "demo" / "documents"
STATE = Path(__file__).parents[1] / ".demo" / "state.pickle"
PASSWORD = "demo-1234"
COMPANY = "FinSolve"
OPERATOR = "operator@inhouse.demo"
ADMIN = "admin@finsolve.demo"
PEOPLE = {  # person -> department
    "finance@finsolve.demo": "Finance",
    "hr@finsolve.demo": "HR",
    "engineer@finsolve.demo": "Engineering",
    "marketing@finsolve.demo": "Marketing",
    "newcomer@finsolve.demo": None,
}
# Folder -> who may read it: a list of departments and people, or the whole company.
FOLDERS: dict[str, list[str] | None] = {
    "Employee handbook": None,
    "Laws and benefits": None,
    "Finance": ["Finance"],
    "HR": ["HR"],
    "Engineering": ["Engineering"],
    "IT security": ["Engineering"],
    "Marketing": ["Marketing", "finance@finsolve.demo"],  # a department and one more person
}
PRIVATE_NOTE = """# Notes for my salary talk

## What I want
I will ask for a raise of 12 percent and two days of remote work per week.

## My arguments
I closed the third quarter two days early and trained both new colleagues.
"""


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.demo")
    p.add_argument("--ollama", default="http://localhost:11434", help="the local model server")
    p.add_argument("--model", default="qwen3:4b-instruct", help="answers, tests and grades")
    p.add_argument("--embedding", default="qwen3-embedding:0.6b", help="search model")
    p.add_argument("--dimensions", type=int, default=1024, help="size of the search model")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--fresh", action="store_true", help="forget the last demo and start over")
    args = p.parse_args()
    _check_models(args.ollama, [args.model, args.embedding])
    # Before the app is imported, and stronger than .env: a demo never touches a real database
    # and never calls a hosted model.
    os.environ |= {
        "ENVIRONMENT": "development", "RUN_WORKER": "true", "ALLOW_SIGNUP": "true",
        "DATA_STORE": "memory", "VECTOR_STORE": "memory", "FILE_STORAGE": "memory",
        "AUTH_PROVIDER": "memory", "OLLAMA_BASE_URL": args.ollama,
        "PLATFORM_LOCAL_MODEL": args.model, "PLATFORM_LOCAL_EXTRA_MODELS": "",
        "PLATFORM_GPU_BASE_URL": "", "PLATFORM_GPU_MODEL": "",
        "MANAGED_PROVIDER": "", "MANAGED_MODEL": "", "MANAGED_API_KEY": "",
        "EMBEDDING_PROVIDER": "ollama", "EMBEDDING_MODEL": args.embedding,
        "EMBEDDING_DIMENSIONS": str(args.dimensions), "EMBEDDING_CATALOG": "",
        "AUTOPILOT_MODEL": "local", "GUARD_MODEL_CHECK": "examples",
        "ANSWER_SOURCES": "true", "INTERNAL_DATA_DOMAIN": "",
    }  # fmt: skip
    if args.fresh:
        STATE.unlink(missing_ok=True)
    asyncio.run(run(args.port))


def _check_models(url: str, wanted: list[str]) -> None:
    try:
        found = {m["name"] for m in httpx.get(f"{url}/api/tags", timeout=10).json()["models"]}
    except (httpx.HTTPError, ValueError, KeyError):
        sys.exit(f"No Ollama at {url}. Start it, or give its address with --ollama.")
    missing = [m for m in wanted if m not in found and f"{m}:latest" not in found]
    if missing:
        sys.exit("Missing models. Run: " + " && ".join(f"ollama pull {m}" for m in missing))


async def run(port: int) -> None:
    from app.main import app

    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per model call otherwise
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    serving = asyncio.create_task(server.serve())
    while not server.started:
        if serving.done():
            sys.exit(f"The server did not start. Is port {port} in use?")
        await asyncio.sleep(0.1)
    c = app.state.container
    if c is None:
        sys.exit("The server is not configured, see the messages above.")
    if STATE.exists():
        _load(c)
        print("Continuing the last demo (start over with --fresh).")
    else:
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}/api/v1", timeout=120
        ) as http:
            await seed(c, http)
        _save(c)
    print(_welcome(port), flush=True)
    while not serving.done():
        await asyncio.wait([serving], timeout=60)
        _save(c)


async def seed(c: Any, http: httpx.AsyncClient) -> None:
    async def call(who: str, method: str, path: str, **kwargs: Any) -> Any:
        r = await http.request(
            method, path, headers={"Authorization": f"Bearer {tokens[who]}"}, **kwargs
        )
        if r.is_error:
            raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:300]}")
        return r.json() if r.content else None

    tokens: dict[str, str] = {}
    ids: dict[str, str] = {}
    for email in (OPERATOR, ADMIN, *PEOPLE):
        r = await http.post("/auth/sign-up", json={"email": email, "password": PASSWORD})
        tokens[email] = r.raise_for_status().json()["access_token"]
        ids[email] = (await call(email, "GET", "/me"))["id"]
    await c.tenant_admin.grant_operator(UUID(int=0), OPERATOR)

    # The operator creates the company and records its first monthly payment.
    company = {"name": COMPANY, "owner_email": ADMIN, "seats": 10, "doc_packs": 5,
               "member_emails": list(PEOPLE)}  # fmt: skip
    org = (await call(OPERATOR, "POST", "/admin/tenants", json=company))["id"]
    now = datetime.now(UTC)
    payment = {"amount_cents": 17500, "receipt_no": "DEMO-001", "period_start": now.isoformat(),
               "period_end": (now + timedelta(days=30)).isoformat()}  # fmt: skip
    await call(OPERATOR, "POST", f"/admin/tenants/{org}/payments", json=payment)

    # The company admin sets up departments, folders, access and documents.
    for name in sorted({d for d in PEOPLE.values() if d}):
        made = await call(ADMIN, "POST", f"/orgs/{org}/departments", json={"name": name})
        ids[name] = made["id"]
        members = [ids[email] for email, d in PEOPLE.items() if d == name]
        await call(ADMIN, "PATCH", f"/orgs/{org}/departments/{made['id']}",
                   json={"member_ids": members})  # fmt: skip
    for name, readers in FOLDERS.items():
        folder = (await call(ADMIN, "POST", "/groups", json={"name": name}))["id"]
        access = {
            "visibility": "company" if readers is None else "restricted",
            "department_ids": [ids[r] for r in readers or [] if "@" not in r],
            "user_ids": [ids[r] for r in readers or [] if "@" in r],
        }
        await call(ADMIN, "PUT", f"/orgs/{org}/folder-access/{folder}", json=access)
        for path in sorted((DOCUMENTS / name).iterdir()):
            file = {"file": (path.name, path.read_bytes())}
            await call(ADMIN, "POST", f"/groups/{folder}/documents", files=file)

    # One person adds a document of their own. Not even the admin can see it.
    person = next(iter(PEOPLE))
    mine = (await call(person, "POST", "/groups", json={"name": "My notes"}))["id"]
    note = {"file": ("salary_talk.md", PRIVATE_NOTE.encode())}
    await call(person, "POST", f"/groups/{mine}/documents", files=note)


def _stores(c: Any) -> dict[str, Any]:
    """The objects that hold the memory adapters' data."""
    return {
        "db": c.users.db, "vectors": c.vector_store, "files": c.file_storage, "auth": c.auth,
        "audit": c.audit, "subs": c.billing.subs, "payments": c.billing.ledger._payments,
        "tenants": c.tenants._repo,
    }  # fmt: skip


def _save(c: Any) -> None:
    state: dict[str, Any] = {name: dict(vars(store)) for name, store in _stores(c).items()}
    state["operators"] = set(c.tenant_admin._operators.operators)
    STATE.parent.mkdir(exist_ok=True)
    part = STATE.with_suffix(".part")
    part.write_bytes(pickle.dumps(state))
    part.replace(STATE)


def _load(c: Any) -> None:
    state = pickle.loads(STATE.read_bytes())  # written by _save on this computer
    c.tenant_admin._operators.operators |= state.pop("operators")
    for name, store in _stores(c).items():
        vars(store).update(state[name])


def _welcome(port: int) -> str:
    people = "\n".join(f"  {e:26} {d or 'no department'}" for e, d in PEOPLE.items())
    return f"""
The demo company {COMPANY} is running (API on port {port}, {time.strftime("%H:%M")}).
Web app: cd frontend/apps/web && pnpm dev, then open http://localhost:3000

Password for everyone: {PASSWORD}
  {ADMIN:26} sets up folders, documents and access; does not chat
{people}
  {OPERATOR:26} creates companies and records payments

Documents are being indexed now; after that the chunking agent tests them one by one.
Watch it in the library: open a document's "pieces" line. Stop with Ctrl+C.
"""


if __name__ == "__main__":
    main()
