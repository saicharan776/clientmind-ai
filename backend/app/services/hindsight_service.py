from abc import ABC, abstractmethod
import asyncio
from datetime import datetime, timezone
import logging
import re
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from hindsight_client import Hindsight

from app.core.config import Settings
from app.database.repository import WorkspaceRepository
from app.schemas.auth import WorkspaceContext
from app.schemas.business import ClientResponse
from app.schemas.memory import (
    ClientMemoryListResponse,
    MemoryEvidenceItem,
    MemoryRecallRequest,
    MemoryRecallResponse,
    MemoryReflectRequest,
    MemoryReflectResponse,
    MemoryRetainRequest,
    MemoryRetainResponse,
)

logger = logging.getLogger(__name__)

RESERVED_TAG_PREFIXES = (
    "client:",
    "business:",
    "portal_visible:",
    "interaction:",
    "category:",
    "source:",
)


def sanitize_untrusted_text(text: str) -> str:
    """Strip unsafe control characters from untrusted client text while preserving newlines."""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    return cleaned.strip()


def sanitize_extra_tags(extra_tags: list[str]) -> list[str]:
    """Allow safe user tags while stripping reserved system/isolation tag prefixes."""
    safe: list[str] = []
    for raw in extra_tags:
        tag = sanitize_untrusted_text(raw).lower()
        if not tag or any(tag.startswith(prefix) for prefix in RESERVED_TAG_PREFIXES):
            continue
        if tag not in safe:
            safe.append(tag[:64])
    return safe


def _to_iso_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _normalize_item(item: Any) -> MemoryEvidenceItem:
    """Normalize RecallResult, ReflectFact, or MemoryUnitListItem into MemoryEvidenceItem."""
    metadata_raw = getattr(item, "metadata", None) or {}
    metadata = {str(k): str(v) for k, v in metadata_raw.items()}
    tags = [str(t) for t in (getattr(item, "tags", None) or [])]
    scores_obj = getattr(item, "scores", None)
    scores_dict: dict[str, Any] | None = None
    if scores_obj is not None:
        scores_dict = (
            scores_obj.model_dump()
            if hasattr(scores_obj, "model_dump")
            else dict(scores_obj)
            if isinstance(scores_obj, dict)
            else None
        )

    item_type = getattr(item, "type", None) or getattr(item, "fact_type", None)
    occurred_at = _to_iso_str(
        getattr(item, "occurred_start", None) or getattr(item, "var_date", None)
    )

    return MemoryEvidenceItem(
        id=str(getattr(item, "id", "")),
        text=str(getattr(item, "text", "")),
        type=str(item_type) if item_type else None,
        context=getattr(item, "context", None),
        occurred_at=occurred_at,
        mentioned_at=_to_iso_str(getattr(item, "mentioned_at", None)),
        interaction_id=metadata.get("interaction_id"),
        document_id=str(getattr(item, "document_id", None) or metadata.get("document_id") or "")
        or None,
        source_type=metadata.get("source_type"),
        category=metadata.get("category"),
        tags=tags,
        metadata=metadata,
        scores=scores_dict,
    )


class HindsightGateway(ABC):
    """Abstraction over the official `hindsight-client` SDK."""

    @abstractmethod
    async def ensure_bank(
        self,
        bank_id: str,
        business_name: str,
        industry: str | None = None,
    ) -> dict[str, Any]:
        """Provision or verify an isolated Hindsight memory bank for a business."""

    @abstractmethod
    async def retain(
        self,
        bank_id: str,
        content: str,
        tags: list[str],
        metadata: dict[str, str],
        timestamp: datetime | None = None,
        context: str | None = None,
        document_id: str | None = None,
    ) -> Any:
        """Retain a memory unit into Hindsight."""

    @abstractmethod
    async def recall(
        self,
        bank_id: str,
        query: str,
        tags: list[str],
        budget: str = "mid",
        max_tokens: int = 4096,
        include_source_facts: bool = True,
    ) -> Any:
        """Recall relevant memories filtered strictly by tags."""

    @abstractmethod
    async def reflect(
        self,
        bank_id: str,
        query: str,
        tags: list[str],
        budget: str = "mid",
        max_tokens: int | None = 2048,
        context: str | None = None,
    ) -> Any:
        """Reflect across retained memories filtered strictly by tags."""

    @abstractmethod
    async def list_memories(
        self,
        bank_id: str,
        tags: list[str],
        limit: int = 50,
        offset: int = 0,
    ) -> Any:
        """List stored memory units filtered strictly by tags."""

    async def check_bank(self, bank_id: str) -> dict[str, Any] | None:
        """Read existing remote bank configuration for reconciliation if supported."""
        _ = bank_id
        return None


