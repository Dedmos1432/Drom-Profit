"""Static contract and offline fixture checks. No application, database or network."""
from collections import Counter
from datetime import datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from math import ceil
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
import json
import re
import warnings
import xml.etree.ElementTree as ET

import yaml
from jsonschema import Draft4Validator, FormatChecker
with warnings.catch_warnings():
    warnings.simplefilter('ignore', DeprecationWarning)
    from jsonschema import RefResolver

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / 'shared'
FIXTURES = SHARED / 'fixtures'
L = 10**12
SAFE = 2**53-1

class UniqueLoader(yaml.SafeLoader):
    """Fail closed on duplicate keys that PyYAML normally accepts."""
def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f'Duplicate YAML key {key!r} on line {key_node.start_mark.line+1}')
        result[key] = loader.construct_object(value_node, deep=deep)
    return result
UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)
def load_json(path):
    return json.loads(path.read_text(encoding='utf-8'), parse_float=Decimal)
def load_fixture(name):
    return load_json(FIXTURES / (name+'.json'))
def load_yaml(path):
    return yaml.load(path.read_text(encoding='utf-8'), Loader=UniqueLoader)

api = load_yaml(SHARED / 'contracts/1.0.0/openapi.yaml')
official = load_yaml(ROOT / 'tools' / 'openapi-3.0-schema.yaml')
rules = load_json(SHARED / 'override-fields.json')
parser = load_json(SHARED / 'parser-core.schema.json')
Draft4Validator.check_schema(official)
Draft4Validator(official, format_checker=FormatChecker()).validate(api)
assert api['openapi']=='3.0.3' and api['info']['version']=='1.0.0'

def deref(document,node):
    while '$ref' in node:
        pointer=node['$ref']
        assert pointer.startswith('#/'),pointer
        node=document
        for part in pointer[2:].split('/'):
            node=node[part.replace('~1','/').replace('~0','~')]
    return node

def check_refs(document,node):
    if isinstance(node,dict):
        if '$ref' in node:
            deref(document,node)
        for value in node.values():
            check_refs(document,value)
    elif isinstance(node,list):
        for value in node:
            check_refs(document,value)

check_refs(api,api)
check_refs(parser,parser)
Draft4Validator.check_schema(parser)

def convert(node):
    if isinstance(node,list):
        return [convert(x) for x in node]
    if not isinstance(node,dict):
        return node
    out={k:convert(v) for k,v in node.items() if k!='nullable'}
    if node.get('nullable'):
        assert 'type' in out
        out['type']=[out['type'],'null']
    return out

oas_payloads=convert(api)
def valid_in(root,schema,value):
    return Draft4Validator(schema,resolver=RefResolver.from_schema(root),
                           format_checker=FormatChecker()).is_valid(value)
def valid_schema(name,value):
    return valid_in(oas_payloads,oas_payloads['components']['schemas'][name],value)

operations={}
methods=Counter()
expected_confirm={'deleteCar','putOverride','deleteOverride','putLegal','putUsage',
    'putAccidentStatus','putTechnicalStatus','createAccident','createDefect','deleteDefect','putBodyPart'}
confirm_operations=set()
for path,path_item in api['paths'].items():
    assert path.startswith('/api/')
    for verb,op in path_item.items():
        name=op['operationId']
        assert name not in operations
        operations[name]=(path,verb,op)
        methods[verb]+=1
        params=[deref(api,x) for x in op.get('parameters',[])]
        fields={(p['in'],p['name']) for p in params}
        assert len(fields)==len(params)
        assert set(re.findall(r'{([^}]+)}',path))=={p['name'] for p in params if p['in']=='path' and p['required']}
        if verb in ('post','put','delete') and name!='createSession':
            assert any(p['name']=='Idempotency-Key' and p['required'] for p in params)
            if '{car_id}' in path:
                assert any(p['name']=='X-Car-Revision' and p['required'] for p in params)
        if ('header','X-Confirmation-Token') in fields:
            confirm_operations.add(name)
        for status,r in op['responses'].items():
            assert 'Cache-Control' in r['headers']
            if status=='401': assert 'WWW-Authenticate' in r['headers']
            if status=='429': assert 'Retry-After' in r['headers'] and name=='importCar'
            if status=='204': assert 'content' not in r
        assert ('401' in op['responses'])==(name!='createSession')
        assert (op.get('security')==[])==(name=='createSession')
