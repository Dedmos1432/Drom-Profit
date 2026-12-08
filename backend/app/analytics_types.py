"""Fixed R4 event vocabulary and client batch validation."""
from datetime import datetime
import re
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator


FEATURES = (
    "add_car", "description", "history_report", "overrides", "accidents", "legal", "usage",
    "body", "technical", "expenses", "benefits", "notes", "negotiation", "economy", "all_records",
)
EVENTS = (
    "app_opened", "session_created", "import_submitted", "import_succeeded", "import_failed",
    "feature_opened", "feature_saved",
)
ERRORS = (
    "invalid_request", "invalid_url", "unsupported_source", "source_forbidden", "listing_unavailable",
    "duplicate_listing", "missing_price", "source_rate_limited", "source_identity_mismatch",
    "source_invalid_response", "source_unavailable", "internal_error",
)
STUDY_PATTERN = r"^(pilot|study)[0-9]{2,6}$"
PARTICIPANT_PATTERN = r"^R[0-9]{2,6}$"
EVENT_ID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
TIME_PATTERN = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]{3})?Z$"
BODY_LIMIT = 8192


class ClientAnalyticsEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(pattern=EVENT_ID_PATTERN, min_length=36, max_length=36)]
    occurred_at: Annotated[str, Field(pattern=TIME_PATTERN, min_length=20, max_length=24)]
    event: Literal["app_opened", "import_submitted", "feature_opened"]
    feature: Literal[FEATURES] | None = None
    study: Annotated[str, Field(pattern=STUDY_PATTERN, max_length=11)] | None = None
    participant: Annotated[str, Field(pattern=PARTICIPANT_PATTERN, max_length=7)] | None = None

    @model_validator(mode="after")
    def check_fields(self):
        if (self.feature is not None) != (self.event == "feature_opened"):
            raise ValueError("Invalid feature")
        if self.study is not None and (self.event != "app_opened" or not re.fullmatch(STUDY_PATTERN, self.study)):
            raise ValueError("Invalid study")
        if self.participant is not None and (self.study is None or not re.fullmatch(PARTICIPANT_PATTERN, self.participant)):
            raise ValueError("Invalid participant")
        self.timestamp()
        return self

    def timestamp(self):
        return datetime.fromisoformat(self.occurred_at)


def strict_version(value):
    if type(value) is not int:
        raise ValueError("Invalid analytics version")
    return value


class AnalyticsBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Annotated[Literal[1], BeforeValidator(strict_version)]
    platform: Literal["web", "android"]
    events: Annotated[list[ClientAnalyticsEvent], Field(min_length=1, max_length=20)]
