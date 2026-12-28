-- Phase 4.5 Migration 8: Cloud synchronization metadata & checkpoint tracking.

CREATE TABLE IF NOT EXISTS public.sync_metadata (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
    device_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    last_pulled_at TIMESTAMPTZ,
    last_pushed_at TIMESTAMPTZ,
    last_error TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    CONSTRAINT uq_sync_meta_owner_device_entity UNIQUE (owner_id, device_id, entity_type)
);

CREATE INDEX IF NOT EXISTS idx_sync_meta_owner ON public.sync_metadata(owner_id);

CREATE TRIGGER trg_sync_meta_updated_at
    BEFORE UPDATE ON public.sync_metadata
    FOR EACH ROW EXECUTE FUNCTION public.handle_updated_at();

ALTER TABLE public.sync_metadata ENABLE ROW LEVEL SECURITY;

CREATE POLICY sync_meta_select_own ON public.sync_metadata FOR SELECT USING (owner_id = auth.uid());
CREATE POLICY sync_meta_insert_own ON public.sync_metadata FOR INSERT WITH CHECK (owner_id = auth.uid());
CREATE POLICY sync_meta_update_own ON public.sync_metadata FOR UPDATE USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
CREATE POLICY sync_meta_delete_own ON public.sync_metadata FOR DELETE USING (owner_id = auth.uid());
