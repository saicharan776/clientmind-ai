from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AliasChoices, BaseModel, Field

ChannelAudience = Literal["internal", "client"]
ChangeRequestKind = Literal["requirement", "change"]
ChangeRequestState = Literal["received", "triaged", "accepted", "declined", "delivered"]
AttachmentState = Literal["quarantined", "clean", "blocked", "removed"]
DigestMode = Literal["immediate", "daily", "off"]


class ChannelCreateRequest(BaseModel):
    audience: ChannelAudience
    subject: str = Field(min_length=2, max_length=200)


class ChannelResponse(BaseModel):
    id: UUID
    business_id: UUID
    project_id: UUID
    audience: ChannelAudience
    subject: str
    unread_count: int = 0
    last_seq: int = 0


class MessageCreateRequest(BaseModel):
    body: str = Field(min_length=1, max_length=16000)
    request_key: UUID = Field(default_factory=uuid4)


class AttachmentResponse(BaseModel):
    id: UUID
    business_id: UUID
    project_id: UUID
    channel_id: UUID
    seq: int
    file_name: str
    bytes: int
    media_type: Literal["pdf", "docx", "txt"]
    sha256: str
    state: AttachmentState


class MessageResponse(BaseModel):
    business_id: UUID
    project_id: UUID
    channel_id: UUID
    audience: ChannelAudience
    seq: int
    author: UUID
    author_name: str | None = None
    body: str
    sent_at: datetime
    request_key: UUID
    attachments: list[AttachmentResponse] = Field(default_factory=list)


class ReadPositionUpdateRequest(BaseModel):
    last_seq: int = Field(ge=1)


class ReadPositionResponse(BaseModel):
    business_id: UUID
    project_id: UUID
    channel_id: UUID
    user_id: UUID
    last_seq: int
    read_at: datetime


class ChangeRequestCreateRequest(BaseModel):
    kind: ChangeRequestKind
    body: str = Field(min_length=2, max_length=16000)
    request_key: UUID = Field(default_factory=uuid4)


class ChangeRequestUpdateRequest(BaseModel):
    state: ChangeRequestState
    resulting_task: UUID | None = None


class ChangeRequestResponse(BaseModel):
    business_id: UUID
    project_id: UUID
    channel_id: UUID
    seq: int
    audience: Literal["client"] = "client"
    kind: ChangeRequestKind
    state: ChangeRequestState
    resulting_task: UUID | None = None
    version: int
    body: str | None = None


class NotificationResponse(BaseModel):
    id: UUID
    business_id: UUID
    user_id: UUID
    type: str
    title: str
    message: str = Field(validation_alias=AliasChoices("message", "body"))
    is_read: bool
    created_at: datetime


class NotificationListResponse(BaseModel):
    unread_count: int
    items: list[NotificationResponse] = Field(default_factory=list)


class NotificationPreferencesRequest(BaseModel):
    email_enabled: bool = True
    in_app_enabled: bool = True
    digest_mode: DigestMode = "immediate"


class NotificationPreferencesResponse(BaseModel):
    user_id: UUID
    email_enabled: bool
    in_app_enabled: bool
    digest_mode: DigestMode
    updated_at: datetime
