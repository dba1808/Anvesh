-- Phase 4.5 Migration 3: Cloud document metadata, collections, and research corpora.
-- Note: Large binary PDFs live in PRIVATE Supabase Storage, NOT in PostgreSQL rows.
-- Note: FAISS indexes and dense embedding arrays remain local-first on the desktop client.

CREATE TABLE IF NOT EXISTS public.documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    authors TEXT NOT NULL DEFAULT '',
    filename TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT 'application/pdf',
    file_size BIGINT NOT NULL DEFAULT 0 CHECK (file_size >= 0),
    page_count INTEGER NOT NULL DEFAULT 0 CHECK (page_count >= 0),
    content_hash TEXT NOT NULL,
    storage_bucket TEXT NOT NULL DEFAULT 'private-documents',
    storage_path TEXT,
    doi TEXT NOT NULL DEFAULT '',
    year INTEGER,
    journal TEXT NOT NULL DEFAULT '',
    abstract TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'local',
    source_url TEXT NOT NULL DEFAULT '',
    research_area TEXT NOT NULL DEFAULT '',
    concepts TEXT NOT NULL DEFAULT '',
    cited_by_count INTEGER NOT NULL DEFAULT 0,
    reading_status TEXT NOT NULL DEFAULT 'Unread',
    priority TEXT NOT NULL DEFAULT 'Medium',
    document_version TEXT NOT NULL DEFAULT 'v1',
    visibility public.visibility_level NOT NULL DEFAULT 'private',
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    CONSTRAINT uq_documents_owner_hash UNIQUE (owner_id, content_hash)
);

CREATE INDEX IF NOT EXISTS idx_documents_owner_id ON public.documents(owner_id);
CREATE INDEX IF NOT EXISTS idx_documents_updated_at ON public.documents(updated_at);
CREATE INDEX IF NOT EXISTS idx_documents_owner_deleted ON public.documents(owner_id, deleted_at);
CREATE INDEX IF NOT EXISTS idx_documents_doi ON public.documents(doi) WHERE doi <> '';

CREATE TRIGGER trg_documents_updated_at
    BEFORE UPDATE ON public.documents
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

CREATE TRIGGER trg_documents_prevent_owner_change
    BEFORE UPDATE ON public.documents
    FOR EACH ROW EXECUTE FUNCTION public.prevent_owner_change();

-- Collections (user-owned groupings)
CREATE TABLE IF NOT EXISTS public.collections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#0F1E36',
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    CONSTRAINT uq_collections_owner_name UNIQUE (owner_id, name)
);

CREATE INDEX IF NOT EXISTS idx_collections_owner_id ON public.collections(owner_id);
CREATE INDEX IF NOT EXISTS idx_collections_updated_at ON public.collections(updated_at);

CREATE TRIGGER trg_collections_updated_at
    BEFORE UPDATE ON public.collections
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

CREATE TRIGGER trg_collections_prevent_owner_change
    BEFORE UPDATE ON public.collections
    FOR EACH ROW EXECUTE FUNCTION public.prevent_owner_change();

CREATE TABLE IF NOT EXISTS public.collection_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    collection_id UUID NOT NULL REFERENCES public.collections(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    CONSTRAINT uq_collection_documents UNIQUE (collection_id, document_id)
);

CREATE INDEX IF NOT EXISTS idx_collection_docs_owner ON public.collection_documents(owner_id);
CREATE INDEX IF NOT EXISTS idx_collection_docs_coll ON public.collection_documents(collection_id);
CREATE INDEX IF NOT EXISTS idx_collection_docs_doc ON public.collection_documents(document_id);

-- Research corpora
CREATE TABLE IF NOT EXISTS public.research_corpora (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    visibility public.visibility_level NOT NULL DEFAULT 'private',
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    CONSTRAINT uq_corpora_owner_name UNIQUE (owner_id, name)
);

CREATE INDEX IF NOT EXISTS idx_corpora_owner_id ON public.research_corpora(owner_id);

CREATE TRIGGER trg_corpora_updated_at
    BEFORE UPDATE ON public.research_corpora
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

CREATE TRIGGER trg_corpora_prevent_owner_change
    BEFORE UPDATE ON public.research_corpora
    FOR EACH ROW EXECUTE FUNCTION public.prevent_owner_change();

CREATE TABLE IF NOT EXISTS public.research_corpus_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    corpus_id UUID NOT NULL REFERENCES public.research_corpora(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    added_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    CONSTRAINT uq_corpus_documents UNIQUE (corpus_id, document_id)
);

CREATE INDEX IF NOT EXISTS idx_corpus_docs_owner ON public.research_corpus_documents(owner_id);
CREATE INDEX IF NOT EXISTS idx_corpus_docs_corpus ON public.research_corpus_documents(corpus_id);
CREATE INDEX IF NOT EXISTS idx_corpus_docs_doc ON public.research_corpus_documents(document_id);
