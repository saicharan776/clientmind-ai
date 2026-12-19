from io import BytesIO
import re
from uuid import UUID, uuid4
from zipfile import ZipFile

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile, status
from pypdf import PdfReader

from app.api.deps import (
    get_workspace_context,
    get_workspace_repo,
    require_capability,
)
from app.database.repository import WorkspaceRepository
from app.schemas.auth import WorkspaceContext
from app.schemas.communication import (
    AttachmentResponse,
    ChangeRequestCreateRequest,
    ChangeRequestResponse,
    ChangeRequestUpdateRequest,
    ChannelCreateRequest,
    ChannelResponse,
    MessageCreateRequest,
    MessageResponse,
    ReadPositionResponse,
    ReadPositionUpdateRequest,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["Communication & Attachments"])

_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
}
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _validate_attachment_binary(kind: str, data: bytes) -> None:
    if len(data) == 0 or len(data) > 5_000_000:
        raise HTTPException(status_code=413 if len(data) > 5_000_000 else 422, detail="Attachment size must be 1 byte to 5 MB")
    try:
        if kind == "txt":
            text = data.decode("utf-8-sig")
            if "\x00" in text or not text.strip():
                raise ValueError
        elif kind == "pdf":
            if not data.startswith(b"%PDF"):
                raise ValueError
            reader = PdfReader(BytesIO(data))
            if len(reader.pages) == 0 or len(reader.pages) > 60:
                raise ValueError
        elif kind == "docx":
            with ZipFile(BytesIO(data)) as archive:
                if not {"[Content_Types].xml", "word/document.xml"} <= set(archive.namelist()):
                    raise ValueError
                if any(name.lower().endswith((".bin", ".exe", ".js", ".vbs")) for name in archive.namelist()):
                    raise ValueError
                if len(archive.infolist()) > 1000 or sum(info.file_size for info in archive.infolist()) > 16_000_000:
                    raise ValueError
                if archive.testzip() is not None:
                    raise ValueError
            from docx import Document
            Document(BytesIO(data))
        else:
            raise ValueError
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Attachment must be a valid readable TXT, PDF, or DOCX file (no null bytes or corrupted headers)",
        ) from None


@router.get("/channels", response_model=list[ChannelResponse], summary="List audience-filtered project channels")
async def list_channels(
    project_id: UUID,
    ctx: WorkspaceContext = Depends(
        require_capability("messages", allow_employee=True, allow_client=True)
    ),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[ChannelResponse]:
    """Return channels inside project strictly filtered by caller audience."""
    return repo.list_project_channels(ctx, project_id)


@router.post(
    "/channels",
    response_model=ChannelResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an internal or client project channel",
)
async def create_channel(
    project_id: UUID,
    payload: ChannelCreateRequest,
    ctx: WorkspaceContext = Depends(
        require_capability("messages", allow_employee=True, allow_client=True)
    ),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ChannelResponse:
    """Create a channel; clients may only create client-audience channels."""
    return repo.create_project_channel(ctx, project_id, payload, uuid4())


@router.get(
    "/channels/{channel_id}/messages",
    response_model=list[MessageResponse],
    summary="List or search messages inside an authorized channel",
)
async def list_messages(
    project_id: UUID,
    channel_id: UUID,
    q: str | None = Query(default=None, max_length=200),
    ctx: WorkspaceContext = Depends(
        require_capability("messages", allow_employee=True, allow_client=True)
    ),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[MessageResponse]:
    """Return channel messages enforcing audience isolation on every read and search."""
    return repo.list_channel_messages(ctx, project_id, channel_id, query_text=q)


@router.post(
    "/channels/{channel_id}/messages",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send an idempotent message in an authorized channel",
)
async def send_message(
    project_id: UUID,
    channel_id: UUID,
    payload: MessageCreateRequest,
    ctx: WorkspaceContext = Depends(
        require_capability("messages", allow_employee=True, allow_client=True)
    ),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> MessageResponse:
    """Post a message deduplicated by (business_id, author, request_key)."""
    return repo.send_channel_message(ctx, project_id, channel_id, payload, uuid4())


@router.post(
    "/channels/{channel_id}/read",
    response_model=ReadPositionResponse,
    summary="Update caller's read cursor for a channel",
)
async def update_read_position(
    project_id: UUID,
    channel_id: UUID,
    payload: ReadPositionUpdateRequest,
    ctx: WorkspaceContext = Depends(
        require_capability("messages", allow_employee=True, allow_client=True)
    ),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ReadPositionResponse:
    """Persist read watermark per user/channel."""
    return repo.update_read_position(ctx, project_id, channel_id, payload.last_seq)


@router.post(
    "/channels/{channel_id}/change-requests",
    response_model=ChangeRequestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a requirement or change request inside a client channel",
)
async def create_change_request(
    project_id: UUID,
    channel_id: UUID,
    payload: ChangeRequestCreateRequest,
    ctx: WorkspaceContext = Depends(
        require_capability("messages", allow_employee=True, allow_client=True)
    ),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ChangeRequestResponse:
    """Anchor a client change/requirement request to a client-audience message."""
    return repo.create_change_request(ctx, project_id, channel_id, payload, uuid4())


@router.patch(
    "/change-requests/{channel_id}/{seq}",
    response_model=ChangeRequestResponse,
    summary="Triage or accept a client change request (company admin)",
)
async def update_change_request(
    project_id: UUID,
    channel_id: UUID,
    seq: int,
    payload: ChangeRequestUpdateRequest,
    ctx: WorkspaceContext = Depends(require_capability("projects")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ChangeRequestResponse:
    """Update change request state and optionally link resulting project task."""
    return repo.update_change_request(ctx, project_id, channel_id, seq, payload, uuid4())


@router.post(
    "/channels/{channel_id}/messages/{seq}/attachments",
    response_model=AttachmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and validate a private message attachment",
)
async def upload_attachment(
    project_id: UUID,
    channel_id: UUID,
    seq: int,
    file: UploadFile,
    ctx: WorkspaceContext = Depends(
        require_capability("messages", allow_employee=True, allow_client=True)
    ),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> AttachmentResponse:
    """Validate extension/magic/size and upload to private Storage with SHA-256."""
    data = await file.read(5_000_001)
    raw_name = (file.filename or "attachment.txt").replace("\\", "/").split("/")[-1][-200:]
    ext = raw_name.split(".")[-1].lower() if "." in raw_name else ""
    if ext not in _MEDIA_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only PDF, DOCX, and TXT attachments are permitted",
        )
    _validate_attachment_binary(ext, data)
    return repo.upload_channel_attachment(
        ctx, project_id, channel_id, seq, raw_name, ext, data, uuid4()  # type: ignore[arg-type]
    )


@router.get(
    "/attachments/{attachment_id}/download",
    summary="Download a clean verified channel attachment",
)
async def download_attachment(
    project_id: UUID,
    attachment_id: UUID,
    ctx: WorkspaceContext = Depends(require_capability("messages", allow_employee=True, allow_client=True)),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> Response:
    """Stream attachment bytes only after verifying project, channel audience, and SHA-256."""
    att, raw_bytes = repo.download_channel_attachment(ctx, project_id, attachment_id)
    safe_name = _SAFE_FILENAME_RE.sub("_", att.file_name).strip("._") or f"attachment.{att.media_type}"
    if not safe_name.lower().endswith(f".{att.media_type}"):
        safe_name = f"{safe_name}.{att.media_type}"
    return Response(
        content=raw_bytes,
        media_type=_MEDIA_TYPES[att.media_type],
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
