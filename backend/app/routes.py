"""HTTP entry points. Writes return the response committed with their replay."""
from fastapi import APIRouter, Request, Response
from . import analytics, store, wire
from .analytics_types import AnalyticsBatch
from .errors import APIError
from .http_support import (Owner, Database, CarId, ItemId, PartId, OverrideField, Key, Revision, Confirm, ExactJSONRoute, responses)

router = APIRouter(route_class=ExactJSONRoute)
PUTNEGOTIATION_ERRORS = {
    400: wire.ErrorInvalidRequest,
    401: wire.ErrorUnauthorized,
    404: wire.ErrorNotFound,
    409: wire.ErrorIdempotencyConflict | wire.ErrorOperationInProgress | wire.ErrorReplayInvalidated | wire.ErrorRevisionConflict,
    422: wire.ErrorValidationError | wire.ErrorAmountOutOfRange,
    500: wire.ErrorInternalError,
}

PUTREPORT_ERRORS = {
    400: wire.ErrorInvalidRequest,
    401: wire.ErrorUnauthorized,
    404: wire.ErrorNotFound,
    409: wire.ErrorIdempotencyConflict | wire.ErrorOperationInProgress | wire.ErrorReplayInvalidated | wire.ErrorRevisionConflict,
    422: wire.ErrorValidationError,
    500: wire.ErrorInternalError,
}

DELETENEGOTIATION_ERRORS = {
    401: wire.ErrorUnauthorized,
    404: wire.ErrorNotFound,
    409: PUTNEGOTIATION_ERRORS[409],
    422: wire.ErrorValidationError,
    500: wire.ErrorInternalError,
}

DELETECAR_ERRORS = {
    400: wire.ErrorInvalidRequest,
    401: wire.ErrorUnauthorized,
    404: wire.ErrorNotFound,
    409: wire.ErrorIdempotencyConflict | wire.ErrorOperationInProgress | wire.ErrorReplayInvalidated | wire.ErrorRevisionConflict | wire.ErrorConfirmationRequired,
    422: wire.ErrorValidationError,
    500: wire.ErrorInternalError,
}

GETCAR_ERRORS = {
    401: wire.ErrorUnauthorized,
    404: wire.ErrorNotFound,
    422: wire.ErrorValidationError,
    500: wire.ErrorInternalError,
}

IMPORTCAR_ERRORS = {
    400: wire.ErrorInvalidRequest | wire.ErrorInvalidUrl | wire.ErrorUnsupportedSource,
    401: wire.ErrorUnauthorized,
    403: wire.ErrorSourceForbidden,
    404: wire.ErrorListingUnavailable,
    409: wire.ErrorDuplicateListing | wire.ErrorIdempotencyConflict | wire.ErrorOperationInProgress | wire.ErrorReplayInvalidated,
    422: wire.ErrorValidationError | wire.ErrorMissingPrice,
    429: wire.ErrorSourceRateLimited,
    500: wire.ErrorInternalError,
    502: wire.ErrorSourceIdentityMismatch | wire.ErrorSourceInvalidResponse,
    503: wire.ErrorSourceUnavailable,
}

LISTCARS_ERRORS = {
    401: wire.ErrorUnauthorized,
    500: wire.ErrorInternalError,
}

CREATESESSION_ERRORS = {
    400: wire.ErrorInvalidRequest,
    422: wire.ErrorValidationError,
    500: wire.ErrorInternalError,
}

def _source_command(body):
    # Keep the canonical legacy comment and distinguish omitted command fields from null.
    presence_sensitive = {"work_kind", "repair_required", "requires_remediation", "estimated_work_amount"}
    return body.model_dump(exclude=presence_sensitive - body.model_fields_set)


@router.post("/api/session", operation_id="createSession", status_code=201, response_model=wire.Session,
            responses=responses(CREATESESSION_ERRORS, 201))
def createSession(db: Database):
    return store.create_session(db)

@router.get("/api/cars", operation_id="listCars", status_code=200, response_model=list[wire.CarDetail],
            responses=responses(LISTCARS_ERRORS, 200))
def listCars(db: Database, owner: Owner):
    return store.list_cars(db, owner)

