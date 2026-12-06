"""Minimal compatibility probes for Pydantic 2. Not application runtime DTOs."""
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal
import json

from pydantic import BaseModel, ConfigDict, Field, StrictInt, TypeAdapter, ValidationError, field_serializer, field_validator

FIXTURES=Path(__file__).resolve().parents[1]/'shared/fixtures'
SHARED=FIXTURES.parent
L=10**12
SAFE=2**53-1

class WireModel(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)

class SessionProbe(WireModel):
    token: str=Field(min_length=1,max_length=512)
    token_type: Literal['bearer']

class IntProbe(WireModel):
    amount: Annotated[StrictInt,Field(ge=0,le=L)] | None

class DecimalProbe(WireModel):
    value: Decimal

    @field_validator('value',mode='before')
    @classmethod
    def validate_lexically_numeric(cls, value):
        if type(value) not in (int,Decimal):
            raise ValueError('JSON number required')
        number=Decimal(value)
        if not number.is_finite() or not (0<number<=100) or number.normalize().as_tuple().exponent < -3:
            raise ValueError('Out of bounds/scale')
        return number

    @field_serializer('value',when_used='json')
    def decimal_as_number(self,value):
        return float(value)

class ConfirmProbe(WireModel):
    revision: Annotated[StrictInt,Field(ge=1,le=SAFE)]
    items: list[dict]
    before_total: StrictInt
    after_total: StrictInt | None
    confirmation_token: str=Field(min_length=1,max_length=2048)
    expires_at: str

class ConfirmationErrorProbe(WireModel):
    code: Literal['confirmation_required']
    message: str
    confirmation: ConfirmProbe

class RevisionErrorProbe(WireModel):
    code: Literal['revision_conflict']
    message: str
    current_revision: Annotated[StrictInt,Field(ge=1,le=SAFE)]

def succeeds(fn):
    try:
        fn()
    except ValidationError:
        return False
    return True

cases=json.loads((FIXTURES/'http-contract-vectors.json').read_text('utf-8'))
session_cases=[x for x in cases if x['operation']=='createSession']
for case in session_cases:
    assert succeeds(lambda:SessionProbe.model_validate(case['body']))==case['accepted'],case['case']
adapter=TypeAdapter(Annotated[ConfirmationErrorProbe|RevisionErrorProbe,Field(discriminator='code')])
error_cases=[x for x in cases if isinstance(x['body'],dict) and
             x['body'].get('code') in ('confirmation_required','revision_conflict') and
             x['operation']!='deleteReport']
for case in error_cases:
    assert succeeds(lambda:adapter.validate_python(case['body']))==case['accepted'],case['case']
integers=[
    ('{"amount":null}',True),('{"amount":0}',True),('{"amount":1000000000000}',True),('{}',False),
    ('{"amount":0.0}',False),('{"amount":1e3}',False),('{"amount":"1000"}',False),
    ('{"amount":true}',False),('{"amount":-1}',False),('{"amount":1000000000001}',False),
]
for literal,expected in integers:
    assert succeeds(lambda:IntProbe.model_validate_json(literal))==expected,literal
decimals=[
    ('{"value":2.125}',True),('{"value":3}',True),('{"value":"2.125"}',False),
    ('{"value":2.1234}',False),('{"value":101}',False),('{"value":true}',False)
]
for literal,expected in decimals:
    source=json.loads(literal,parse_float=Decimal)
    assert succeeds(lambda:DecimalProbe.model_validate(source))==expected,literal
    if expected:
        wire=json.loads(DecimalProbe.model_validate(source).model_dump_json(),parse_float=Decimal)
        assert not isinstance(wire['value'],str) and wire['value']==source['value']
print(f'PASS: Pydantic wire probes: {len(session_cases)} session, {len(error_cases)} typed 409, {len(integers)} strict money, {len(decimals)} decimal. Not application DTO/runtime.')
