-- Supabase Postgres: documents table for text + metadata (source of truth)
-- Apply this in Supabase Dashboard -> SQL Editor.
--
-- If you only use FAISS/Qdrant right now, you ONLY need section (1).

-- (Optional) If gen_random_uuid() is missing, enable pgcrypto first:
-- create extension if not exists pgcrypto;

-- (1) Base table: text + metadata
create table if not exists public.documents (
  id uuid primary key default gen_random_uuid(),
  content text not null,
  source text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Keep updated_at in sync
create or replace function public.set_updated_at()
returns trigger as $$
begin
  new.updated_at = now();
  return new;
end;
$$ language plpgsql;

drop trigger if exists trg_documents_updated_at on public.documents;
create trigger trg_documents_updated_at
before update on public.documents
for each row execute function public.set_updated_at();

-- If you created this table earlier with content_hash, you can drop it:
-- alter table public.documents drop column if exists content_hash;

-- (2) Optional: pgvector backend (do later if/when you use pgvector)
-- create extension if not exists vector;
-- alter table public.documents add column if not exists embedding vector(768);
-- create index if not exists documents_embedding_hnsw
--   on public.documents using hnsw (embedding vector_cosine_ops);