class HindsightCloudGateway(HindsightGateway):
    """Production gateway using the official `hindsight-client` Python SDK."""

    def __init__(self, settings: Settings) -> None:
        if not settings.hindsight_configured:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Hindsight Cloud integration is not configured yet",
            )
        self._client = Hindsight(
            base_url=settings.HINDSIGHT_BASE_URL,
            api_key=settings.HINDSIGHT_API_KEY,
        )

    async def ensure_bank(
        self,
        bank_id: str,
        business_name: str,
        industry: str | None = None,
    ) -> dict[str, Any]:
        industry_note = f" in the {industry} industry" if industry else ""
        profile = await self._client.acreate_bank(
            bank_id=bank_id,
            name=f"{business_name} Memory Bank",
            mission=(
                f"Maintain long-term client relationship memory for {business_name}{industry_note}. "
                "Preserve historical budgets, preferences, requirements, complaints, decisions, and commitments."
            ),
            retain_mission=(
                "Extract atomic client facts including budgets, preferences, requirements, "
                "feedback, complaints, decisions, commitments, and identity details with timestamps."
            ),
            observations_mission=(
                "Track how each client's preferences and requirements evolve over time without "
                "erasing earlier preferences."
            ),
            reflect_mission=(
                "Synthesize evidence-backed client insights and explicitly distinguish earlier "
                "preferences from updated preferences."
            ),
            enable_observations=True,
            disposition_skepticism=3,
            disposition_literalism=4,
            disposition_empathy=4,
        )
        return profile.model_dump() if hasattr(profile, "model_dump") else profile

    async def check_bank(self, bank_id: str) -> dict[str, Any] | None:
        try:
            config = await self._client.aget_bank_config(bank_id=bank_id)
            if isinstance(config, dict) and config.get("bank_id") == bank_id:
                return config
        except Exception:
            return None
        return None

    async def retain(
        self,
        bank_id: str,
        content: str,
        tags: list[str],
        metadata: dict[str, str],
        timestamp: datetime | None = None,
        context: str | None = None,
        document_id: str | None = None,
    ) -> Any:
        return await self._client.aretain(
            bank_id=bank_id,
            content=content,
            timestamp=timestamp,
            context=context,
            document_id=document_id,
            metadata=metadata,
            tags=tags,
            observation_scopes="per_tag",
        )

    async def recall(
        self,
        bank_id: str,
        query: str,
        tags: list[str],
        budget: str = "mid",
        max_tokens: int = 4096,
        include_source_facts: bool = True,
    ) -> Any:
        return await self._client.arecall(
            bank_id=bank_id,
            query=query,
            tags=tags,
            tags_match="all_strict",
            budget=budget,
            max_tokens=max_tokens,
            include_source_facts=include_source_facts,
        )

    async def reflect(
        self,
        bank_id: str,
        query: str,
        tags: list[str],
        budget: str = "mid",
        max_tokens: int | None = 2048,
        context: str | None = None,
    ) -> Any:
        return await self._client.areflect(
            bank_id=bank_id,
            query=query,
            tags=tags,
            tags_match="all_strict",
            budget=budget,
            max_tokens=max_tokens,
            context=context,
            include_facts=True,
        )

    async def list_memories(
        self,
        bank_id: str,
        tags: list[str],
        limit: int = 50,
        offset: int = 0,
    ) -> Any:
        return await self._client.alist_memories(
            bank_id=bank_id,
            tags=tags,
            tags_match="all_strict",
            limit=limit,
            offset=offset,
        )


_BANK_PROVISION_LOCKS: dict[str, asyncio.Lock] = {}


def _bank_lock(bank_id: str) -> asyncio.Lock:
    lock = _BANK_PROVISION_LOCKS.get(bank_id)
    if lock is None:
        lock = asyncio.Lock()
        _BANK_PROVISION_LOCKS[bank_id] = lock
    return lock


