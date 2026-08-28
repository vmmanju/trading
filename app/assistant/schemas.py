from typing import Any

from pydantic import BaseModel


class AssistantRequest(BaseModel):
    user_query: str
    context: dict[str, Any] | None = None


class AssistantResponse(BaseModel):
    intent: str
    functions_called: list[str]
    explanation: str
    raw_outputs: dict[str, Any]
