create extension if not exists vector;

create table if not exists users (
    id bigint generated always as identity primary key,
    username text not null unique,
    password_hash text not null,
    role text not null check (role in ('admin', 'public')),
    failed_logins int not null default 0,
    locked_until timestamptz,
    created_at timestamptz not null default now()
);

create table if not exists sessions (
    token_hash text primary key,
    user_id bigint not null references users (id) on delete cascade,
    expires_at timestamptz not null
);

create table if not exists documents (
    id bigint generated always as identity primary key,
    name text not null unique,
    sha256 text not null unique,
    language text not null default 'en',
    page_count int not null default 0,
    empty_pages int not null default 0,
    status text not null default 'indexing' check (status in ('indexing', 'ready', 'failed')),
    problem text not null default '',
    embedding_model text not null default '',
    uploaded_by text not null,
    uploaded_at timestamptz not null default now()
);

create table if not exists pages (
    document_id bigint not null references documents (id) on delete cascade,
    page_no int not null,
    printed_no int,
    text text not null,
    primary key (document_id, page_no)
);

create table if not exists chunks (
    id bigint generated always as identity primary key,
    document_id bigint not null references documents (id) on delete cascade,
    page_no int not null,
    text text not null,
    words tsvector generated always as (to_tsvector('simple', text)) stored,
    embedding vector(1024) not null
);

create index if not exists chunks_words on chunks using gin (words);
create index if not exists chunks_document on chunks (document_id);

create table if not exists query_log (
    id bigint generated always as identity primary key,
    user_id bigint references users (id) on delete set null,
    username text not null,
    asked_at timestamptz not null default now(),
    kind text not null check (kind in ('documents', 'recommend')),
    outcome text not null,
    question text not null,
    answer text not null,
    sources jsonb not null default '[]',
    model text not null,
    seconds numeric(8, 2) not null
);

create index if not exists query_log_time on query_log (asked_at desc);