class MemoryService:
    """Authorizes tenant/client permissions and orchestrates Hindsight + audit logging."""

    def __init__(self, repo: WorkspaceRepository, gateway: HindsightGateway) -> None:
        self._repo = repo
        self._gateway = gateway

    async def provision_business_bank(
        self,
        business_id: UUID,
        bank_id: str,
        business_name: str,
        actor_user_id: UUID,
        industry: str | None = None,
    ) -> None:
        async with _bank_lock(bank_id):
            existing = self._repo.get_business(business_id)
            if existing is not None and getattr(existing, "bank_status", None) == "ready":
                return

            try:
                result = await self._gateway.ensure_bank(
                    bank_id=bank_id,
                    business_name=business_name,
                    industry=industry,
                )
                if not isinstance(result, dict) or result.get("success") is False or result.get("bank_id") != bank_id:
                    raise RuntimeError("Bank provisioning did not confirm the requested bank")
                self._repo.record_memory_audit(
                    business_id=business_id,
                    actor_user_id=actor_user_id,
                    operation="create_bank",
                    hindsight_bank_id=bank_id,
                    status="success",
                    request_summary=f"Provisioned memory bank for {business_name}",
                )
            except Exception as exc:
                checker = getattr(self._gateway, "check_bank", None)
                if callable(checker):
                    try:
                        remote = await checker(bank_id)
                        if isinstance(remote, dict) and remote.get("bank_id") == bank_id:
                            self._repo.record_memory_audit(
                                business_id=business_id,
                                actor_user_id=actor_user_id,
                                operation="create_bank",
                                hindsight_bank_id=bank_id,
                                status="success",
                                request_summary=f"Reconciled existing memory bank for {business_name}",
                            )
                            return
                    except Exception:
                        pass
                self._repo.record_memory_audit(
                    business_id=business_id,
                    actor_user_id=actor_user_id,
                    operation="create_bank",
                    hindsight_bank_id=bank_id,
                    status="failed",
                    request_summary=f"Provision memory bank for {business_name}",
                    error_message=type(exc).__name__,
                )
                raise

    def _authorize_client(
        self,
        ctx: WorkspaceContext,
        client_id: UUID,
        operation: str,
    ) -> ClientResponse:
        client = self._repo.get_client_for_context(ctx, client_id)
        if client is None:
            self._repo.record_memory_audit(
                business_id=ctx.business_id,
                actor_user_id=ctx.user_id,
                operation=operation,  # type: ignore[arg-type]
                hindsight_bank_id=ctx.hindsight_bank_id,
                status="denied",
                client_id=None,
                request_summary=f"Denied {operation} for unauthorized client {client_id}",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to client memory resource",
            )
        return client

    def _build_read_tags(
        self,
        ctx: WorkspaceContext,
        client_id: UUID,
        category: str | None = None,
    ) -> list[str]:
        tags = [f"client:{client_id}"]
        if category:
            tags.append(f"category:{category}")
        if ctx.role == "client":
            tags.append("portal_visible:true")
        return tags

    async def retain(
        self,
        ctx: WorkspaceContext,
        payload: MemoryRetainRequest,
        *,
        persisted: bool = False,
    ) -> MemoryRetainResponse:
        client = self._authorize_client(ctx, payload.client_id, "retain")

        if ctx.role == "client" and not (
            payload.source_type == "portal" and payload.is_shared_with_client
        ):
            self._repo.record_memory_audit(
                business_id=ctx.business_id,
                actor_user_id=ctx.user_id,
                operation="retain",
                hindsight_bank_id=ctx.hindsight_bank_id,
                status="denied",
                client_id=client.id,
                request_summary="Client role attempted non-portal or non-shared retain",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Clients may only submit shared portal interactions",
            )

        cleaned_content = sanitize_untrusted_text(payload.content)
        if not cleaned_content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Memory content cannot be empty",
            )

        occurred_at = payload.occurred_at or datetime.now(timezone.utc)
        tags = [
            f"client:{client.id}",
            f"category:{payload.category}",
            f"source:{payload.source_type}",
        ]
        if payload.interaction_id:
            tags.append(f"interaction:{payload.interaction_id}")
        if payload.is_shared_with_client:
            tags.append("portal_visible:true")
        tags.extend(sanitize_extra_tags(payload.extra_tags))

        metadata: dict[str, str] = {
            "business_id": str(ctx.business_id),
            "client_id": str(client.id),
            "client_name": client.name,
            "category": payload.category,
            "source_type": payload.source_type,
            "recorded_by": str(ctx.user_id),
            "recorded_by_role": ctx.role,
            "occurred_at": occurred_at.isoformat(),
            "shared_with_client": "true" if payload.is_shared_with_client else "false",
        }
        if payload.interaction_id:
            metadata["interaction_id"] = str(payload.interaction_id)
        if payload.document_id:
            metadata["document_id"] = str(payload.document_id)

        context_label = (
            sanitize_untrusted_text(payload.context)
            if payload.context
            else f"Client {client.name} ({payload.source_type}/{payload.category})"
        )

        try:
            res = await self._gateway.retain(
                bank_id=ctx.hindsight_bank_id,
                content=cleaned_content,
                tags=tags,
                metadata=metadata,
                timestamp=occurred_at,
                context=context_label,
                document_id=str(payload.document_id) if payload.document_id else (
                    f"interaction-{payload.interaction_id}" if persisted and payload.interaction_id else None),
            )
            op_id = getattr(res, "operation_id", None)
            items_count = int(getattr(res, "items_count", 1))
            success = bool(getattr(res, "success", True))

            audit = self._repo.record_memory_audit(
                business_id=ctx.business_id,
                actor_user_id=ctx.user_id,
                operation="retain",
                hindsight_bank_id=ctx.hindsight_bank_id,
                status="success" if success else "failed",
                client_id=client.id,
                hindsight_operation_id=str(op_id) if op_id else None,
                request_summary=f"Retained {payload.category} ({payload.source_type})",
            )
            return MemoryRetainResponse(
                success=success,
                bank_id=ctx.hindsight_bank_id,
                client_id=client.id,
                items_count=items_count,
                operation_id=str(op_id) if op_id else None,
                tags=tags,
                metadata=metadata,
                audit_id=audit.id,
            )
        except HTTPException:
            raise
        except Exception as exc:
            self._repo.record_memory_audit(
                business_id=ctx.business_id,
                actor_user_id=ctx.user_id,
                operation="retain",
                hindsight_bank_id=ctx.hindsight_bank_id,
                status="failed",
                client_id=client.id,
                request_summary=f"Retain failed for client {client.id}",
                error_message=type(exc).__name__,
            )
            logger.error("Hindsight retain failed for bank=%s", ctx.hindsight_bank_id)
            if getattr(exc, "status", None) == 402:
                raise HTTPException(402, "Hindsight credits exhausted. Contact the workspace owner.") from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to retain memory in Hindsight",
            ) from exc

    async def recall(
        self,
        ctx: WorkspaceContext,
        payload: MemoryRecallRequest,
    ) -> MemoryRecallResponse:
        client = self._authorize_client(ctx, payload.client_id, "recall")
        tags = self._build_read_tags(ctx, client.id, payload.category)
        cleaned_query = sanitize_untrusted_text(payload.query)

        try:
            res = await self._gateway.recall(
                bank_id=ctx.hindsight_bank_id,
                query=cleaned_query,
                tags=tags,
                budget=payload.budget,
                max_tokens=payload.max_tokens,
                include_source_facts=payload.include_source_facts,
            )
            raw_results = getattr(res, "results", None) or []
            evidence = [_normalize_item(item) for item in raw_results]

            audit = self._repo.record_memory_audit(
                business_id=ctx.business_id,
                actor_user_id=ctx.user_id,
                operation="recall",
                hindsight_bank_id=ctx.hindsight_bank_id,
                status="success",
                client_id=client.id,
                request_summary=f"Recall ({len(evidence)} hits)",
            )
            return MemoryRecallResponse(
                bank_id=ctx.hindsight_bank_id,
                client_id=client.id,
                query=cleaned_query,
                results=evidence,
                audit_id=audit.id,
            )
        except HTTPException:
            raise
        except Exception as exc:
            self._repo.record_memory_audit(
                business_id=ctx.business_id,
                actor_user_id=ctx.user_id,
                operation="recall",
                hindsight_bank_id=ctx.hindsight_bank_id,
                status="failed",
                client_id=client.id,
                request_summary="Recall failed",
                error_message=type(exc).__name__,
            )
            logger.error("Hindsight recall failed for bank=%s", ctx.hindsight_bank_id)
            if getattr(exc, "status", None) == 402:
                raise HTTPException(402, "Hindsight credits exhausted. Contact the workspace owner.") from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to recall memory from Hindsight",
            ) from exc

    async def reflect(
        self,
        ctx: WorkspaceContext,
        payload: MemoryReflectRequest,
    ) -> MemoryReflectResponse:
        client = self._authorize_client(ctx, payload.client_id, "reflect")
        tags = self._build_read_tags(ctx, client.id, payload.category)
        cleaned_query = sanitize_untrusted_text(payload.query)
        context_note = (
            sanitize_untrusted_text(payload.context)
            if payload.context
            else (
                f"Synthesize history for client {client.name}. "
                "Distinguish earlier preferences from current preferences and cite facts accurately."
            )
        )

        try:
            res = await self._gateway.reflect(
                bank_id=ctx.hindsight_bank_id,
                query=cleaned_query,
                tags=tags,
                budget=payload.budget,
                max_tokens=payload.max_tokens,
                context=context_note,
            )
            based_on = getattr(res, "based_on", None)
            raw_memories = getattr(based_on, "memories", None) or [] if based_on else []
            supporting = [_normalize_item(item) for item in raw_memories]
            answer_text = str(getattr(res, "text", "") or "")

            audit = self._repo.record_memory_audit(
                business_id=ctx.business_id,
                actor_user_id=ctx.user_id,
                operation="reflect",
                hindsight_bank_id=ctx.hindsight_bank_id,
                status="success",
                client_id=client.id,
                request_summary=f"Reflect ({len(supporting)} facts)",
            )
            return MemoryReflectResponse(
                bank_id=ctx.hindsight_bank_id,
                client_id=client.id,
                query=cleaned_query,
                answer=answer_text,
                supporting_memories=supporting,
                audit_id=audit.id,
            )
        except HTTPException:
            raise
        except Exception as exc:
            self._repo.record_memory_audit(
                business_id=ctx.business_id,
                actor_user_id=ctx.user_id,
                operation="reflect",
                hindsight_bank_id=ctx.hindsight_bank_id,
                status="failed",
                client_id=client.id,
                request_summary="Reflect failed",
                error_message=type(exc).__name__,
            )
            logger.error("Hindsight reflect failed for bank=%s", ctx.hindsight_bank_id)
            if getattr(exc, "status", None) == 402:
                raise HTTPException(402, "Hindsight credits exhausted. Contact the workspace owner.") from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to reflect on memories in Hindsight",
            ) from exc

    async def list_client_memories(
        self,
        ctx: WorkspaceContext,
        client_id: UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> ClientMemoryListResponse:
        client = self._authorize_client(ctx, client_id, "list")
        tags = self._build_read_tags(ctx, client.id)

        try:
            res = await self._gateway.list_memories(
                bank_id=ctx.hindsight_bank_id,
                tags=tags,
                limit=limit,
                offset=offset,
            )
            raw_items = getattr(res, "items", None) or []
            items = [_normalize_item(item) for item in raw_items]
            total = int(getattr(res, "total", len(items)))

            audit = self._repo.record_memory_audit(
                business_id=ctx.business_id,
                actor_user_id=ctx.user_id,
                operation="list",
                hindsight_bank_id=ctx.hindsight_bank_id,
                status="success",
                client_id=client.id,
                request_summary=f"Listed {len(items)} memories",
            )
            return ClientMemoryListResponse(
                bank_id=ctx.hindsight_bank_id,
                client_id=client.id,
                total=total,
                items=items,
                audit_id=audit.id,
            )
        except HTTPException:
            raise
        except Exception as exc:
            self._repo.record_memory_audit(
                business_id=ctx.business_id,
                actor_user_id=ctx.user_id,
                operation="list",
                hindsight_bank_id=ctx.hindsight_bank_id,
                status="failed",
                client_id=client.id,
                request_summary=f"List memories failed for client {client.id}",
                error_message=type(exc).__name__,
            )
            logger.error("Hindsight list_memories failed for bank=%s", ctx.hindsight_bank_id)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to list client memories from Hindsight",
            ) from exc


async def provision_bank_for_new_business(
    repo: WorkspaceRepository,
    gateway: HindsightGateway | None,
    business_id: UUID,
    bank_id: str,
    business_name: str,
    actor_user_id: UUID,
    industry: str | None = None,
) -> str:
    """The durable pending row predates this call. Audit inserts update its status."""
    if gateway is None:
        return "pending"
    service = MemoryService(repo=repo, gateway=gateway)
    try:
        await service.provision_business_bank(
            business_id=business_id,
            bank_id=bank_id,
            business_name=business_name,
            actor_user_id=actor_user_id,
            industry=industry,
        )
    except Exception as exc:
        logger.warning("Bank provisioning or audit failed: %s", type(exc).__name__)
        # If the audit transaction itself failed, the persisted state may still be pending.
        return "failed"
    return "ready"
