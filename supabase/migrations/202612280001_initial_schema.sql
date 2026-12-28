-- Phase 4.5 Migration 1: Extensions and shared security/audit helper triggers.
-- Safe, reproducible, idempotent.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Automatically update updated_at timestamps on row updates
CREATE OR REPLACE FUNCTION public.handle_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = timezone('utc', now());
    RETURN NEW;
END;
$$;

-- Prevent non-privileged clients from reassigning owner_id to hijack/transfer records
CREATE OR REPLACE FUNCTION public.prevent_owner_change()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.owner_id IS DISTINCT FROM OLD.owner_id THEN
        RAISE EXCEPTION 'Changing record ownership (owner_id) is not permitted.'
            USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
END;
$$;

-- Enforce valid visibility transitions (private/shared/published; default private)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'visibility_level') THEN
        CREATE TYPE public.visibility_level AS ENUM ('private', 'shared', 'published');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'share_role') THEN
        CREATE TYPE public.share_role AS ENUM ('viewer', 'editor');
    END IF;
END;
$$;