@router.post("/api/cars/import", operation_id="importCar", status_code=201, response_model=wire.CarDetail,
            responses=responses(IMPORTCAR_ERRORS, 201))
def importCar(key: Key, body: wire.ImportRequest, request: Request, db: Database, owner: Owner):
    parser = request.app.state.parser
    started = analytics.utcnow() if analytics.enabled(db) else None
    try:
        return store.import_car(db, owner, key, body.url, parser.canonicalize, parser.snapshot, started=started)[1]
    except Exception as error:
        if started is not None:
            analytics.record_import_failure(db, owner, key, started,
                                            error.code if isinstance(error, APIError) else "internal_error")
        raise


@router.post("/api/analytics/events", operation_id="recordAnalyticsEvents", status_code=204, response_model=None,
             responses=responses({
                 400: wire.ErrorInvalidRequest, 401: wire.ErrorUnauthorized, 413: wire.ErrorInvalidRequest,
                 422: wire.ErrorValidationError, 500: wire.ErrorInternalError,
             }, 204))
def recordAnalyticsEvents(body: AnalyticsBatch, db: Database, owner: Owner):
    if analytics.enabled(db) and not analytics.ingest(db, body):
        raise APIError(500, "internal_error", "Аналитические события не сохранены")
    return Response(status_code=204)

@router.get("/api/cars/{car_id}", operation_id="getCar", status_code=200, response_model=wire.CarDetail,
            responses=responses(GETCAR_ERRORS, 200))
def getCar(car_id: CarId, db: Database, owner: Owner):
    return store.get_car(db, owner, car_id)

@router.delete("/api/cars/{car_id}", operation_id="deleteCar", status_code=204, response_model=None,
            responses=responses(DELETECAR_ERRORS, 204))
def deleteCar(car_id: CarId, key: Key, revision: Revision, db: Database, owner: Owner, confirmation: Confirm = None):
    store.mutate(db, owner, key, "DELETE", "deleteCar", {'car_id': car_id},
                        {}, revision, confirmation)
    return Response(status_code=204)

@router.put("/api/cars/{car_id}/overrides/{field}", operation_id="putOverride", status_code=200, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 200))
def putOverride(car_id: CarId, field: OverrideField, key: Key, revision: Revision, body: wire.OverrideInput, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "PUT", "putOverride", {'car_id': car_id, 'field': field},
                        body.model_dump(), revision, confirmation)[1]

@router.delete("/api/cars/{car_id}/overrides/{field}", operation_id="deleteOverride", status_code=200, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 200))
def deleteOverride(car_id: CarId, field: OverrideField, key: Key, revision: Revision, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "DELETE", "deleteOverride", {'car_id': car_id, 'field': field},
                        {}, revision, confirmation)[1]

@router.put("/api/cars/{car_id}/report", operation_id="putReport", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTREPORT_ERRORS, 200))
def putReport(car_id: CarId, key: Key, revision: Revision, body: wire.ReportInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "PUT", "putReport", {'car_id': car_id},
                        body.model_dump(), revision, None)[1]

@router.delete("/api/cars/{car_id}/report", operation_id="deleteReport", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTREPORT_ERRORS, 200))
def deleteReport(car_id: CarId, key: Key, revision: Revision, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "DELETE", "deleteReport", {'car_id': car_id},
                        {}, revision, None)[1]

@router.put("/api/cars/{car_id}/negotiation", operation_id="putNegotiation", status_code=200,
            response_model=wire.CarDetail, responses=responses(PUTNEGOTIATION_ERRORS, 200))
def putNegotiation(car_id: CarId, key: Key, revision: Revision, body: wire.NegotiationInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "PUT", "putNegotiation", {'car_id': car_id},
                        body.model_dump(), revision)[1]


@router.delete("/api/cars/{car_id}/negotiation", operation_id="deleteNegotiation", status_code=200,
               response_model=wire.CarDetail, responses=responses(DELETENEGOTIATION_ERRORS, 200))
def deleteNegotiation(car_id: CarId, key: Key, revision: Revision, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "DELETE", "deleteNegotiation", {'car_id': car_id},
                        {}, revision)[1]

