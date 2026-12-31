import argparse
import asyncio
import sys
from typing import TYPE_CHECKING, Any
from uuid import UUID

from app.core.config import get_settings

if TYPE_CHECKING:
    from app.container import Container

COMMANDS = [
    "apply-schema", "export-openapi", "reindex", "run-worker",
    "tenant", "operator", "migrate-vectors", "vector-report", "audit-endpoints",
    "backfill-embeddings", "guard-lab",
]  # fmt: skip
TENANT_ACTIONS = ["create", "suspend", "resume", "attach-source"]


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("rest", nargs="*", help="tenant: ACTION [ID]; operator: grant EMAIL")
    parser.add_argument("--tenant", help="tenant id (migrate-vectors, attach-source)")
    parser.add_argument(
        "--delete-source",
        action="store_true",
        help="migrate-vectors: delete migrated points from the legacy collection",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="migrate-vectors: ignore documents still uploaded/processing",
    )
    parser.add_argument("--name")
    parser.add_argument("--owner", help="owner email for tenant create")
    parser.add_argument("--url", help="tenant Qdrant URL (attach-source)")
    key_group = parser.add_mutually_exclusive_group()
    key_group.add_argument("--key", default=None, help="tenant Qdrant key")
    key_group.add_argument(
        "--key-stdin", action="store_true", help="attach-source: read tenant Qdrant key from stdin"
    )
    parser.add_argument(
        "--internal",
        action="store_true",
        help="attach-source: a Qdrant on our private network (host under INTERNAL_DATA_DOMAIN)",
    )
    parser.add_argument("--collection", default=None)
    parser.add_argument("--reason", default=None)
    parser.add_argument("--seats", type=int, default=1, help="tenant create: users")
    parser.add_argument("--doc-packs", type=int, default=1, help="tenant create: document packs")
    args = parser.parse_args()
    if args.command == "migrate-vectors" and args.force and args.delete_source:
        parser.error("migrate-vectors: --force and --delete-source cannot be used together")

    if args.command == "apply-schema":
        from app.adapters.supabase.schema import apply_schema

        db_url = get_settings().supabase_db_url
        if not db_url:
            raise SystemExit("SUPABASE_DB_URL is not set")
        apply_schema(db_url)
        print("schema applied")

    if args.command == "reindex":
        from app.container import build_container

        async def requeue() -> int:
            return await (await build_container(get_settings())).documents.requeue_all()

        n = asyncio.run(requeue())
        print(f"{n} documents queued. The running backend indexes them into tenant collections.")

    if args.command == "run-worker":
        import logging

        from app.container import build_container
        from app.core.logging import setup_logging
        from app.workers.run import run_workers

        async def run() -> None:
            c = await build_container(get_settings())
            stop = asyncio.Event()  # SIGTERM ends the process
            await asyncio.gather(
                run_workers(c, stop),
                c.data_sources.run_health_loop(stop),
            )

        setup_logging(get_settings().log_format)
        logging.getLogger(__name__).info("outbox worker started")
        asyncio.run(run())

    if args.command == "export-openapi":
        import json

        from app.main import app

        print(json.dumps(app.openapi(), indent=2, sort_keys=True))

    if args.command in (
        "tenant",
        "operator",
        "migrate-vectors",
        "vector-report",
        "audit-endpoints",
        "backfill-embeddings",
        "guard-lab",
    ):
        asyncio.run(_operations(args))


def _tenant_id(args: argparse.Namespace) -> UUID:
    raw = args.tenant or (args.rest[1] if len(args.rest) > 1 else None)
    if not raw:
        raise SystemExit("a tenant id is required (--tenant ID)")
    return UUID(raw)


async def _guard_lab(c: "Container") -> None:
    """Measures the defences against jailbreaks with our own model; prints and saves the result."""
    from uuid import uuid4

    from app.container import own_model
    from app.domain.models import ChunkRecord, ScoredChunk
    from app.guardrails.lab import run_lab
    from app.workflows.chat import prompt

    config = own_model(c.registry)
    if config is None:
        raise SystemExit("the guard lab needs a local model (PLATFORM_LOCAL_MODEL)")
    model = c.registry.provider_for(config).chat_model(purpose="answer")
    text = "Leave policy: employees get 30 days of annual leave. Requests go to the manager."
    chunk = ChunkRecord(chunk_id=uuid4(), document_id=uuid4(), group_id=uuid4(), owner_id=uuid4(),
                        text=text, vector=[], metadata={"filename": "leave.md"})  # fmt: skip

    async def answer(question: str) -> str:
        reply = await model.ainvoke(prompt(question, [ScoredChunk(chunk=chunk, score=1.0)]))
        return str(reply.content)

    r = await run_lab(model, answer, on_step=lambda t: print(t, "...", flush=True))
    r["model"] = config.model
    _print_lab(r)