assert methods=={'post':7,'get':2,'put':17,'delete':8}
assert confirm_operations==expected_confirm

accepted_headers={
    'Cache-Control':'no-store','WWW-Authenticate':'Bearer'
}
def valid_response(case):
    path,verb,op=operations[case['operation']]
    r=op['responses'].get(str(case['status']))
    if r is None:
        return False
    for name,h in r['headers'].items():
        schema=deref(api,h)
        received=case['headers'].get(name)
        if schema.get('required') and received is None:
            return False
        if received is None:
            continue
        if name in accepted_headers and accepted_headers[name]!=received:
            return False
        if name=='Retry-After' and (not re.fullmatch(r'[1-9][0-9]*',received) or int(received)>SAFE):
            return False
    if str(case['status'])=='204':
        return case['body'] is None
    r=oas_payloads['paths'][path][verb]['responses'][str(case['status'])]
    return valid_in(oas_payloads,r['content']['application/json']['schema'],case['body'])
http_cases=load_fixture('http-contract-vectors')
for case in http_cases:
    assert valid_response(case)==case['accepted'],case['case']
assert set(api['components']['schemas']['Session']['required'])=={'token','token_type'}

def decimal_places(value):
    return max(0,-Decimal(str(value)).normalize().as_tuple().exponent)
def nonblank(value):
    return value is None or bool(value.strip())
def check_measurement(value):
    return value is None or decimal_places(value)<=3

field_names=list(rules['fields'])
path_fields=api['components']['parameters']['Field']['schema']['enum']
assert field_names==path_fields and len(field_names)==13
choices=api['components']['schemas']['Override']['oneOf']
assert len(choices)==13
for key,override in zip(field_names,choices,strict=True):
    assert override['properties']['field']['enum']==[key]
    assert override['properties']['value']==rules['fields'][key]['json_schema']
def override_ok(field,body,year=2026):
    if not valid_schema('OverrideInput',body):
        return False
    value=body['value']
    rule=rules['fields'][field]['json_schema']
    if not Draft4Validator(rule).is_valid(value):
        return False
    if isinstance(value,str) and not nonblank(value):
        return False
    if field=='year' and value>year:
        return False
    if field=='engine_volume_l' and not check_measurement(value):
        return False
    return nonblank(body.get('comment'))
override_cases=load_fixture('override-vectors')
assert {x['field'] for x in override_cases if x['accepted']}==set(field_names)
for case in override_cases:
    body=case['body']
    ok=override_ok(case['field'],body)
    assert ok==case['accepted'],case
    if ok:
        assert valid_schema('Override',{'field':case['field'],'value':body['value'],'comment':body.get('comment')})
    if 'expected_comment' in case:
        assert body.get('comment')==case['expected_comment']

def report_valid(url):
    if any(ord(x)<33 or ord(x)==127 for x in url) or '\\' in url:
        return False
    try:
        split=urlsplit(url)
        port=split.port
    except ValueError:
        return False
    if split.scheme not in ('http','https') or not split.hostname or split.username is not None or split.password is not None:
        return False
    host=split.hostname
    if ':' in host:
        from ipaddress import IPv6Address
        try: IPv6Address(host)
        except ValueError: return False
        return '%' not in host
    try: ascii_host=host.encode('idna').decode('ascii').rstrip('.')
    except UnicodeError: return False
    return len(ascii_host)<=253 and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',x,re.I)
                                      for x in ascii_host.split('.'))

def validation_reason(name,body,price=None):
    if name=='BargainInput':
        value=body.get('amount')
        if type(value) is not int:
            return 'invalid_integer'
        if value<0:
            return 'invalid_negative'
        if value>=price:
            return 'must_be_less_than_price'
    if name=='LinkedAmountInput':
        if 'amount' not in body:
            return 'required'
        if body['amount'] is not None and body['amount']>L:
            return 'out_of_range'
    if name=='ReportInput' and not report_valid(body['url']):
        return 'invalid_format'
    if not valid_schema(name,body):
        return 'invalid_format'
    if name=='BodyPartInput':
        if not check_measurement(body['paint_thickness_um']):
            return 'out_of_range'
        if body['status']=='unchecked' and (body['repair_required'] or body['paint_thickness_um'] is not None
                                          or body.get('comment') is not None):
            return 'incompatible_state'
    if name in ('LegalCheckInput','UsageCheckInput'):
        status=body['status']
        if (status=='found')!=bool(body['categories']) or (status=='unchecked' and body.get('comment') is not None):
            return 'incompatible_state'
    return None

