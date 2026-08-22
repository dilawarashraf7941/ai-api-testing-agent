"""Application errors safe for HTTP boundaries."""

from pydantic import BaseModel, ConfigDict, Field


class ErrorResponse(BaseModel):
    """Public error response containing no internal details."""

    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    message: str = Field(min_length=1, max_length=500)


class AppError(Exception):
    """Expected application failure with a deliberately safe public message."""

    def __init__(self, code: str, safe_message: str, status_code: int = 400) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.status_code = status_code
