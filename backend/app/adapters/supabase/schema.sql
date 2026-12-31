-- inhouse schema. Idempotent: safe to run repeatedly (python -m app.cli apply-schema,
-- or paste into the Supabase SQL editor). Only the backend (service role) may touch these
-- tables: RLS is enabled everywhere with NO policies, and anon/authenticated are revoked.

create table if not exists users (
    id          uuid primary key,          -- equals the Supabase Auth user id
    email       text not null,
    created_at  timestamptz not null default now()
);

-- A personal account is an organization of one whose id equals the user id.
create table if not exists organizations (
    id          uuid primary key default gen_random_uuid(),
    name        text not null,
    kind        text not null check (kind in ('personal','company')),
    created_at  timestamptz not null default now()
);
create table if not exists memberships (
    org_id      uuid not null references organizations(id) on delete cascade,
    user_id     uuid not null references users(id) on delete cascade,
    role        text not null check (role in ('admin','member')),
    created_at  timestamptz not null default now(),
    primary key (org_id, user_id)
);
create index if not exists memberships_user_idx on memberships(user_id);
insert into organizations(id, name, kind) select id, email, 'personal' from users
    on conflict (id) do nothing;
insert into memberships(org_id, user_id, role) select id, id, 'admin' from users
    on conflict (org_id, user_id) do nothing;

-- Two roles only (admin, member): fold the old 'owner' into 'admin' and swap the CHECK safely.
do $$ declare c text; begin
    for c in select conname from pg_constraint
             where conrelid = 'memberships'::regclass and contype = 'c'
               and pg_get_constraintdef(oid) ilike '%role%' and conname <> 'memberships_role_admin_member'
    loop
        execute format('alter table memberships drop constraint %I', c);
    end loop;
    update memberships set role = 'admin' where role = 'owner';
    if not exists (select 1 from pg_constraint where conname = 'memberships_role_admin_member') then
        alter table memberships add constraint memberships_role_admin_member
            check (role in ('admin','member'));
    end if;
end $$;

