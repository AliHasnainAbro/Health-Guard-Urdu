-- HealthGuard Urdu — Supabase schema (Step 3)
-- Knowledge base for RAG retrieval with pgvector embeddings.
-- NOTE: vector(384) must match the embedding model chosen in Step 4
-- (default pick: paraphrase-multilingual-MiniLM-L12-v2 → 384 dims).

-- Enable the pgvector extension
create extension if not exists vector;

-- Knowledge base table: one row per WHO EMRO Urdu health document/chunk
create table if not exists healthguard_kb (
    id bigserial primary key,
    title text not null,
    category text not null,          -- e.g. 'polio_vaccine', 'general_vaccine', 'injection', 'maternal_health', 'child_health', 'home_remedy'
    content_urdu text not null,      -- the actual Urdu-language document content
    source_url text,                 -- WHO EMRO source reference
    is_direct_urdu_source boolean default false,  -- true if sourced in Urdu directly, false if translated
    embedding vector(384),           -- adjust dimension to match the embedding model in Step 4
    created_at timestamptz default now()
);

-- The backend uses the service_role key; browser roles must not access the KB.
alter table public.healthguard_kb enable row level security;
revoke all on table public.healthguard_kb from public, anon, authenticated;
grant select, insert, update, delete on table public.healthguard_kb to service_role;
revoke all on sequence public.healthguard_kb_id_seq from public, anon, authenticated;
grant usage, select, update on sequence public.healthguard_kb_id_seq to service_role;

-- Index for fast similarity search (cosine distance)
-- lists should be ~sqrt(n) for small tables; bump to 100 once KB exceeds ~1000 rows.
create index if not exists healthguard_kb_embedding_idx
    on healthguard_kb
    using ivfflat (embedding vector_cosine_ops)
    with (lists = 3);
