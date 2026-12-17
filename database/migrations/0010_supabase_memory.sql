alter table public.interactions add column if not exists memory_meta jsonb;
create index if not exists interactions_memory_fts on public.interactions
using gin (to_tsvector('english'::regconfig, content));