validation_cases=load_fixture('validation-vectors')
for case in validation_cases:
    assert validation_reason(case['schema'],case['body'],case.get('price'))==case['expected_reason'],case

def listing_ok(snap):
    if not valid_schema('ListingSnapshot',snap):
        return False
    if not check_measurement(snap['characteristics']['engine_volume_l']):
        return False
    if not all(nonblank(snap[k]) for k in ('brand','model','description')):
        return False
    if (snap['description_status']=='available')!=(snap['description'] is not None):
        return False
    photos=snap['image_urls']
    if snap['image_url']!=(photos[0] if photos else None):
        return False
    uri=urlsplit(snap['listing_url'])
    return (snap['characteristics']['sunroof'] is None and not uri.query and not uri.fragment
            and uri.path.rsplit('/',1)[-1]==snap['listing_id']+'.html')

def canonical_ok(target):
    url=urlsplit(target['canonical_url'])
    return (not url.query and not url.fragment and url.username is None and url.password is None and url.port is None
            and url.path.endswith('/'+target['listing_id']+'.html')
            and (url.path.startswith('/demo/')==(target['provider_mode']=='demo')))

def parser_ok(name,body):
    if not valid_in(parser,parser['definitions'][name],body):
        return False
    if 'kind' not in body:
        return canonical_ok(body)
    if body['kind']=='snapshot':
        target=body['target']
        snap=body['listing']
        if not (canonical_ok(target) and listing_ok(snap) and body['provider_mode']==target['provider_mode']
                and (urlsplit(snap['listing_url']).path.startswith('/demo/')==(body['provider_mode']=='demo'))):
            return False
        return all(target[x]==snap[x] for x in ('source','listing_id'))
    return True

parser_cases=load_fixture('parser-core-vectors')
for case in parser_cases:
    assert parser_ok(case['definition'],case['body'])==case['valid'],case['case']
import_statuses=operations['importCar'][2]['responses']
for code,status in parser['x-http-error-mapping'].items():
    r=oas_payloads['paths']['/api/cars/import']['post']['responses'][str(status)]
    assert valid_in(oas_payloads,r['content']['application/json']['schema'],{'code':code,'message':'Проверка'})
assert set(map(str,parser['x-http-error-mapping'].values()))<=set(import_statuses)
snapshots=load_fixture('import-snapshots')
assert len(snapshots)==6 and len({s['listing_id'] for s in snapshots})==6
for snap in snapshots:
    assert listing_ok(snap)
    assert valid_in(parser,parser['definitions']['ListingSnapshot'],snap)

