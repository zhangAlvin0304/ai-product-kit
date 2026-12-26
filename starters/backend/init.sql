-- Replace pilot with the selected product prefix before execution.
create table if not exists public.pilot_records(
 id text primary key, owner text not null, kind text not null,
 created bigint not null, payload jsonb not null
);
create index if not exists pilot_by_owner on public.pilot_records(owner,kind,created desc);
alter table public.pilot_records enable row level security;
revoke all on table public.pilot_records from public;
-- Only grant access to the server role. No direct browser access.