-- groups are folders. owner_id is the tenant: the organization id.
create table if not exists groups (
    id          uuid primary key default gen_random_uuid(),
    owner_id    uuid not null,
    name        text not null,
    description text not null default '',
    created_at  timestamptz not null default now()
);
alter table groups add column if not exists agent_config_id uuid;
-- Embedding model keys this group is indexed and searched with (null = the company's default).
alter table groups add column if not exists embedding_models text[];
create index if not exists groups_owner_idx on groups(owner_id);

-- owner_id used to reference users(id); it now references organizations(id).
alter table groups drop constraint if exists groups_owner_id_fkey;
do $$ begin
    if not exists (select 1 from pg_constraint where conname = 'groups_org_fk') then
        alter table groups add constraint groups_org_fk
            foreign key (owner_id) references organizations(id) on delete cascade;
    end if;
end $$;

-- group_id has no foreign key on purpose: deleting a group must not silently drop document rows
-- before their Qdrant points and files are removed (see delete_group_with_events).
create table if not exists documents (
    id           uuid primary key default gen_random_uuid(),
    owner_id     uuid not null,                -- the organization id (same as groups.owner_id)
    group_id     uuid not null,
    filename     text not null,
    content_type text not null,
    size_bytes   bigint not null,
    storage_path text not null,
    status       text not null default 'uploaded'
        check (status in ('uploaded','processing','indexed','failed','deleting','deleted')),
    error        text,
    created_at   timestamptz not null default now()
);
create index if not exists documents_owner_group_idx on documents(owner_id, group_id);
alter table documents drop constraint if exists documents_owner_id_fkey;
do $$ begin
    if not exists (select 1 from pg_constraint where conname = 'documents_org_fk') then
        alter table documents add constraint documents_org_fk
            foreign key (owner_id) references organizations(id) on delete cascade;
    end if;
end $$;

create table if not exists agent_configs (
    id                uuid primary key default gen_random_uuid(),
    owner_user_id     uuid references users(id) on delete cascade,  -- null = platform agent
    kind              text not null check (kind in ('local','managed','byok','custom_endpoint')),
    provider          text not null,
    model             text not null,
    base_url          text,
    encrypted_api_key text,                                         -- base64 ciphertext
    key_last4         text,
    params            jsonb not null default '{}'::jsonb,
    is_default        boolean not null default false,
    created_at        timestamptz not null default now(),
    last_verified_at  timestamptz
);
create index if not exists agent_configs_owner_idx on agent_configs(owner_user_id);
-- Set: the agent (and its key, used server-side only) is shared with every member of the organization.
alter table agent_configs add column if not exists org_id uuid references organizations(id) on delete cascade;
create index if not exists agent_configs_org_idx on agent_configs(org_id);

-- A company's own embedding models (provider key encrypted, used server-side only).
create table if not exists embedding_models (
    id                uuid primary key default gen_random_uuid(),
    org_id            uuid not null references organizations(id) on delete cascade,
    provider          text not null check (provider in ('openai','google','custom')),
    model             text not null,
    dimensions        int not null,
    base_url          text,
    encrypted_api_key text,                                         -- base64 ciphertext
    key_last4         text,
    created_at        timestamptz not null default now(),
    unique (org_id, model, dimensions)
);
create index if not exists embedding_models_org_idx on embedding_models(org_id);
-- "{slug}__{dims}", computed by the backend; one per company.
alter table embedding_models add column if not exists key text;
create unique index if not exists embedding_models_org_key_idx on embedding_models(org_id, key);
alter table embedding_models enable row level security;
revoke all on embedding_models from anon, authenticated;

create table if not exists usage_records (
    id              uuid primary key default gen_random_uuid(),
    user_id         uuid not null references users(id) on delete cascade,
    agent_config_id uuid,
    task            text not null,
    input_tokens    integer not null default 0,
    output_tokens   integer not null default 0,
    credits         double precision not null default 0,
    created_at      timestamptz not null default now()
);
create index if not exists usage_records_user_idx on usage_records(user_id);

create table if not exists outbox_events (
    id           uuid primary key default gen_random_uuid(),
    type         text not null,
    payload      jsonb not null default '{}'::jsonb,
    attempts     integer not null default 0,
    available_at timestamptz not null default now(),
    processed_at timestamptz,
    last_error   text,
    created_at   timestamptz not null default now()
);
create index if not exists outbox_due_idx on outbox_events(available_at) where processed_at is null;

create table if not exists chats (
    id              uuid primary key default gen_random_uuid(),
    owner_id        uuid not null references users(id) on delete cascade,
    group_id        uuid not null references groups(id) on delete cascade,
    title           text not null default 'New chat',
    agent_config_id uuid,
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now()
);
create index if not exists chats_owner_group_idx on chats(owner_id, group_id, updated_at desc);

create table if not exists chat_messages (
    id         uuid primary key default gen_random_uuid(),
    chat_id    uuid not null references chats(id) on delete cascade,
    owner_id   uuid not null references users(id) on delete cascade,
    role       text not null check (role in ('user','assistant')),
    content    text not null default '',
    sources    jsonb not null default '[]'::jsonb,
    error      text,
    created_at timestamptz not null default now()
);
create index if not exists chat_messages_chat_idx on chat_messages(chat_id, created_at);
-- An answer is written in the background: 'generating' until it is complete. updated_at is its
-- heartbeat, so a message that stopped updating can be told apart from one still being written.
alter table chat_messages add column if not exists status text not null default 'done'
    check (status in ('generating','done'));
alter table chat_messages add column if not exists updated_at timestamptz not null default now();

-- Multi-row operations run in one transaction (a function body is atomic).

create or replace function create_document_with_event(p_doc jsonb) returns jsonb
language plpgsql as $$
declare
    d documents;
begin
    insert into documents
        select * from jsonb_populate_record(null::documents, p_doc)
        returning * into d;
    insert into outbox_events(type, payload)
        values ('document.uploaded', jsonb_build_object('document_id', d.id, 'tenant_id', d.owner_id));
    return to_jsonb(d);
end $$;

-- Access is checked by the backend (AccessService) before these run.
drop function if exists mark_document_deleting_with_event(uuid, uuid);
drop function if exists delete_group_with_events(uuid, uuid);

create or replace function mark_document_deleting_with_event(p_document uuid)
returns boolean language plpgsql as $$
begin
    update documents set status = 'deleting' where id = p_document and status <> 'deleting';
    if not found then
        return exists (select 1 from documents where id = p_document);
    end if;
    insert into outbox_events(type, payload)
        select 'document.deleting', jsonb_build_object('document_id', id, 'tenant_id', owner_id)
        from documents where id = p_document;
    return true;
end $$;

create or replace function delete_group_with_events(p_group uuid)
returns boolean language plpgsql as $$
begin
    if not exists (select 1 from groups where id = p_group) then
        return false;
    end if;
    insert into outbox_events(type, payload)
        select 'document.deleting', jsonb_build_object('document_id', id, 'tenant_id', owner_id)
        from documents where group_id = p_group and status <> 'deleting';
    update documents set status = 'deleting' where group_id = p_group;
    delete from groups where id = p_group;
    return true;
end $$;

-- Queues every indexed or failed document for indexing again (reindex command).
create or replace function requeue_documents() returns integer
language plpgsql as $$
declare n integer;
begin
    with q as (
        update documents set status = 'uploaded', error = null
        where status in ('indexed', 'failed') returning id, owner_id
    )
    insert into outbox_events(type, payload)
        select 'document.uploaded', jsonb_build_object('document_id', id, 'tenant_id', owner_id) from q;
    get diagnostics n = row_count;
    return n;
end $$;

-- Queues one tenant's indexed or failed documents for indexing again (company reindex).
create or replace function requeue_tenant_documents(p_owner uuid) returns integer
language plpgsql as $$
declare n integer;
begin
    with q as (
        update documents set status = 'uploaded', error = null
        where owner_id = p_owner and status in ('indexed', 'failed') returning id, owner_id
    )
    insert into outbox_events(type, payload)
        select 'document.uploaded', jsonb_build_object('document_id', id, 'tenant_id', owner_id) from q;
    get diagnostics n = row_count;
    return n;
end $$;

-- Queues one note group's indexed or failed documents for indexing again (group reindex).
create or replace function requeue_group_documents(p_group uuid) returns integer
language plpgsql as $$
declare n integer;
begin
    with q as (
        update documents set status = 'uploaded', error = null
        where group_id = p_group and status in ('indexed', 'failed') returning id, owner_id
    )
    insert into outbox_events(type, payload)
        select 'document.uploaded', jsonb_build_object('document_id', id, 'tenant_id', owner_id) from q;
    get diagnostics n = row_count;
    return n;
end $$;

-- Leases due events for p_lease so concurrent workers never take the same row. p_types: only these
-- kinds of work (the chunking agent has a worker of its own, so uploads never wait for it).
drop function if exists claim_outbox_events(integer, interval);
create or replace function claim_outbox_events(
    p_limit integer, p_lease interval, p_types text[] default null)
returns setof outbox_events language sql as $$
    with due as (
        select id from outbox_events
        where processed_at is null and available_at <= now()
          and (p_types is null or type = any(p_types))
        order by created_at
        limit p_limit
        for update skip locked
    )
    update outbox_events e
        set attempts = e.attempts + 1, available_at = now() + p_lease
        from due where e.id = due.id
        returning e.*;
$$;

-- Lock down: RLS on, no policies, no grants for client roles.
alter table users          enable row level security;
alter table organizations  enable row level security;
alter table memberships    enable row level security;
alter table groups         enable row level security;
alter table documents      enable row level security;
alter table agent_configs  enable row level security;
alter table usage_records  enable row level security;
alter table outbox_events  enable row level security;
alter table chats          enable row level security;
alter table chat_messages  enable row level security;

revoke all on users, organizations, memberships, groups, documents, agent_configs, usage_records, outbox_events,
    chats, chat_messages
    from anon, authenticated;
revoke all on function
    create_document_with_event(jsonb),
    mark_document_deleting_with_event(uuid),
    delete_group_with_events(uuid),
    requeue_documents(),
    requeue_tenant_documents(uuid),
    requeue_group_documents(uuid),
    claim_outbox_events(integer, interval, text[])
    from public, anon, authenticated;

-- ---------------------------------------------------------------------------------------------
-- Multi-tenancy (additive). Tenant = organizations.id. See docs/multi-tenant-architecture.md.
-- ---------------------------------------------------------------------------------------------
alter table users add column if not exists is_operator boolean not null default false;
alter table usage_records add column if not exists org_id uuid references organizations(id) on delete set null;
create index if not exists usage_records_org_idx on usage_records(org_id);

create table if not exists tenant_data_sources (
    id                   uuid primary key default gen_random_uuid(),
    tenant_id            uuid not null references organizations(id) on delete cascade,
    kind                 text not null check (kind in ('platform_qdrant','qdrant')),
    url                  text,
    encrypted_api_key    text,                  -- base64 ciphertext
    key_last4            text,
    collection           text,
    embedding_model      text,
    embedding_dimensions integer not null,
    status               text not null default 'pending' check (status in ('pending','healthy','unhealthy','disabled')),
    last_checked_at      timestamptz,
    last_error           text,
    created_at           timestamptz not null default now(),
    updated_at           timestamptz not null default now()
);
create index if not exists tenant_data_sources_tenant_idx on tenant_data_sources(tenant_id);

create table if not exists tenants (
    id                    uuid primary key references organizations(id) on delete cascade,
    status                text not null default 'active' check (status in ('active','suspended','deleting')),
    default_agent_id      uuid,
    data_source_id        uuid references tenant_data_sources(id) on delete set null,
    allow_personal_agents boolean not null default false,
    egress_policy         text not null default 'platform_only',
    suspended_at          timestamptz,
    suspended_reason      text,
    created_at            timestamptz not null default now()
);
insert into tenants(id) select id from organizations on conflict (id) do nothing;
alter table tenants add column if not exists embedding_model text;
alter table tenants drop column if exists search_models;

create table if not exists plans (
    code               text primary key,
    name               text not null,
    max_projects       integer,                 -- null = unlimited
    max_documents      integer,
    max_storage_mb     integer,
    max_members        integer,
    monthly_credits    double precision,
    allow_byo_vector_db boolean not null default false,
    allow_custom_llm   boolean not null default false,
    price_monthly_cents integer not null default 0,
    price_yearly_cents  integer not null default 0,
    currency           text not null default 'eur',
    active             boolean not null default true
);
insert into plans(code, name, max_projects, max_documents, max_storage_mb, max_members, monthly_credits,
                  allow_byo_vector_db, allow_custom_llm, price_monthly_cents, price_yearly_cents) values
    ('free', 'Free', 3, 50, 200, 1, 100, false, false, 0, 0)
on conflict (code) do nothing;

-- Seat and document-pack pricing (additive). Limits of a priced plan come from the subscription:
-- members = seats, documents = doc_packs * doc_pack_size, storage = doc_packs * storage_mb_per_doc_pack,
-- monthly credits = seats * credits_per_seat_month, projects unlimited. price_per_seat_cents = 0 means
-- "not seat priced" (free keeps fixed limits).
alter table plans add column if not exists price_per_seat_cents integer not null default 0;
alter table plans add column if not exists doc_pack_size integer not null default 500;
alter table plans add column if not exists price_per_doc_pack_cents integer not null default 500;
alter table plans add column if not exists min_seats integer not null default 1;
alter table plans add column if not exists min_doc_packs integer not null default 1;
alter table plans add column if not exists storage_mb_per_doc_pack integer not null default 5000;
alter table plans add column if not exists credits_per_seat_month double precision not null default 500;
-- The price list is edited by operators in the table: never overwritten on apply.
insert into plans(code, name, allow_byo_vector_db, allow_custom_llm, price_per_seat_cents, price_per_doc_pack_cents,
                  doc_pack_size, min_seats, min_doc_packs, storage_mb_per_doc_pack, credits_per_seat_month) values
    ('standard', 'Standard', true, true, 1500, 500, 500, 1, 1, 5000, 500)
on conflict (code) do nothing;

create table if not exists subscriptions (
    id                   uuid primary key default gen_random_uuid(),
    tenant_id            uuid not null unique references organizations(id) on delete cascade,
    plan_code            text not null references plans(code),
    status               text not null default 'trialing'
        check (status in ('trialing','active','past_due','canceled','incomplete')),
    provider             text,
    trial_ends_at        timestamptz,
    current_period_start timestamptz,
    current_period_end   timestamptz,
    past_due_since       timestamptz,
    created_at           timestamptz not null default now(),
    updated_at           timestamptz not null default now()
);
alter table subscriptions add column if not exists seats integer;       -- bought users (null on free/old plans)
alter table subscriptions add column if not exists doc_packs integer;   -- bought document packs
-- Old tiers are gone: drop the rows unless a subscription still uses them.
update plans set active = false where code in ('starter', 'business');
delete from plans where code in ('starter','business')
  and not exists (select 1 from subscriptions s where s.plan_code = plans.code);

create table if not exists usage_counters (
    tenant_id  uuid not null references organizations(id) on delete cascade,
    period     date not null,                   -- first day of the month
    credits    double precision not null default 0,
    primary key (tenant_id, period)
);

-- Manual billing: companies pay offline, an operator records the payment. Paid-until is
-- subscriptions.current_period_end. (Old tables invoices and billing_events, and the provider_* columns,
-- were for online payments and are no longer used; drop them by hand when convenient.)
create table if not exists payments (
    id           uuid primary key default gen_random_uuid(),
    tenant_id    uuid not null references organizations(id) on delete cascade,
    amount_cents integer not null,
    currency     text not null default 'eur',
    receipt_no   text not null,
    method       text not null default 'bank_transfer',
    paid_at      timestamptz not null default now(),
    period_start timestamptz not null,
    period_end   timestamptz not null,
    note         text,
    recorded_by  uuid not null,
    created_at   timestamptz not null default now(),
    unique (tenant_id, receipt_no)
);
create index if not exists payments_tenant_idx on payments(tenant_id, created_at desc);

create table if not exists subscription_requests (
    id           uuid primary key default gen_random_uuid(),
    tenant_id    uuid not null references organizations(id) on delete cascade,
    requested_by uuid not null,
    seats        integer not null,
    doc_packs    integer not null,
    message      text,
    status       text not null default 'new' check (status in ('new','handled')),
    created_at   timestamptz not null default now(),
    handled_by   uuid,
    handled_at   timestamptz
);
create index if not exists subscription_requests_tenant_idx on subscription_requests(tenant_id, status);

create table if not exists admin_audit (
    id         uuid primary key default gen_random_uuid(),
    actor_id   uuid not null,
    action     text not null,
    tenant_id  uuid,
    details    jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);
create index if not exists admin_audit_tenant_idx on admin_audit(tenant_id);

-- Atomically adds p_credits to the month's counter. Returns false (and changes nothing) if that
-- would pass p_limit; a null limit is unlimited.
create or replace function consume_credits(p_tenant uuid, p_credits double precision, p_limit double precision)
returns boolean language plpgsql as $$
declare
    v_period date := date_trunc('month', now())::date;
    v_used double precision;
begin
    insert into usage_counters(tenant_id, period) values (p_tenant, v_period)
        on conflict do nothing;
    update usage_counters set credits = credits + p_credits
        where tenant_id = p_tenant and period = v_period
          and (p_limit is null or credits + p_credits <= p_limit)
        returning credits into v_used;
    return v_used is not null;
end $$;

alter table tenants              enable row level security;
alter table tenant_data_sources  enable row level security;
alter table plans                enable row level security;
alter table subscriptions        enable row level security;
alter table usage_counters       enable row level security;
alter table payments             enable row level security;
alter table subscription_requests enable row level security;
alter table admin_audit          enable row level security;
revoke all on tenants, tenant_data_sources, plans, subscriptions, usage_counters, payments,
    subscription_requests, admin_audit from anon, authenticated;
revoke all on function consume_credits(uuid, double precision, double precision)
    from public, anon, authenticated;

-- Private bucket for original files: org_id/group_id/document_id/original.<ext>
insert into storage.buckets (id, name, public) values ('documents', 'documents', false)
    on conflict (id) do nothing;

notify pgrst, 'reload schema';


-- One row per document and embedding model: is the document indexed in that model's collection.
create table if not exists document_embeddings (
    document_id uuid not null references documents(id) on delete cascade,
    group_id    uuid not null references groups(id) on delete cascade,
    model_key   text not null,
    status      text not null default 'pending' check (status in ('pending','indexed','failed')),
    error       text,
    updated_at  timestamptz not null default now(),
    primary key (document_id, model_key)
);
create index if not exists document_embeddings_group_idx on document_embeddings(group_id);
alter table document_embeddings enable row level security;
revoke all on document_embeddings from anon, authenticated;

-- ---------------------------------------------------------------------------------------------
-- Departments and folder access (additive). Rules: backend, services/access.py decide().
-- ---------------------------------------------------------------------------------------------
create table if not exists departments (
    id          uuid primary key default gen_random_uuid(),
    org_id      uuid not null references organizations(id) on delete cascade,
    name        text not null check (length(btrim(name)) between 1 and 80),
    created_at  timestamptz not null default now(),
    unique (id, org_id)                        -- target of the composite foreign keys below
);
create unique index if not exists departments_org_name_idx on departments(org_id, lower(name));

-- The composite keys make the database refuse a department, person or folder of another company.
create table if not exists department_members (
    org_id        uuid not null,
    department_id uuid not null,
    user_id       uuid not null,
    created_at    timestamptz not null default now(),
    primary key (department_id, user_id),
    foreign key (department_id, org_id) references departments(id, org_id) on delete cascade,
    foreign key (org_id, user_id) references memberships(org_id, user_id) on delete cascade
);
create index if not exists department_members_user_idx on department_members(org_id, user_id);

-- company: every member reads it. restricted: only who it was granted to. private: one member's own.
-- Folders from before this change stay open to the whole company, as they were.
alter table groups add column if not exists visibility text not null default 'company'
    check (visibility in ('company','restricted','private'));
alter table groups add column if not exists private_to uuid references users(id);
do $$ begin
    if not exists (select 1 from pg_constraint where conname = 'groups_private_owner') then
        alter table groups add constraint groups_private_owner
            check ((visibility = 'private') = (private_to is not null));
    end if;
end $$;
create unique index if not exists groups_id_owner_idx on groups(id, owner_id);

create table if not exists folder_grants (
    id            uuid primary key default gen_random_uuid(),
    org_id        uuid not null,
    group_id      uuid not null,
    department_id uuid,
    user_id       uuid,
    granted_by    uuid,
    created_at    timestamptz not null default now(),
    check (num_nonnulls(department_id, user_id) = 1),
    unique (group_id, department_id),
    unique (group_id, user_id),
    foreign key (group_id, org_id) references groups(id, owner_id) on delete cascade,
    foreign key (department_id, org_id) references departments(id, org_id) on delete cascade,
    foreign key (org_id, user_id) references memberships(org_id, user_id) on delete cascade
);
create index if not exists folder_grants_org_idx on folder_grants(org_id);

-- A chat over everything its owner may read has no folder. used_group_ids: folders whose text was
-- shown to the model; the chat is hidden when one of them is no longer readable.
alter table chats alter column group_id drop not null;
alter table chats add column if not exists org_id uuid references organizations(id) on delete cascade;
alter table chats add column if not exists used_group_ids uuid[] not null default '{}';
do $$ begin
    if not exists (select 1 from pg_constraint where conname = 'chats_scope') then
        alter table chats add constraint chats_scope check (num_nonnulls(group_id, org_id) >= 1);
    end if;
end $$;
create index if not exists chats_owner_org_idx on chats(owner_id, org_id, updated_at desc)
    where group_id is null;

-- How a document was split and what the chunking agent measured.
alter table documents add column if not exists index_report jsonb;

alter table departments        enable row level security;
alter table department_members enable row level security;
alter table folder_grants      enable row level security;
revoke all on departments, department_members, folder_grants from anon, authenticated;
