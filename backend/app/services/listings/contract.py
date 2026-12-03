"""Validated values at the v1 Parser–Core boundary."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from ...wire import ListingSnapshot, WireModel
from .errors import MAX_RETRY_AFTER_SECONDS, ListingImportError

FailureCode = Literal[
    "invalid_url", "unsupported_source", "listing_unavailable", "source_unavailable",
    "source_forbidden", "missing_price", "source_rate_limited",
    "source_identity_mismatch", "source_invalid_response",
]


class CanonicalListing(WireModel):
    source: Literal["drom"] = "drom"
    provider_mode: Literal["demo", "live"]
    listing_id: Annotated[str, Field(pattern=r"^[1-9][0-9]{3,11}$")]
    canonical_url: Annotated[str, Field(min_length=1, max_length=2048, pattern=r"^https://")]


class SnapshotEnvelope(WireModel):
    kind: Literal["snapshot"] = "snapshot"
    provider_mode: Literal["demo", "live"]
    target: CanonicalListing
    listing: ListingSnapshot

    @model_validator(mode="after")
    def check_identity(self):
        target, listing = self.target, self.listing
        if (self.provider_mode, listing.source, listing.listing_id, listing.listing_url) != (
            target.provider_mode, target.source, target.listing_id, target.canonical_url
        ):
            raise ValueError("Inconsistent listing identity")
        return self


class ImportFailure(WireModel):
    kind: Literal["failure"] = "failure"
    code: FailureCode
    retry_after_seconds: Annotated[int, Field(ge=1, le=MAX_RETRY_AFTER_SECONDS)] | None = None

    @model_validator(mode="after")
    def check_retry_after(self):
        if self.code != "source_rate_limited" and "retry_after_seconds" in self.model_fields_set:
            raise ValueError("Unexpected Retry-After metadata")
        return self

    @classmethod
    def from_error(cls, error: ListingImportError):
        code = "source_invalid_response" if error.code == "parse_error" else error.code
        if code == "source_rate_limited":
            return cls(code=code, retry_after_seconds=error.retry_after_seconds)
        return cls(code=code)

    def as_dict(self):
        return self.model_dump(mode="json", exclude={"retry_after_seconds"}
                               if self.code != "source_rate_limited" else None)
