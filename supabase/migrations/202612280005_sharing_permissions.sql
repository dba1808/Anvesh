-- Phase 4.5 Migration 5: Explicit sharing permissions & non-recursive RLS helper functions.
-- Private is the default. Sharing a project NEVER exposes unrelated owner documents.

CREATE TABLE IF NOT EXISTS public.document_shares (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    shared_with_user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    role public.share_role NOT NULL DEFAULT 'viewer',
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    revoked_at TIMESTAMPTZ,
    CONSTRAINT chk_no_self_share CHECK (owner_id <> shared_with_user_id),
    CONSTRAINT uq_document_share UNIQUE (document_id, shared_with_user_id)
);

CREATE INDEX IF NOT EXISTS idx_doc_shares_doc ON public.document_shares(document_id);
CREATE INDEX IF NOT EXISTS idx_doc_shares_recipient ON public.document_shares(shared_with_user_id) WHERE revoked_at IS NULL;

CREATE TRIGGER trg_doc_shares_updated_at
    BEFORE UPDATE ON public.document_shares
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

CREATE TRIGGER trg_doc_shares_prevent_owner_change
    BEFORE UPDATE ON public.document_shares
    FOR EACH ROW EXECUTE FUNCTION public.prevent_owner_change();

CREATE TABLE IF NOT EXISTS public.project_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.research_projects(id) ON DELETE CASCADE,
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    member_user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    role public.share_role NOT NULL DEFAULT 'viewer',
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    revoked_at TIMESTAMPTZ,
    CONSTRAINT chk_no_self_member CHECK (owner_id <> member_user_id),
    CONSTRAINT uq_project_member UNIQUE (project_id, member_user_id)
);

CREATE INDEX IF NOT EXISTS idx_proj_members_proj ON public.project_members(project_id);
CREATE INDEX IF NOT EXISTS idx_proj_members_user ON public.project_members(member_user_id) WHERE revoked_at IS NULL;

CREATE TRIGGER trg_proj_members_updated_at
    BEFORE UPDATE ON public.project_members
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

CREATE TRIGGER trg_proj_members_prevent_owner_change
    BEFORE UPDATE ON public.project_members
    FOR EACH ROW EXECUTE FUNCTION public.prevent_owner_change();

-- Non-recursive SECURITY DEFINER helpers (fixed search_path prevents hijacking)
CREATE OR REPLACE FUNCTION public.is_document_owner(p_doc_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.documents d
        WHERE d.id = p_doc_id AND d.owner_id = auth.uid()
    );
$$;

CREATE OR REPLACE FUNCTION public.has_document_access(p_doc_id UUID, p_require_editor BOOLEAN DEFAULT FALSE)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.documents d
        WHERE d.id = p_doc_id
          AND (
              d.owner_id = auth.uid()
              OR (d.visibility = 'published' AND NOT p_require_editor AND d.deleted_at IS NULL)
              OR EXISTS (
                  SELECT 1 FROM public.document_shares s
                  WHERE s.document_id = p_doc_id
                    AND s.shared_with_user_id = auth.uid()
                    AND s.revoked_at IS NULL
                    AND (NOT p_require_editor OR s.role = 'editor')
              )
          )
    );
$$;

CREATE OR REPLACE FUNCTION public.is_project_owner(p_project_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.research_projects p
        WHERE p.id = p_project_id AND p.owner_id = auth.uid()
    );
$$;

CREATE OR REPLACE FUNCTION public.has_project_access(p_project_id UUID, p_require_editor BOOLEAN DEFAULT FALSE)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.research_projects p
        WHERE p.id = p_project_id
          AND (
              p.owner_id = auth.uid()
              OR EXISTS (
                  SELECT 1 FROM public.project_members m
                  WHERE m.project_id = p_project_id
                    AND m.member_user_id = auth.uid()
                    AND m.revoked_at IS NULL
                    AND (NOT p_require_editor OR m.role = 'editor')
              )
          )
    );
$$;
