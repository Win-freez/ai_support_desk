from enum import StrEnum


class TypeJobChat(StrEnum):
    GENERATE_REPLY = "generate_reply"
    SUMMARIZE_CHAT = "summarize_chat"


class StatusJobChat(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"