@router.put("/api/cars/{car_id}/legal", operation_id="putLegal", status_code=200, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 200))
def putLegal(car_id: CarId, key: Key, revision: Revision, body: wire.LegalCheckInput, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "PUT", "putLegal", {'car_id': car_id},
                        body.model_dump(), revision, confirmation)[1]

@router.put("/api/cars/{car_id}/usage", operation_id="putUsage", status_code=200, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 200))
def putUsage(car_id: CarId, key: Key, revision: Revision, body: wire.UsageCheckInput, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "PUT", "putUsage", {'car_id': car_id},
                        body.model_dump(), revision, confirmation)[1]

@router.put("/api/cars/{car_id}/accident-status", operation_id="putAccidentStatus", status_code=200, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 200))
def putAccidentStatus(car_id: CarId, key: Key, revision: Revision, body: wire.StatusInput, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "PUT", "putAccidentStatus", {'car_id': car_id},
                        body.model_dump(), revision, confirmation)[1]

@router.put("/api/cars/{car_id}/technical-status", operation_id="putTechnicalStatus", status_code=200, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 200))
def putTechnicalStatus(car_id: CarId, key: Key, revision: Revision, body: wire.StatusInput, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "PUT", "putTechnicalStatus", {'car_id': car_id},
                        body.model_dump(), revision, confirmation)[1]

@router.post("/api/cars/{car_id}/accidents", operation_id="createAccident", status_code=201, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 201))
def createAccident(car_id: CarId, key: Key, revision: Revision, body: wire.AccidentInput, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "POST", "createAccident", {'car_id': car_id},
                        body.model_dump(), revision, confirmation)[1]

@router.put("/api/cars/{car_id}/accidents/{item_id}", operation_id="updateAccident", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTREPORT_ERRORS, 200))
def updateAccident(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, body: wire.AccidentInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "PUT", "updateAccident", {'car_id': car_id, 'item_id': item_id},
                        body.model_dump(), revision, None)[1]

@router.delete("/api/cars/{car_id}/accidents/{item_id}", operation_id="deleteAccident", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTREPORT_ERRORS, 200))
def deleteAccident(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "DELETE", "deleteAccident", {'car_id': car_id, 'item_id': item_id},
                        {}, revision, None)[1]

@router.post("/api/cars/{car_id}/defects", operation_id="createDefect", status_code=201, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 201))
def createDefect(car_id: CarId, key: Key, revision: Revision, body: wire.DefectInput, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "POST", "createDefect", {'car_id': car_id},
                        _source_command(body), revision, confirmation)[1]

@router.put("/api/cars/{car_id}/defects/{item_id}", operation_id="updateDefect", status_code=200, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 200))
def updateDefect(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, body: wire.DefectInput, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "PUT", "updateDefect", {'car_id': car_id, 'item_id': item_id},
                        _source_command(body), revision, confirmation)[1]

@router.delete("/api/cars/{car_id}/defects/{item_id}", operation_id="deleteDefect", status_code=200, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 200))
def deleteDefect(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "DELETE", "deleteDefect", {'car_id': car_id, 'item_id': item_id},
                        {}, revision, confirmation)[1]

@router.post("/api/cars/{car_id}/notes", operation_id="createNote", status_code=201, response_model=wire.CarDetail,
            responses=responses(PUTREPORT_ERRORS, 201))
def createNote(car_id: CarId, key: Key, revision: Revision, body: wire.NoteInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "POST", "createNote", {'car_id': car_id},
                        body.model_dump(), revision, None)[1]

@router.put("/api/cars/{car_id}/notes/{item_id}", operation_id="updateNote", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTREPORT_ERRORS, 200))
def updateNote(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, body: wire.NoteInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "PUT", "updateNote", {'car_id': car_id, 'item_id': item_id},
                        body.model_dump(), revision, None)[1]

@router.delete("/api/cars/{car_id}/notes/{item_id}", operation_id="deleteNote", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTREPORT_ERRORS, 200))
def deleteNote(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "DELETE", "deleteNote", {'car_id': car_id, 'item_id': item_id},
                        {}, revision, None)[1]

@router.put("/api/cars/{car_id}/body/{part_id}", operation_id="putBodyPart", status_code=200, response_model=wire.CarDetail,
            responses=responses(DELETECAR_ERRORS, 200))
