"""Strict HTTP DTOs for the MVP 3.0 wire contract."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, model_validator
from pydantic_core import PydanticCustomError


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class OriginalCharacteristics(WireModel):
    year: Annotated[int, Field(ge=1000, le=9999, json_schema_extra={'format': 'int32'})] | None
    city: Annotated[str, Field(min_length=1, max_length=200)] | None
    mileage_km: Annotated[int, Field(ge=0, le=1000000000, json_schema_extra={'format': 'int32'})] | None
    owner_count: Annotated[int, Field(ge=0, le=10000, json_schema_extra={'format': 'int32'})] | None
    body_type: Annotated[str, Field(min_length=1, max_length=500)] | None
    trim: Annotated[str, Field(min_length=1, max_length=500)] | None
    sunroof: None
    steering_side: Literal['left', 'right'] | None
    fuel_type: Annotated[str, Field(min_length=1, max_length=500)] | None
    engine_volume_l: Annotated[float, Field(gt=0, le=100, json_schema_extra={'x-max-decimal-places': 3})] | None
    power_hp: Annotated[int, Field(ge=1, le=100000, json_schema_extra={'format': 'int32'})] | None
    transmission: Annotated[str, Field(min_length=1, max_length=500)] | None
    drive_type: Annotated[str, Field(min_length=1, max_length=500)] | None


class FieldError(WireModel):
    field: Annotated[str, Field(min_length=1, max_length=200)]
    reason: Literal['invalid_negative', 'invalid_integer', 'must_be_less_than_price', 'required', 'invalid_type', 'invalid_format', 'out_of_range', 'invalid_value', 'incompatible_state']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class Characteristics(WireModel):
    year: Annotated[int, Field(ge=1000, le=9999, json_schema_extra={'format': 'int32'})] | None
    city: Annotated[str, Field(min_length=1, max_length=200)] | None
    mileage_km: Annotated[int, Field(ge=0, le=1000000000, json_schema_extra={'format': 'int32'})] | None
    owner_count: Annotated[int, Field(ge=0, le=10000, json_schema_extra={'format': 'int32'})] | None
    body_type: Annotated[str, Field(min_length=1, max_length=500)] | None
    trim: Annotated[str, Field(min_length=1, max_length=500)] | None
    sunroof: Literal['yes', 'no'] | None
    steering_side: Literal['left', 'right'] | None
    fuel_type: Annotated[str, Field(min_length=1, max_length=500)] | None
    engine_volume_l: Annotated[float, Field(gt=0, le=100, json_schema_extra={'x-max-decimal-places': 3})] | None
    power_hp: Annotated[int, Field(ge=1, le=100000, json_schema_extra={'format': 'int32'})] | None
    transmission: Annotated[str, Field(min_length=1, max_length=500)] | None
    drive_type: Annotated[str, Field(min_length=1, max_length=500)] | None


class ListingSnapshot(WireModel):
    source: Literal['drom']
    listing_id: Annotated[str, Field(min_length=4, max_length=12, pattern='^[1-9][0-9]{3,11}$')]
    listing_url: Annotated[str, Field(min_length=1, max_length=2048, pattern='^https://', json_schema_extra={'format': 'uri'})]
    fetched_at: Annotated[str, Field(pattern='Z$', json_schema_extra={'format': 'date-time'})]
    brand: Annotated[str, Field(min_length=1, max_length=200)]
    model: Annotated[str, Field(min_length=1, max_length=200)]
    price: Annotated[int, Field(ge=1, le=1000000000000, json_schema_extra={'format': 'int64'})]
    image_url: Annotated[str, Field(min_length=1, max_length=2048, pattern='^https://', json_schema_extra={'format': 'uri'})] | None
    image_urls: Annotated[list[Annotated[str, Field(min_length=1, max_length=2048, pattern='^https://', json_schema_extra={'format': 'uri'})]], Field(max_length=64, json_schema_extra={'uniqueItems': True})]
    market_valuation: Annotated[int, Field(ge=1, le=1000000000000, json_schema_extra={'format': 'int64'})] | None
    description_status: Literal['available', 'absent', 'unavailable']
    description: Annotated[str, Field(min_length=1, max_length=100000)] | None
    characteristics: OriginalCharacteristics


class ImportRequest(WireModel):
    url: Annotated[str, Field(min_length=1, max_length=2048)]


class Session(WireModel):
    token: Annotated[str, Field(min_length=1, max_length=512)]
    token_type: Literal['bearer']


class OverrideInput(WireModel):
    # Keep integer tokens as int for field-specific validation. JSON Schema number covers both.
    value: Annotated[
        Annotated[str, Field(min_length=1, max_length=500)]
        | Annotated[int, Field(ge=0, le=1_000_000_000)]
        | Annotated[float, Field(ge=0, le=1_000_000_000)],
        WithJsonSchema({"oneOf": [
            {"type": "string", "minLength": 1, "maxLength": 500},
            {"type": "number", "minimum": 0, "maximum": 1_000_000_000},
        ], "x-field-rules": "override-fields.json"}),
    ]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None = None


class OverrideYear(WireModel):
    field: Literal['year']
    value: Annotated[int, Field(ge=1000, le=9999, json_schema_extra={'format': 'int32'})]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideCity(WireModel):
    field: Literal['city']
    value: Annotated[str, Field(min_length=1, max_length=200)]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideMileageKm(WireModel):
    field: Literal['mileage_km']
    value: Annotated[int, Field(ge=0, le=1000000000, json_schema_extra={'format': 'int32'})]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideOwnerCount(WireModel):
    field: Literal['owner_count']
    value: Annotated[int, Field(ge=1, le=10000, json_schema_extra={'format': 'int32'})]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideBodyType(WireModel):
    field: Literal['body_type']
    value: Annotated[str, Field(min_length=1, max_length=500)]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideTrim(WireModel):
    field: Literal['trim']
    value: Annotated[str, Field(min_length=1, max_length=500)]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideSunroof(WireModel):
    field: Literal['sunroof']
    value: Literal['yes', 'no']
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideSteeringSide(WireModel):
    field: Literal['steering_side']
    value: Literal['left', 'right']
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideFuelType(WireModel):
    field: Literal['fuel_type']
    value: Annotated[str, Field(min_length=1, max_length=500)]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideEngineVolumeL(WireModel):
    field: Literal['engine_volume_l']
    value: Annotated[float, Field(gt=0, le=100, json_schema_extra={'x-max-decimal-places': 3})]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverridePowerHp(WireModel):
    field: Literal['power_hp']
    value: Annotated[int, Field(ge=1, le=100000, json_schema_extra={'format': 'int32'})]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideTransmission(WireModel):
    field: Literal['transmission']
    value: Annotated[str, Field(min_length=1, max_length=500)]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class OverrideDriveType(WireModel):
    field: Literal['drive_type']
    value: Annotated[str, Field(min_length=1, max_length=500)]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None

Override = OverrideYear | OverrideCity | OverrideMileageKm | OverrideOwnerCount | OverrideBodyType | OverrideTrim | OverrideSunroof | OverrideSteeringSide | OverrideFuelType | OverrideEngineVolumeL | OverridePowerHp | OverrideTransmission | OverrideDriveType

class StatusInput(WireModel):
    status: Literal['unchecked', 'clear', 'found']


class LegalCheck(WireModel):
    status: Literal['unchecked', 'clear', 'found']
    categories: Annotated[list[Literal['registration_restrictions', 'pledge', 'arrest', 'wanted', 'document_issues', 'other']], Field(max_length=6, json_schema_extra={'uniqueItems': True})]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class UsageCheck(WireModel):
    status: Literal['unchecked', 'clear', 'found']
    categories: Annotated[list[Literal['taxi', 'carsharing', 'commercial', 'driving_school', 'other']], Field(max_length=5, json_schema_extra={'uniqueItems': True})]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class AccidentInput(WireModel):
    date_or_period: Annotated[str, Field(min_length=1, max_length=200)] | None
    description: Annotated[str, Field(min_length=1, max_length=4000)] | None
    severity: Literal['minor', 'moderate', 'critical', 'unknown']


class Accident(WireModel):
    id: Annotated[str, Field(pattern='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', json_schema_extra={'format': 'uuid'})]
    date_or_period: Annotated[str, Field(min_length=1, max_length=200)] | None
    description: Annotated[str, Field(min_length=1, max_length=4000)] | None
    severity: Literal['minor', 'moderate', 'critical', 'unknown']


WorkKind = Literal["repair", "replace"]
EstimatedWorkAmount = Annotated[int, Field(ge=0, le=10**12, json_schema_extra={"format": "int64"})]


class DefectInput(WireModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None = None
    severity: Literal['minor', 'moderate', 'critical', 'unknown']
    requires_remediation: bool = Field(default_factory=lambda: True)
    estimated_work_amount: EstimatedWorkAmount | None = None


class Defect(WireModel):
    id: Annotated[str, Field(pattern='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', json_schema_extra={'format': 'uuid'})]
    title: Annotated[str, Field(min_length=1, max_length=200)]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None
    severity: Literal['minor', 'moderate', 'critical', 'unknown']
    requires_remediation: bool


class BodyPartInput(WireModel):
    model_config = ConfigDict(json_schema_extra={
        "anyOf": [{"required": ["work_kind"]}, {"required": ["repair_required"]}],
    })
    status: Literal['unchecked', 'original', 'painted', 'replaced']
    work_kind: WorkKind | None = None
    repair_required: bool = Field(default_factory=lambda: False, deprecated=True)
    estimated_work_amount: EstimatedWorkAmount | None = None
    paint_thickness_um: Annotated[float, Field(ge=0, le=100000, json_schema_extra={'x-max-decimal-places': 3})] | None
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None = None

    @model_validator(mode="after")
    def require_work_field(self):
        if self.model_fields_set.isdisjoint({"work_kind", "repair_required"}):
            raise PydanticCustomError("work_field_required", "Укажите вид работ")
        return self


class BodyPart(WireModel):
    part_id: Literal['front-bumper', 'hood', 'front-left-fender', 'front-right-fender', 'rear-left-door', 'front-right-door', 'rear-right-door', 'rear-left-fender', 'rear-right-fender', 'roof', 'trunk-lid', 'rear-bumper', 'front-left-door']
    status: Literal['unchecked', 'original', 'painted', 'replaced']
    work_kind: WorkKind | None
    repair_required: bool = Field(deprecated=True)
    paint_thickness_um: Annotated[float, Field(ge=0, le=100000, json_schema_extra={'x-max-decimal-places': 3})] | None
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class BodySummary(WireModel):
    checked_count: Annotated[int, Field(ge=0, le=13, json_schema_extra={'format': 'int32'})]
    normal_count: Annotated[int, Field(ge=0, le=13, json_schema_extra={'format': 'int32'})]
    painted_count: Annotated[int, Field(ge=0, le=13, json_schema_extra={'format': 'int32'})]
    replaced_count: Annotated[int, Field(ge=0, le=13, json_schema_extra={'format': 'int32'})]
    repair_count: Annotated[int, Field(ge=0, le=13, json_schema_extra={'format': 'int32'})]
    replacement_required_count: Annotated[int, Field(ge=0, le=13, json_schema_extra={"format": "int32"})]
    all_clear: bool


class ManualExpenseInput(WireModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    amount: Annotated[int, Field(ge=0, le=1000000000000, json_schema_extra={'format': 'int64'})] | None


class ManualBenefitInput(WireModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    amount: Annotated[int, Field(ge=0, le=1000000000000, json_schema_extra={'format': 'int64'})] | None


class LinkedAmountInput(WireModel):
    amount: Annotated[int, Field(ge=0, le=1000000000000, json_schema_extra={'format': 'int64'})] | None


class InclusionInput(WireModel):
    included: bool


class Expense(WireModel):
    id: Annotated[str, Field(pattern='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', json_schema_extra={'format': 'uuid'})]
    title: Annotated[str, Field(min_length=1, max_length=200)]
    amount: Annotated[int, Field(ge=0, le=1000000000000, json_schema_extra={'format': 'int64'})] | None
    included: bool
    origin: Literal['manual', 'technical_defect', 'body_repair']
    technical_defect_id: Annotated[str, Field(pattern='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', json_schema_extra={'format': 'uuid'})] | None
    body_part_id: Literal['front-bumper', 'hood', 'front-left-fender', 'front-right-fender', 'rear-left-door', 'front-right-door', 'rear-right-door', 'rear-left-fender', 'rear-right-fender', 'roof', 'trunk-lid', 'rear-bumper', 'front-left-door'] | None
    source_comment: Annotated[str, Field(min_length=1, max_length=4000)] | None


class Benefit(WireModel):
    id: Annotated[str, Field(pattern='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', json_schema_extra={'format': 'uuid'})]
    title: Annotated[str, Field(min_length=1, max_length=200)]
    amount: Annotated[int, Field(ge=0, le=1000000000000, json_schema_extra={'format': 'int64'})] | None
    included: bool
    origin: Literal['manual', 'automatic']
    source_key: Literal['sunroof', 'accidents_clear', 'legal_clear', 'usage_clear', 'body_clear', 'technical_clear'] | None


class NegotiationInput(WireModel):
    negotiated_price: Annotated[int, Field(ge=1, le=1000000000000, json_schema_extra={'format': 'int64'})]


class Negotiation(WireModel):
    negotiated_price: Annotated[int, Field(ge=1, le=1000000000000, json_schema_extra={'format': 'int64'})] | None
    seller_discount: Annotated[int, Field(ge=0, le=999999999999, json_schema_extra={'format': 'int64'})] | None


class ReportInput(WireModel):
    url: Annotated[str, Field(min_length=1, max_length=2048, pattern='^https?://', json_schema_extra={'format': 'uri'})]


class NoteInput(WireModel):
    title: Annotated[str, Field(min_length=1, max_length=200)] | None
    text: Annotated[str, Field(min_length=1, max_length=20000)]


class Note(WireModel):
    id: Annotated[str, Field(pattern='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', json_schema_extra={'format': 'uuid'})]
    title: Annotated[str, Field(min_length=1, max_length=200)] | None
    text: Annotated[str, Field(min_length=1, max_length=20000)]


class Economy(WireModel):
    listing_price: Annotated[int, Field(ge=1, le=1000000000000, json_schema_extra={'format': 'int64'})]
    purchase_price: Annotated[int, Field(ge=1, le=1000000000000, json_schema_extra={'format': 'int64'})]
    expenses_total: Annotated[int, Field(ge=0, le=1000000000000, json_schema_extra={'format': 'int64'})]
    acquisition_cost: Annotated[int, Field(ge=1, le=2000000000000, json_schema_extra={'format': 'int64'})]
    benefits_total: Annotated[int, Field(ge=0, le=1000000000000, json_schema_extra={'format': 'int64'})]
    comparison_total: Annotated[int, Field(ge=-999999999999, le=2000000000000, json_schema_extra={'format': 'int64'})]
    target_purchase_price: Annotated[int, Field(ge=-999999999999, le=2000000000000, json_schema_extra={'format': 'int64'})]
    target_price_gap: Annotated[int, Field(ge=-1999999999999, le=1000000000000, json_schema_extra={'format': 'int64'})]
    is_provisional: bool
    unpriced_expense_count: Annotated[int, Field(ge=0, le=2147483647, json_schema_extra={'format': 'int32'})]
    included_expense_count: Annotated[int, Field(ge=0, le=2147483647, json_schema_extra={'format': 'int32'})]
    included_benefit_count: Annotated[int, Field(ge=0, le=2147483647, json_schema_extra={'format': 'int32'})]
    expense_count: Annotated[int, Field(ge=0, le=2147483647, json_schema_extra={'format': 'int32'})]
    benefit_count: Annotated[int, Field(ge=0, le=2147483647, json_schema_extra={'format': 'int32'})]
    green_tag_amount: Annotated[int, Field(ge=0, le=1000000000000, json_schema_extra={'format': 'int64'})]
    red_tag_amount: Annotated[int, Field(ge=0, le=1000000000000, json_schema_extra={'format': 'int64'})]


class CarDetail(WireModel):
    id: Annotated[str, Field(pattern='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', json_schema_extra={'format': 'uuid'})]
    revision: Annotated[int, Field(ge=1, le=9007199254740991, json_schema_extra={'format': 'int64'})]
    created_at: Annotated[str, Field(pattern='Z$', json_schema_extra={'format': 'date-time'})]
    listing: ListingSnapshot
    effective_characteristics: Characteristics
    overrides: list[Annotated[Override, Field(discriminator="field")]]
    report_url: Annotated[str, Field(min_length=1, max_length=2048, pattern='^https?://', json_schema_extra={'format': 'uri'})] | None
    accident_status: Literal['unchecked', 'clear', 'found']
    accidents: list[Accident]
    legal: LegalCheck
    usage: UsageCheck
    technical_status: Literal['unchecked', 'clear', 'found']
    defects: list[Defect]
    body_parts: Annotated[list[BodyPart], Field(min_length=13, max_length=13)]
    body_summary: BodySummary
    expenses: list[Expense]
    benefits: list[Benefit]
    notes: list[Note]
    has_user_records: bool
    negotiation: Negotiation
    economy: Economy


class LossItem(WireModel):
    kind: Literal['accident', 'defect', 'legal_category', 'usage_category', 'inspection', 'body_part', 'expense', 'benefit', 'car']
    key: Annotated[str, Field(min_length=1, max_length=200)]
    title: Annotated[str, Field(min_length=1, max_length=500)]
    amount: Annotated[int, Field(ge=0, le=1000000000000, json_schema_extra={'format': 'int64'})] | None
    included: bool | None


class Confirmation(WireModel):
    revision: Annotated[int, Field(ge=1, le=9007199254740991, json_schema_extra={'format': 'int64'})]
    items: list[LossItem]
    before_total: Annotated[int, Field(ge=-999999999999, le=2000000000000, json_schema_extra={'format': 'int64'})]
    after_total: Annotated[int, Field(ge=-999999999999, le=2000000000000, json_schema_extra={'format': 'int64'})] | None
    confirmation_token: Annotated[str, Field(min_length=1, max_length=2048)]
    expires_at: Annotated[str, Field(pattern='Z$', json_schema_extra={'format': 'date-time'})]


class LegalCheckInput(WireModel):
    status: Literal['unchecked', 'clear', 'found']
    categories: Annotated[list[Literal['registration_restrictions', 'pledge', 'arrest', 'wanted', 'document_issues', 'other']], Field(max_length=6, json_schema_extra={'uniqueItems': True})]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None = None


class UsageCheckInput(WireModel):
    status: Literal['unchecked', 'clear', 'found']
    categories: Annotated[list[Literal['taxi', 'carsharing', 'commercial', 'driving_school', 'other']], Field(max_length=5, json_schema_extra={'uniqueItems': True})]
    comment: Annotated[str, Field(min_length=1, max_length=4000)] | None = None


class ErrorInvalidUrl(WireModel):
    code: Literal['invalid_url']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorUnsupportedSource(WireModel):
    code: Literal['unsupported_source']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorInvalidRequest(WireModel):
    code: Literal['invalid_request']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorUnauthorized(WireModel):
    code: Literal['unauthorized']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorSourceForbidden(WireModel):
    code: Literal['source_forbidden']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorListingUnavailable(WireModel):
    code: Literal['listing_unavailable']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorNotFound(WireModel):
    code: Literal['not_found']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorDuplicateListing(WireModel):
    code: Literal['duplicate_listing']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorRevisionConflict(WireModel):
    code: Literal['revision_conflict']
    message: Annotated[str, Field(min_length=1, max_length=1000)]
    current_revision: Annotated[int, Field(ge=1, le=9007199254740991, json_schema_extra={'format': 'int64'})]


class ErrorConfirmationRequired(WireModel):
    code: Literal['confirmation_required']
    message: Annotated[str, Field(min_length=1, max_length=1000)]
    confirmation: Confirmation


class ErrorIdempotencyConflict(WireModel):
    code: Literal['idempotency_conflict']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorOperationInProgress(WireModel):
    code: Literal['operation_in_progress']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorReplayInvalidated(WireModel):
    code: Literal['replay_invalidated']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorValidationError(WireModel):
    code: Literal['validation_error']
    message: Annotated[str, Field(min_length=1, max_length=1000)]
    field_errors: Annotated[list[FieldError], Field(min_length=1)]


class ErrorAmountOutOfRange(WireModel):
    code: Literal['amount_out_of_range']
    message: Annotated[str, Field(min_length=1, max_length=1000)]
    field_errors: Annotated[list[FieldError], Field(min_length=1)]


class ErrorMissingPrice(WireModel):
    code: Literal['missing_price']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorSourceRateLimited(WireModel):
    code: Literal['source_rate_limited']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorInternalError(WireModel):
    code: Literal['internal_error']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorSourceIdentityMismatch(WireModel):
    code: Literal['source_identity_mismatch']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorSourceInvalidResponse(WireModel):
    code: Literal['source_invalid_response']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorSourceUnavailable(WireModel):
    code: Literal['source_unavailable']
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class ErrorMethodNotAllowed(WireModel):
    code: Literal['method_not_allowed']
    message: Annotated[str, Field(min_length=1, max_length=1000)]