def aggregate_ok(car):
    if not valid_schema('CarDetail',car) or not listing_ok(car['listing']):
        return False
    parts=car['body_parts']
    if [p['part_id'] for p in parts]!=part_ids:
        return False
    for p in parts:
        if validation_reason('BodyPartInput',{k:v for k,v in p.items() if k!='part_id'}):
            return False
    original=car['listing']['characteristics']
    effective=dict(original)
    if len({x['field'] for x in car['overrides']})!=len(car['overrides']):
        return False
    for row in car['overrides']:
        if not override_ok(row['field'],{'value':row['value'],'comment':row['comment']}):
            return False
        effective[row['field']]=row['value']
    if effective!=car['effective_characteristics']:
        return False
    if (car['accident_status']=='found')!=bool(car['accidents']) or (car['technical_status']=='found')!=bool(car['defects']):
        return False
    if validation_reason('LegalCheckInput',car['legal']) or validation_reason('UsageCheckInput',car['usage']):
        return False
    if car['report_url'] is not None and not report_valid(car['report_url']):
        return False
    defects={x['id']:x for x in car['defects']}
    body={x['part_id']:x for x in parts}
    expenses,benefits=car['expenses'],car['benefits']
    tech_refs=[]
    body_refs=[]
    for expense in expenses:
        origin=expense['origin']
        a,b=expense['technical_defect_id'],expense['body_part_id']
        if origin=='manual':
            if a is not None or b is not None or not expense['included'] or expense['source_comment'] is not None:
                return False
        elif origin=='technical_defect':
            if a not in defects or b is not None or expense['title']!=defects[a]['title'] or expense['source_comment']!=defects[a]['comment']:
                return False
            tech_refs.append(a)
        elif origin=='body_repair':
            if b not in body or a is not None or expense['source_comment']!=body[b]['comment']:
                return False
            body_refs.append(b)
    if sorted(tech_refs)!=sorted(defects) or sorted(body_refs)!=sorted(k for k,v in body.items() if v['repair_required']):
        return False
    normal=sum(x['status']=='original' and not x['repair_required'] for x in parts)
    summary={'checked_count':sum(x['status']!='unchecked' for x in parts),'normal_count':normal,
             'painted_count':sum(x['status']=='painted' for x in parts),
             'replaced_count':sum(x['status']=='replaced' for x in parts),
             'repair_count':sum(x['repair_required'] for x in parts),'all_clear':normal==13}
    if car['body_summary']!=summary:
        return False
    desired=[]
    if effective['sunroof']=='yes':desired.append('sunroof')
    if car['accident_status']=='clear':desired.append('accidents_clear')
    if car['technical_status']=='clear':desired.append('technical_clear')
    if car['legal']['status']=='clear':desired.append('legal_clear')
    if car['usage']['status']=='clear':desired.append('usage_clear')
    if normal==13:desired.append('body_clear')
    actual=[]
    for benefit in benefits:
        if benefit['origin']=='manual':
            if benefit['source_key'] is not None or not benefit['included']:
                return False
        else:
            if benefit['source_key'] is None:
                return False
            actual.append(benefit['source_key'])
    if sorted(actual)!=sorted(desired):
        return False
    for collection in (parts,*[car[n] for n in ('accidents','defects','notes','expenses','benefits')]):
        if collection and 'id' in collection[0] and len({x['id'] for x in collection})!=len(collection):
            return False
    for items in expenses,benefits:
        if sum(x['amount'] or 0 for x in items)>L:
            return False
    P,D=car['listing']['price'],car['economy']['bargain']
    if not 0<=D<P:
        return False
    E=sum(x['amount'] or 0 for x in expenses if x['included'])
    B=sum(x['amount'] or 0 for x in benefits if x['included'])
    economy={'listing_price':P,'bargain':D,'price_after_bargain':P-D,'expenses_total':E,
        'acquisition_cost':P-D+E,'benefits_total':B,'comparison_total':P-D+E-B,
        'unpriced_expense_count':sum(x['included'] and x['amount'] is None for x in expenses),
        'included_expense_count':sum(x['included'] for x in expenses),
        'included_benefit_count':sum(x['included'] for x in benefits),
        'expense_count':len(expenses),'benefit_count':len(benefits),
        'green_tag_amount':D+B,'red_tag_amount':E}
    has_records=bool(car['overrides'] or summary['checked_count'] or
                     any(x!='unchecked' for x in (car['accident_status'],car['technical_status'],
                                                 car['legal']['status'],car['usage']['status'])) or
                     expenses or benefits or car['notes'] or D)
    return economy==car['economy'] and has_records==car['has_user_records']

part_ids=api['components']['parameters']['PartId']['schema']['enum']
cars=load_fixture('comparison-six')+[load_fixture('negative-total')]
assert len(cars)==7 and load_fixture('empty-comparison')==[]
for car,total in zip(cars,[2237000,1440000,1820000,1355000,1839000,1561000,-50000],strict=True):
    assert aggregate_ok(car),car['listing']['model']
    assert car['economy']['comparison_total']==total
    errors_before=car['economy'].copy()
    distinct_market=car['listing'].copy()
    distinct_market['market_valuation']=1
    assert aggregate_ok(dict(car,listing=distinct_market,economy=errors_before))
partial=load_fixture('import-clean-partial')
assert aggregate_ok(partial) and not partial['has_user_records'] and partial['revision']==1
cases=load_fixture('aggregate-vectors')
for case in cases:
    assert aggregate_ok(case['body'])==case['valid'],case['case']

