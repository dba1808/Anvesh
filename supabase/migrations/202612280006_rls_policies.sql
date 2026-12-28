-- Phase 4.5 Migration 6: Strict Row Level Security (RLS) on every user-owned table.
-- Default posture: DENY unless an explicit policy permits access.
-- Ownership is ALWAYS enforced against auth.uid() (never client-supplied IDs).

-- Enable RLS everywhere
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.collections ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.collection_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_corpora ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_corpus_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_project_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.annotations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.bookmarks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.search_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.saved_searches ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_shares ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_members ENABLE ROW LEVEL SECURITY;

-- ─── profiles (strictly owner-only) ───
CREATE POLICY profiles_select_own ON public.profiles FOR SELECT USING (id = auth.uid());
CREATE POLICY profiles_insert_own ON public.profiles FOR INSERT WITH CHECK (id = auth.uid());
CREATE POLICY profiles_update_own ON public.profiles FOR UPDATE USING (id = auth.uid()) WITH CHECK (id = auth.uid());
CREATE POLICY profiles_delete_own ON public.profiles FOR DELETE USING (id = auth.uid());

-- ─── documents (owner full access; explicit share / published read) ───
CREATE POLICY documents_select_authorized ON public.documents FOR SELECT
    USING (public.has_document_access(id, FALSE));
CREATE POLICY documents_insert_own ON public.documents FOR INSERT
    WITH CHECK (owner_id = auth.uid());
CREATE POLICY documents_update_authorized ON public.documents FOR UPDATE
    USING (owner_id = auth.uid())
    WITH CHECK (owner_id = auth.uid());
CREATE POLICY documents_delete_own ON public.documents FOR DELETE
    USING (owner_id = auth.uid());

-- ─── collections & collection_documents (strictly owner-only) ───
CREATE POLICY collections_select_own ON public.collections FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY collections_insert_own ON public.collections FOR INSERT WITH CHECK (owner_id = auth.uid());
CREATE POLICY collections_update_own ON public.collections FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY collections_delete_own ON public.collections FOR DELETE USING (owner_id = auth.uid());

CREATE POLICY collection_docs_select_own ON public.collection_documents FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY collection_docs_insert_own ON public.collection_documents FOR INSERT
    WITH CHECK (
        owner_id = auth.uid()
        AND EXISTS (SELECT 1 FROM public.collections c WHERE c.id = collection_id AND c.owner_id = auth.uid())
        AND public.has_document_access(document_id, FALSE)
    );
CREATE POLICY collection_docs_update_own ON public.collection_documents FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY collection_docs_delete_own ON public.collection_documents FOR DELETE USING (owner_id = auth.uid());

-- ─── research_corpora & research_corpus_documents (strictly owner-only) ───
CREATE POLICY corpora_select_own ON public.research_corpora FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY corpora_insert_own ON public.research_corpora FOR INSERT WITH CHECK (owner_id = auth.uid());
CREATE POLICY corpora_update_own ON public.research_corpora FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY corpora_delete_own ON public.research_corpora FOR DELETE USING (owner_id = auth.uid());

CREATE POLICY corpus_docs_select_own ON public.research_corpus_documents FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY corpus_docs_insert_own ON public.research_corpus_documents FOR INSERT
    WITH CHECK (
        owner_id = auth.uid()
        AND EXISTS (SELECT 1 FROM public.research_corpora c WHERE c.id = corpus_id AND c.owner_id = auth.uid())
        AND public.has_document_access(document_id, FALSE)
    );
CREATE POLICY corpus_docs_update_own ON public.research_corpus_documents FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY corpus_docs_delete_own ON public.research_corpus_documents FOR DELETE USING (owner_id = auth.uid());

-- ─── research_projects (owner full access; explicit members can read/edit) ───
CREATE POLICY projects_select_authorized ON public.research_projects FOR SELECT
    USING (public.has_project_access(id, FALSE));
CREATE POLICY projects_insert_own ON public.research_projects FOR INSERT
    WITH CHECK (owner_id = auth.uid());
CREATE POLICY projects_update_authorized ON public.research_projects FOR UPDATE
    USING (public.has_project_access(id, TRUE))
    WITH CHECK (owner_id = auth.uid() OR public.has_project_access(id, TRUE));
CREATE POLICY projects_delete_own ON public.research_projects FOR DELETE
    USING (owner_id = auth.uid());

-- ─── research_project_documents (explicit linkage only; never exposes unrelated library docs) ───
CREATE POLICY project_docs_select_member ON public.research_project_documents FOR SELECT
    USING (public.has_project_access(project_id, FALSE) AND public.has_document_access(document_id, FALSE));
