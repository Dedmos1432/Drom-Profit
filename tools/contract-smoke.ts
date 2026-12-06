import type { components, operations } from './candidate-schema.generated';

type Schemas = components['schemas'];
type JSONResponse<O extends keyof operations, S extends keyof operations[O]['responses']> =
  operations[O]['responses'][S] extends { content: { 'application/json': infer T } } ? T : never;

const session: JSONResponse<'createSession', 201> = { token: 'fixture-only', token_type: 'bearer' };
// @ts-expect-error a public response does not carry an internal session ID
const oldSession: typeof session = { token: 'fixture-only', session_id: 'any' };

const city: Schemas['Override'] = { field: 'city', value: 'Владивосток', comment: null };
const sunroof: Schemas['Override'] = { field: 'sunroof', value: 'no', comment: null };
// @ts-expect-error the discriminated response rejects an arbitrary sunroof string
const invalidSunroof: Schemas['Override'] = { field: 'sunroof', value: 'maybe', comment: null };
// @ts-expect-error numeric values cannot be sent as strings in a typed override response
const invalidOwners: Schemas['Override'] = { field: 'owner_count', value: '2', comment: null };
const originalSunroof: Schemas['OriginalCharacteristics']['sunroof'] = null;
// @ts-expect-error the imported sunroof value must be null
const inventedOriginal: Schemas['OriginalCharacteristics']['sunroof'] = 'yes';

const missingAmount: Schemas['LinkedAmountInput'] = { amount: null };
const zeroAmount: Schemas['LinkedAmountInput'] = { amount: 0 };
// @ts-expect-error nullable is required
const omittedAmount: Schemas['LinkedAmountInput'] = {};

type DeleteDefect = JSONResponse<'deleteDefect', 409>;
function classify(error: DeleteDefect): number | undefined {
  switch (error.code) {
    case 'confirmation_required': return error.confirmation.revision;
    case 'revision_conflict': return error.current_revision;
    default: return undefined;
  }
}
// @ts-expect-error confirmation_required includes an authoritative confirmation
const missingPlan: DeleteDefect = { code: 'confirmation_required', message: 'confirm' };
// @ts-expect-error revision_conflict includes a concrete current revision
const missingRevision: DeleteDefect = { code: 'revision_conflict', message: 'conflict' };
type ReportConflict = JSONResponse<'deleteReport', 409>;
// @ts-expect-error removing a report never negotiates a confirmation plan
const reportConfirm: ReportConflict = { code: 'confirmation_required', message: 'confirm' };

type ConfirmHeaders = operations['deleteDefect']['parameters']['header'];
const confirmation: ConfirmHeaders = {
  'Idempotency-Key': 'e3635ced-8c95-429a-9b06-47c6d6aafe31',
  'X-Car-Revision': 1,
  'X-Confirmation-Token': 'fixture-only',
};
// @ts-expect-error the old boolean header is gone
const oldConfirmation: ConfirmHeaders = { ...confirmation, 'X-Confirm-Data-Loss': true };
const retryAfter: operations['importCar']['responses'][429]['headers']['Retry-After'] = 60;
const redisUnavailable: JSONResponse<'importCar', 503> = { code: 'source_unavailable', message: 'retry' };