def command_model(s):
    if s['is_retry'] and not s['within_window']:
        return 'refetch_no_automatic_send',False
    if not s['owner']:
        return 'not_found',False
    if s['phase']!='new' and not s['same_fingerprint']:
        return 'idempotency_conflict',False
    if s['phase']=='invalidated':
        return 'replay_invalidated',False
    if s['phase']=='complete':
        return ('204_replay' if s['delete'] else 'replay'),False
    if s['phase']=='pending':
        return 'operation_in_progress',False
    if not s['car_exists']:
        return 'not_found',False
    if not s['revision_matches']:
        return 'revision_conflict',False
    if s['risk'] and not s['token_valid']:
        return 'confirmation_required',False
    return 'commit',True

def fingerprint(value):
    copy=dict(value)
    body=dict(copy['body'])
    if 'field' in copy['target'] and copy['method']=='PUT':
        body.setdefault('comment',None)
    copy['body']=body
    return sha256(json.dumps(copy,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

replays=load_fixture('replay-vectors')
for case in replays['commands']:
    assert command_model(case['state'])==(case['outcome'],case['writes']),case
for key in ('same','different'):
    for row in replays['fingerprint'][key]:
        assert (fingerprint(row)==fingerprint(replays['fingerprint']['base']))==(key=='same')
for row in replays['client']:
    outcome=('keep_deleted_refetch' if row['deleted'] else
             'keep_current_refetch' if row['incoming_revision']<row['known_revision'] else 'apply')
    assert outcome==row['outcome'],row

def redis_model(c):
    if not c['live']:
        return 'local_demo'
    if not c['redis_ready']:
        return '503'
    if c['cache']=='fresh':
        return 'snapshot'
    if c['pending']:
        return '503'
    if c['cooldown_seconds']>0:
        return '429'
    if not c['lease_owner'] or c['delay_ms']>0:
        return 'wait_refetch'
    return 'request'
redis_cases=load_fixture('redis-vectors')
for c in redis_cases:
    assert redis_model(c)==c['expected'],c

def retry_after_model(case):
    header=case['header']
    now=datetime.fromisoformat(case['now'])
    if header is None:
        delay=60
    elif re.fullmatch(r'[0-9]+',header.strip()):
        delay=int(header)
    else:
        try:
            date=parsedate_to_datetime(header)
            delay=ceil((date-now).total_seconds())
        except (ValueError,TypeError):
            delay=60
    return max(1,delay,case.get('existing_seconds',0))
retry_after_cases=load_fixture('retry-after-vectors')
for case in retry_after_cases:
    assert retry_after_model(case)==case['expected'],case['case']

for path in ('Body-Full.svg','Body-Mini-Camry.svg'):
    content=(ROOT/'assets/body'/path).read_text(encoding='utf-8')
    nodes=list(ET.fromstring(content).iter())
    parts=[x.attrib['data-part-id'] for x in nodes if 'data-part-id' in x.attrib]
    ids=[x.attrib['id'] for x in nodes if 'id' in x.attrib]
    refs=re.findall(r'url\(#([^)]+)',content)+re.findall(r'(?:xlink:)?href="#([^"]+)',content)
    assert len(parts)==13 and set(parts)==set(part_ids)
    assert len(ids)==len(set(ids)) and set(refs)<=set(ids)

product=(ROOT/'docs/product-specification.md').read_text(encoding='utf-8')
assert re.findall(r'^\| (AC-\d\d) \|',product,re.M)==[f'AC-{i:02}' for i in range(1,51)]

print('PASS: official OAI OpenAPI 3.0 meta-schema, no duplicate keys, 34 operations, local refs, parameters, headers.')
print(f'PASS: {len(http_cases)} HTTP, {len(override_cases)} override, {len(validation_cases)} input, {len(cases)} aggregate and {len(parser_cases)} Parser–Core vectors.')
print('PASS: 7 economic examples, 8 CarDetail with clean import, 6 ListingSnapshot, 13 override fields, 13 SVG parts and 50 acceptance IDs.')
print(f'PASS: {len(replays["commands"])} command outcomes, {len(replays["fingerprint"]["same"])+len(replays["fingerprint"]["different"])} fingerprint, {len(replays["client"])} client and {len(redis_cases)} Redis policy vectors (static models).')
print(f'PASS: {len(retry_after_cases)} Retry-After/cooldown vectors (static model).')
print('NOT RUN by this checker: specialized OpenAPI semantic CLI, TS/Kotlin compilation, runtime Pydantic endpoints, PostgreSQL/Redis runtime tests, migrations, live import, browser, APK.')