CREATE POLICY project_docs_insert_editor ON public.research_project_documents FOR INSERT
    WITH CHECK (
        added_by = auth.uid()
        AND public.has_project_access(project_id, TRUE)
        AND public.has_document_access(document_id, FALSE)
    );
CREATE POLICY project_docs_update_owner ON public.research_project_documents FOR UPDATE
    USING (public.is_project_owner(project_id)) WITH CHECK (public.is_project_owner(project_id));
CREATE POLICY project_docs_delete_owner ON public.research_project_documents FOR DELETE
    USING (public.is_project_owner(project_id) OR added_by = auth.uid());

-- ─── Personal private tables: ALWAYS strictly owner-only ───
CREATE POLICY notes_select_own ON public.research_notes FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY notes_insert_own ON public.research_notes FOR INSERT WITH CHECK (owner_id = auth.uid());
CREATE POLICY notes_update_own ON public.research_notes FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY notes_delete_own ON public.research_notes FOR DELETE USING (owner_id = auth.uid());

CREATE POLICY annotations_select_own ON public.annotations FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY annotations_insert_own ON public.annotations FOR INSERT WITH CHECK (owner_id = auth.uid());
CREATE POLICY annotations_update_own ON public.annotations FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY annotations_delete_own ON public.annotations FOR DELETE USING (owner_id = auth.uid());

CREATE POLICY bookmarks_select_own ON public.bookmarks FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY bookmarks_insert_own ON public.bookmarks FOR INSERT WITH CHECK (owner_id = auth.uid());
CREATE POLICY bookmarks_update_own ON public.bookmarks FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY bookmarks_delete_own ON public.bookmarks FOR DELETE USING (owner_id = auth.uid());

CREATE POLICY search_history_select_own ON public.search_history FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY search_history_insert_own ON public.search_history FOR INSERT WITH CHECK (owner_id = auth.uid());
CREATE POLICY search_history_update_own ON public.search_history FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY search_history_delete_own ON public.search_history FOR DELETE USING (owner_id = auth.uid());

CREATE POLICY saved_searches_select_own ON public.saved_searches FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY saved_searches_insert_own ON public.saved_searches FOR INSERT WITH CHECK (owner_id = auth.uid());
CREATE POLICY saved_searches_update_own ON public.saved_searches FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY saved_searches_delete_own ON public.saved_searches FOR DELETE USING (owner_id = auth.uid());

CREATE POLICY ai_sessions_select_own ON public.ai_sessions FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY ai_sessions_insert_own ON public.ai_sessions FOR INSERT WITH CHECK (owner_id = auth.uid());
CREATE POLICY ai_sessions_update_own ON public.ai_sessions FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY ai_sessions_delete_own ON public.ai_sessions FOR DELETE USING (owner_id = auth.uid());

-- ─── document_shares (only document owner can grant/revoke/update; recipient can read own grant) ───
CREATE POLICY doc_shares_select_party ON public.document_shares FOR SELECT
    USING (owner_id = auth.uid() OR shared_with_user_id = auth.uid());
CREATE POLICY doc_shares_insert_owner ON public.document_shares FOR INSERT
    WITH CHECK (owner_id = auth.uid() AND public.is_document_owner(document_id));
CREATE POLICY doc_shares_update_owner ON public.document_shares FOR UPDATE
    USING (owner_id = auth.uid() AND public.is_document_owner(document_id))
    WITH CHECK (owner_id = auth.uid() AND public.is_document_owner(document_id));
CREATE POLICY doc_shares_delete_owner ON public.document_shares FOR DELETE
    USING (owner_id = auth.uid() AND public.is_document_owner(document_id));

-- ─── project_members (only project owner can grant/revoke/change role; member can view own row) ───
CREATE POLICY proj_members_select_party ON public.project_members FOR SELECT
    USING (owner_id = auth.uid() OR member_user_id = auth.uid());
CREATE POLICY proj_members_insert_owner ON public.project_members FOR INSERT
    WITH CHECK (owner_id = auth.uid() AND public.is_project_owner(project_id));
CREATE POLICY proj_members_update_owner ON public.project_members FOR UPDATE
    USING (owner_id = auth.uid() AND public.is_project_owner(project_id))
    WITH CHECK (owner_id = auth.uid() AND public.is_project_owner(project_id));
CREATE POLICY proj_members_delete_owner ON public.project_members FOR DELETE
    USING (owner_id = auth.uid() AND public.is_project_owner(project_id));
