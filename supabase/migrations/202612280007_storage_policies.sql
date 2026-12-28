-- Phase 4.5 Migration 7: Private Supabase Storage bucket & strict object-level access control.
-- Bucket MUST remain private (public = false).
-- Canonical object layout: <USER_UUID>/<DOCUMENT_UUID>/<safe_filename>

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'private-documents',
    'private-documents',
    FALSE,
    104857600, -- 100 MiB
    ARRAY[
        'application/pdf',
        'text/plain',
        'text/markdown',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    ]
)
ON CONFLICT (id) DO UPDATE SET
    public = FALSE,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;

-- Validate safe path segments (prevents path traversal and enforces UUID prefix ownership)
CREATE OR REPLACE FUNCTION public.storage_object_owner_id(object_name TEXT)
RETURNS UUID
LANGUAGE plpgsql
IMMUTABLE
AS $$
DECLARE
    first_seg TEXT;
BEGIN
    IF object_name IS NULL OR position('..' in object_name) > 0 OR left(object_name, 1) = '/' THEN
        RETURN NULL;
    END IF;
    first_seg := (storage.foldername(object_name))[1];
    IF first_seg ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
        RETURN first_seg::uuid;
    END IF;
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION public.storage_object_document_id(object_name TEXT)
RETURNS UUID
LANGUAGE plpgsql
IMMUTABLE
AS $$
DECLARE
    second_seg TEXT;
BEGIN
    IF object_name IS NULL OR position('..' in object_name) > 0 OR left(object_name, 1) = '/' THEN
        RETURN NULL;
    END IF;
    second_seg := (storage.foldername(object_name))[2];
    IF second_seg ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
        RETURN second_seg::uuid;
    END IF;
    RETURN NULL;
END;
$$;

-- Drop old policies cleanly on re-run
DROP POLICY IF EXISTS private_docs_select ON storage.objects;
DROP POLICY IF EXISTS private_docs_insert ON storage.objects;
DROP POLICY IF EXISTS private_docs_update ON storage.objects;
DROP POLICY IF EXISTS private_docs_delete ON storage.objects;

-- SELECT / DOWNLOAD / LIST: owner or explicit share holder verified against public.documents
CREATE POLICY private_docs_select ON storage.objects FOR SELECT
USING (
    bucket_id = 'private-documents'
    AND (
        public.storage_object_owner_id(name) = auth.uid()
        OR (
            public.storage_object_document_id(name) IS NOT NULL
            AND public.has_document_access(public.storage_object_document_id(name), FALSE)
        )
    )
);

-- INSERT / UPLOAD: ONLY into caller's own <auth.uid()>/<document_uuid>/... prefix
CREATE POLICY private_docs_insert ON storage.objects FOR INSERT
WITH CHECK (
    bucket_id = 'private-documents'
    AND public.storage_object_owner_id(name) = auth.uid()
    AND public.storage_object_document_id(name) IS NOT NULL
);

-- UPDATE: ONLY caller's own objects
CREATE POLICY private_docs_update ON storage.objects FOR UPDATE
USING (
    bucket_id = 'private-documents'
    AND public.storage_object_owner_id(name) = auth.uid()
)
WITH CHECK (
    bucket_id = 'private-documents'
    AND public.storage_object_owner_id(name) = auth.uid()
);

-- DELETE: ONLY caller's own objects
CREATE POLICY private_docs_delete ON storage.objects FOR DELETE
USING (
    bucket_id = 'private-documents'
    AND public.storage_object_owner_id(name) = auth.uid()
);
