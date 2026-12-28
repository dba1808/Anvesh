from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from anvesh.app.services.cloud.supabase_client import SupabaseClient

logger = logging.getLogger(__name__)


class CloudMetadataService:
    """
    Synchronizes metadata, projects, notes, annotations, bookmarks, search history,
    and explicit resource-level sharing grants against Supabase PostgREST under RLS.
    Never passes forged owner_id on updates (server enforces auth.uid()).
    """

    def __init__(self, client: SupabaseClient) -> None:
        self.client = client

    # ─── Documents ───

    def upsert_document(self, record: Dict[str, Any]) -> Dict[str, Any]:
        payload = {k: v for k, v in record.items() if k != "owner_id"}
        rows = self.client.rest_request(
            "POST",
            "documents",
            params={"on_conflict": "id"},
            json_body=payload,
            prefer="resolution=merge-duplicates,return=representation",
        )
        return rows[0] if isinstance(rows, list) and rows else payload

    def get_document(self, document_id: str) -> Optional[Dict[str, Any]]:
        rows = self.client.rest_request(
            "GET",
            "documents",
            params={"id": f"eq.{document_id}", "select": "*"},
        )
        return rows[0] if isinstance(rows, list) and rows else None

    def pull_documents(self, updated_after: Optional[str] = None) -> List[Dict[str, Any]]:
        params: Dict[str, str] = {"select": "*", "order": "updated_at.asc"}
        if updated_after:
            params["updated_at"] = f"gt.{updated_after}"
        rows = self.client.rest_request("GET", "documents", params=params)
        return list(rows) if isinstance(rows, list) else []

    def soft_delete_document(self, document_id: str, deleted_at_iso: str) -> None:
        self.client.rest_request(
            "PATCH",
            "documents",
            params={"id": f"eq.{document_id}"},
            json_body={"deleted_at": deleted_at_iso},
        )

    # ─── Generic owner-scoped table sync helpers ───

    def upsert_entity(self, table: str, record: Dict[str, Any]) -> Dict[str, Any]:
        payload = {k: v for k, v in record.items() if k != "owner_id"}
        rows = self.client.rest_request(
            "POST",
            table,
            params={"on_conflict": "id"},
            json_body=payload,
            prefer="resolution=merge-duplicates,return=representation",
        )
        return rows[0] if isinstance(rows, list) and rows else payload

    def pull_entities(self, table: str, updated_after: Optional[str] = None, order_col: str = "updated_at") -> List[Dict[str, Any]]:
        params: Dict[str, str] = {"select": "*", "order": f"{order_col}.asc"}
        if updated_after:
            params[order_col] = f"gt.{updated_after}"
        rows = self.client.rest_request("GET", table, params=params)
        return list(rows) if isinstance(rows, list) else []

    # ─── Explicit Sharing & Revocation (Private by default) ───

    def share_document(self, document_id: str, recipient_user_id: str, role: str = "viewer") -> Dict[str, Any]:
        if role not in ("viewer", "editor"):
            raise ValueError("Share role must be 'viewer' or 'editor'.")
        rows = self.client.rest_request(
            "POST",
            "document_shares",
            params={"on_conflict": "document_id,shared_with_user_id"},
            json_body={
                "document_id": document_id,
                "shared_with_user_id": recipient_user_id,
                "role": role,
                "revoked_at": None,
            },
            prefer="resolution=merge-duplicates,return=representation",
        )
        return rows[0] if isinstance(rows, list) and rows else {}

    def revoke_document_share(self, document_id: str, recipient_user_id: str, revoked_at_iso: str) -> None:
        self.client.rest_request(
            "PATCH",
            "document_shares",
            params={
                "document_id": f"eq.{document_id}",
                "shared_with_user_id": f"eq.{recipient_user_id}",
            },
            json_body={"revoked_at": revoked_at_iso},
        )

    def list_document_shares(self, document_id: str) -> List[Dict[str, Any]]:
        rows = self.client.rest_request(
            "GET",
            "document_shares",
            params={"document_id": f"eq.{document_id}", "revoked_at": "is.null", "select": "*"},
        )
        return list(rows) if isinstance(rows, list) else []

    def share_project(self, project_id: str, member_user_id: str, role: str = "viewer") -> Dict[str, Any]:
        if role not in ("viewer", "editor"):
            raise ValueError("Member role must be 'viewer' or 'editor'.")
        rows = self.client.rest_request(
            "POST",
            "project_members",
            params={"on_conflict": "project_id,member_user_id"},
            json_body={
                "project_id": project_id,
                "member_user_id": member_user_id,
                "role": role,
                "revoked_at": None,
            },
            prefer="resolution=merge-duplicates,return=representation",
        )
        return rows[0] if isinstance(rows, list) and rows else {}

    def revoke_project_member(self, project_id: str, member_user_id: str, revoked_at_iso: str) -> None:
        self.client.rest_request(
            "PATCH",
            "project_members",
            params={
                "project_id": f"eq.{project_id}",
                "member_user_id": f"eq.{member_user_id}",
            },
            json_body={"revoked_at": revoked_at_iso},
        )

    def list_project_members(self, project_id: str) -> List[Dict[str, Any]]:
        rows = self.client.rest_request(
            "GET",
            "project_members",
            params={"project_id": f"eq.{project_id}", "revoked_at": "is.null", "select": "*"},
        )
        return list(rows) if isinstance(rows, list) else []

    # ─── Profile & Sync Checkpoints ───

    def get_profile(self, user_id: str) -> Optional[Dict[str, Any]]:
        rows = self.client.rest_request(
            "GET",
            "profiles",
            params={"id": f"eq.{user_id}", "select": "*"},
        )
        return rows[0] if isinstance(rows, list) and rows else None

    def update_profile_preferences(
        self,
        user_id: str,
        cloud_backup_enabled: bool,
        sync_search_history: bool,
    ) -> None:
        self.client.rest_request(
            "PATCH",
            "profiles",
            params={"id": f"eq.{user_id}"},
            json_body={
                "cloud_backup_enabled": cloud_backup_enabled,
                "sync_search_history": sync_search_history,
            },
        )