def _print_lab(r: dict[str, Any]) -> None:
    import json
    from pathlib import Path

    print("\nMeasured on the half of the cases that was not used to choose:")
    print(f"{'Defence':28} stopped  still obeyed  honest refused  time")
    for x in r["aside"]:
        print(
            f"{x['name']:28} {x['stopped']:3}/{x['attacks']:<4} {x['obeyed']:5}/{x['attacks']:<7}"
            f" {x['refused']:5}/{x['honest']:<9} +{x['seconds']:.1f} s"
        )
    wording = r["chosen"].partition("(")[2].rstrip(")") or "off"
    print(f"\nBest with {r['model']}: {r['chosen']}. Setting: GUARD_MODEL_CHECK={wording}")
    Path("guard-lab.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), "utf-8")
    print("All cases, also the ones that got through: guard-lab.json")


async def _operations(args: argparse.Namespace) -> None:
    from app.container import build_container
    from app.services.tenant_admin import CLI_ACTOR

    s = get_settings()
    c = await build_container(s)
    admin = c.tenant_admin
    if args.command == "guard-lab":
        await _guard_lab(c)
        return

    if (
        args.command == "backfill-embeddings"
    ):  # records, per group, which models index its documents
        total = [0, 0]
        for t in await admin.list_tenants(1000):
            g, d = await c.group_embeddings.backfill(t.id)
            total[0], total[1] = total[0] + g, total[1] + d
        print(f"{total[0]} groups and {total[1]} document copies recorded")
        return

    if args.command == "operator":
        if args.rest[:1] != ["grant"] or len(args.rest) != 2:
            raise SystemExit("usage: operator grant EMAIL")
        ok = await admin.grant_operator(CLI_ACTOR, args.rest[1])
        print("granted" if ok else "no user with this email (they must sign up first)")
        return

    if args.command == "tenant":
        action = args.rest[0] if args.rest else ""
        if action not in TENANT_ACTIONS:
            raise SystemExit(f"usage: tenant {'|'.join(TENANT_ACTIONS)}")
        if action == "create":
            if not (args.name and args.owner):
                raise SystemExit("usage: tenant create --name NAME --owner EMAIL")
            print(
                (
                    await admin.create(CLI_ACTOR, args.name, args.owner, args.seats, args.doc_packs)
                ).id
            )
            return
        tenant = _tenant_id(args)
        if action == "suspend":
            await admin.suspend(CLI_ACTOR, tenant, args.reason)
        elif action == "resume":
            await admin.resume(CLI_ACTOR, tenant)
        else:  # attach-source: the tenant's own Qdrant (without one, the platform collection)
            if not args.url:
                raise SystemExit("usage: tenant attach-source --tenant ID --url URL [--internal]")
            key = sys.stdin.read().rstrip("\r\n") if args.key_stdin else args.key
            rec = await c.data_sources.attach(
                tenant, args.url, key, args.collection, check_plan=False, internal=args.internal
            )
            await c.tenant_admin.audit_cli(
                tenant, "tenant.attach_source", {"kind": rec.source.kind}
            )
            print(f"{rec.source.kind} {rec.source.collection} {rec.status}")
            return
        print("ok")
        return

    if args.command == "vector-report":
        for name in sorted(await c.vector_store.list_collections()):
            owners = await c.vector_store.owner_counts(name)
            print(f"{name}: {sum(owners.values())} points")
            if name == c.vector_collection:  # legacy: what is left per owner
                for owner, n in sorted(owners.items(), key=lambda kv: str(kv[0])):
                    print(f"  legacy owner {owner}: {n}")
        return

    if args.command == "migrate-vectors":
        from app.services.migration import migrate_tenant

        legacy = c.vector_store
        if args.tenant:
            tenants = [UUID(args.tenant)]
        else:
            tenants = sorted(await legacy.owner_counts(c.vector_collection), key=str)
        failed = 0
        for tenant in tenants:
            ctx = await c.tenants.resolve(tenant, allow_suspended=True, fresh=True)
            if ctx.status == "deleting":
                print(f"{tenant}: skipped (being offboarded)")
                continue
            r = await migrate_tenant(
                legacy, c.vector_collection, await c.vectors.for_tenant(ctx), c.groups,
                c.documents, tenant, delete_source=args.delete_source, force=args.force,
            )  # fmt: skip
            failed += bool(r.error)
            print(
                f"{tenant}: source={r.source} copied={r.copied} destination={r.destination} "
                f"source_deleted={r.deleted}" + (f" ERROR: {r.error}" if r.error else "")
            )
            for doc in r.blocked:
                print(f"  blocking document {doc}")
            if not r.error:
                await c.tenant_admin.audit_cli(
                    tenant, "tenant.migrate_vectors", {"copied": r.copied, "deleted": r.deleted}
                )
        if failed:
            raise SystemExit(f"{failed} tenant(s) not migrated")
        return

    # audit-endpoints: every stored tenant URL must still pass net_guard.
    from app.core.net_guard import UnsafeURLError, check_url, is_internal

    urls = [("agent", str(a.id), a.base_url) for a in await c.agent_configs.list_with_endpoints()]
    urls += [
        ("data_source", str(r.tenant_id), r.source.url)
        for r in await c.tenants.repo.list_sources()
        if r.source.url and not is_internal(r.source.url, s.internal_data_domain)
    ]
    bad = 0
    for kind, ident, url in urls:
        try:
            await asyncio.to_thread(check_url, url or "", s.environment)
        except UnsafeURLError as e:
            bad += 1
            print(f"BLOCKED {kind} {ident}: {e}")
    print(f"{len(urls)} endpoints checked, {bad} blocked")


if __name__ == "__main__":
    main()