def putBodyPart(car_id: CarId, part_id: PartId, key: Key, revision: Revision, body: wire.BodyPartInput, db: Database, owner: Owner, confirmation: Confirm = None):
    return store.mutate(db, owner, key, "PUT", "putBodyPart", {'car_id': car_id, 'part_id': part_id},
                        _source_command(body), revision, confirmation)[1]

@router.post("/api/cars/{car_id}/expenses", operation_id="createExpense", status_code=201, response_model=wire.CarDetail,
            responses=responses(PUTNEGOTIATION_ERRORS, 201))
def createExpense(car_id: CarId, key: Key, revision: Revision, body: wire.ManualExpenseInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "POST", "createExpense", {'car_id': car_id},
                        body.model_dump(), revision, None)[1]

@router.put("/api/cars/{car_id}/expenses/{item_id}", operation_id="updateExpense", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTNEGOTIATION_ERRORS, 200))
def updateExpense(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, body: wire.ManualExpenseInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "PUT", "updateExpense", {'car_id': car_id, 'item_id': item_id},
                        body.model_dump(), revision, None)[1]

@router.delete("/api/cars/{car_id}/expenses/{item_id}", operation_id="deleteExpense", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTREPORT_ERRORS, 200))
def deleteExpense(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "DELETE", "deleteExpense", {'car_id': car_id, 'item_id': item_id},
                        {}, revision, None)[1]

@router.put("/api/cars/{car_id}/expenses/{item_id}/amount", operation_id="setExpenseAmount", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTNEGOTIATION_ERRORS, 200))
def setExpenseAmount(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, body: wire.LinkedAmountInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "PUT", "setExpenseAmount", {'car_id': car_id, 'item_id': item_id},
                        body.model_dump(), revision, None)[1]

@router.put("/api/cars/{car_id}/expenses/{item_id}/inclusion", operation_id="setExpenseInclusion", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTNEGOTIATION_ERRORS, 200))
def setExpenseInclusion(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, body: wire.InclusionInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "PUT", "setExpenseInclusion", {'car_id': car_id, 'item_id': item_id},
                        body.model_dump(), revision, None)[1]

@router.post("/api/cars/{car_id}/benefits", operation_id="createBenefit", status_code=201, response_model=wire.CarDetail,
            responses=responses(PUTNEGOTIATION_ERRORS, 201))
def createBenefit(car_id: CarId, key: Key, revision: Revision, body: wire.ManualBenefitInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "POST", "createBenefit", {'car_id': car_id},
                        body.model_dump(), revision, None)[1]

@router.put("/api/cars/{car_id}/benefits/{item_id}", operation_id="updateBenefit", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTNEGOTIATION_ERRORS, 200))
def updateBenefit(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, body: wire.ManualBenefitInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "PUT", "updateBenefit", {'car_id': car_id, 'item_id': item_id},
                        body.model_dump(), revision, None)[1]

@router.delete("/api/cars/{car_id}/benefits/{item_id}", operation_id="deleteBenefit", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTREPORT_ERRORS, 200))
def deleteBenefit(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "DELETE", "deleteBenefit", {'car_id': car_id, 'item_id': item_id},
                        {}, revision, None)[1]

@router.put("/api/cars/{car_id}/benefits/{item_id}/amount", operation_id="setBenefitAmount", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTNEGOTIATION_ERRORS, 200))
def setBenefitAmount(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, body: wire.LinkedAmountInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "PUT", "setBenefitAmount", {'car_id': car_id, 'item_id': item_id},
                        body.model_dump(), revision, None)[1]

@router.put("/api/cars/{car_id}/benefits/{item_id}/inclusion", operation_id="setBenefitInclusion", status_code=200, response_model=wire.CarDetail,
            responses=responses(PUTNEGOTIATION_ERRORS, 200))
def setBenefitInclusion(car_id: CarId, item_id: ItemId, key: Key, revision: Revision, body: wire.InclusionInput, db: Database, owner: Owner):
    return store.mutate(db, owner, key, "PUT", "setBenefitInclusion", {'car_id': car_id, 'item_id': item_id},
                        body.model_dump(), revision, None)[1]
