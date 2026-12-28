-- Phase 4.5 Migration 4: Research projects, notes, annotations, bookmarks, search history, and AI sessions.

CREATE TABLE IF NOT EXISTS public.research_projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    topic TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    research_questions TEXT NOT NULL DEFAULT '',
    citation_style TEXT NOT NULL DEFAULT 'IEEE',
    status TEXT NOT NULL DEFAULT 'active',
    visibility public.visibility_level NOT NULL DEFAULT 'private',
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_projects_owner_id ON public.research_projects(owner_id);
CREATE INDEX IF NOT EXISTS idx_projects_updated_at ON public.research_projects(updated_at);

CREATE TRIGGER trg_projects_updated_at
    BEFORE UPDATE ON public.research_projects
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

CREATE TRIGGER trg_projects_prevent_owner_change
    BEFORE UPDATE ON public.research_projects
    FOR EACH ROW EXECUTE FUNCTION public.prevent_owner_change();

CREATE TABLE IF NOT EXISTS public.research_project_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.research_projects(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    added_by UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    added_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    CONSTRAINT uq_project_document UNIQUE (project_id, document_id)
);

CREATE INDEX IF NOT EXISTS idx_project_docs_project ON public.research_project_documents(project_id);
CREATE INDEX IF NOT EXISTS idx_project_docs_doc ON public.research_project_documents(document_id);

-- Personal research notes (strictly owner-private)
CREATE TABLE IF NOT EXISTS public.research_notes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    document_id UUID REFERENCES public.documents(id) ON DELETE CASCADE,
    project_id UUID REFERENCES public.research_projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_notes_owner_id ON public.research_notes(owner_id);
CREATE INDEX IF NOT EXISTS idx_notes_updated_at ON public.research_notes(updated_at);

CREATE TRIGGER trg_notes_updated_at
    BEFORE UPDATE ON public.research_notes
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

CREATE TRIGGER trg_notes_prevent_owner_change
    BEFORE UPDATE ON public.research_notes
    FOR EACH ROW EXECUTE FUNCTION public.prevent_owner_change();

-- Personal annotations (strictly owner-private)
CREATE TABLE IF NOT EXISTS public.annotations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL DEFAULT 1 CHECK (page_number >= 1),
    excerpt TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#C9A227',
    bbox_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_annotations_owner_doc ON public.annotations(owner_id, document_id);

CREATE TRIGGER trg_annotations_updated_at
    BEFORE UPDATE ON public.annotations
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

CREATE TRIGGER trg_annotations_prevent_owner_change
    BEFORE UPDATE ON public.annotations
    FOR EACH ROW EXECUTE FUNCTION public.prevent_owner_change();

-- Personal bookmarks (strictly owner-private)
CREATE TABLE IF NOT EXISTS public.bookmarks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL DEFAULT 1 CHECK (page_number >= 1),
    label TEXT NOT NULL DEFAULT '',
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_bookmarks_owner_doc ON public.bookmarks(owner_id, document_id);

CREATE TRIGGER trg_bookmarks_updated_at
    BEFORE UPDATE ON public.bookmarks
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

CREATE TRIGGER trg_bookmarks_prevent_owner_change
    BEFORE UPDATE ON public.bookmarks
    FOR EACH ROW EXECUTE FUNCTION public.prevent_owner_change();

-- Search history (strictly owner-private, synced only if user enables preference)
CREATE TABLE IF NOT EXISTS public.search_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    query_text TEXT NOT NULL,
    scope_type TEXT NOT NULL DEFAULT 'all',
    scope_id TEXT,
    retrieval_mode TEXT NOT NULL DEFAULT 'hybrid',
    result_count INTEGER NOT NULL DEFAULT 0,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_search_history_owner ON public.search_history(owner_id, created_at DESC);

-- Saved searches (strictly owner-private)
CREATE TABLE IF NOT EXISTS public.saved_searches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    query_text TEXT NOT NULL,
    filters_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_saved_searches_owner ON public.saved_searches(owner_id);

CREATE TRIGGER trg_saved_searches_updated_at
    BEFORE UPDATE ON public.saved_searches
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

-- AI sessions metadata (strictly owner-private; never shared with collaborators)
CREATE TABLE IF NOT EXISTS public.ai_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'Research Session',
    scope_type TEXT NOT NULL DEFAULT 'all',
    scope_target_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    messages_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_ai_sessions_owner ON public.ai_sessions(owner_id, updated_at DESC);

CREATE TRIGGER trg_ai_sessions_updated_at
    BEFORE UPDATE ON public.ai_sessions
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

CREATE TRIGGER trg_ai_sessions_prevent_owner_change
    BEFORE UPDATE ON public.ai_sessions
    FOR EACH ROW EXECUTE FUNCTION public.prevent_owner_change();
