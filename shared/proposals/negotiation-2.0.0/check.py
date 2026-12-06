"""Verify the approved negotiation API and synthetic contract examples offline."""

import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import warnings

import yaml
from jsonschema import Draft4Validator, FormatChecker

with warnings.catch_warnings():
    warnings.simplefilter('ignore', DeprecationWarning)
    from jsonschema import RefResolver

PROPOSAL = Path(__file__).resolve().parent
ROOT = PROPOSAL.parents[2]
SPEC = Path('shared/openapi.yaml')
BASE = Path('shared/contracts/1.0.0/openapi.yaml')
OLD = '/api/cars/{car_id}/bargain'
NEW = '/api/cars/{car_id}/negotiation'
LIMIT = 10**12


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep=deep)
        if len(result) != len(node.value):
            raise ValueError(f'duplicate YAML key on line {node.start_mark.line + 1}')
        return result


def read_yaml(source):
    return yaml.load(source, Loader=UniqueLoader)


def candidate(base_text):
    with TemporaryDirectory(prefix='drom-negotiation-contract-') as name:
        work = Path(name)
        (work / SPEC).parent.mkdir()
        (work / SPEC).write_text(base_text, encoding='utf-8', newline='\n')
        patch = (PROPOSAL / 'openapi.patch').read_text(encoding='utf-8')
        subprocess.run(['git', 'apply', '-'], input=patch.encode('utf-8'), cwd=work, check=True)
        return (work / SPEC).read_text(encoding='utf-8')


def refs(node, root):
    if isinstance(node, dict):
        if '$ref' in node:
            pointer = node['$ref']
            assert pointer.startswith('#/'), pointer
            resolved = root
            for part in pointer[2:].split('/'):
                resolved = resolved[part.replace('~1', '/').replace('~0', '~')]
        for item in node.values():
            refs(item, root)
    elif isinstance(node, list):
        for item in node:
            refs(item, root)


def nullable_schema(node):
    if isinstance(node, list):
        return [nullable_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    result = {key: nullable_schema(val) for key, val in node.items() if key != 'nullable'}
    if node.get('nullable'):
        result['type'] = [result['type'], 'null']
    return result


def validate(data, schema, root):
    Draft4Validator(schema, resolver=RefResolver.from_schema(root),
                    format_checker=FormatChecker()).validate(data)


def verify_scope(base, draft):
    assert (base['info']['version'], draft['info']['version']) == ('1.0.0', '2.0.0')
    assert base['openapi'] == draft['openapi'] == '3.0.3'
    assert set(base) == set(draft)
    for name in set(base) - {'paths', 'components', 'info'}:
        assert base[name] == draft[name], name
    assert {path: val for path, val in base['paths'].items() if path != OLD} == {
        path: val for path, val in draft['paths'].items() if path != NEW
    }
    assert set(draft['paths'][NEW]) == {'put', 'delete'}
    for method, operation in draft['paths'][NEW].items():
        assert operation['parameters'] == base['paths'][OLD]['put']['parameters']
        assert 'confirmation_required' not in operation['responses']['409']['description']
        assert ('requestBody' in operation) == (method == 'put')
    api_components = base['components']
    new_components = draft['components']
    assert set(api_components) == set(new_components)
    for name in set(api_components) - {'schemas'}:
        assert api_components[name] == new_components[name], name
    before = api_components['schemas']
    after = new_components['schemas']
    assert {k: v for k, v in before.items() if k not in {'BargainInput', 'CarDetail', 'Economy'}} == {
        k: v for k, v in after.items() if k not in {'NegotiationInput', 'Negotiation', 'CarDetail', 'Economy'}
    }


def calculate(data):
    p, s = data['listing_price'], data['negotiated_price']
    expenses, benefits = data['expenses'], data['benefits']
    def known(items):
        return sum(item['amount'] for item in items if item['included'] and item['amount'] is not None)

    e, b = known(expenses), known(benefits)
    u = sum(item['included'] and item['amount'] is None for item in expenses)
    q = p if s is None else s
    t = p - e + b
    g = q - t
    if t <= 0:
        assessment = 'unavailable'
    elif g > 0:
        assessment = 'above'
    elif g < 0:
        assessment = 'below'
    else:
        assessment = 'equal'
    return (
        dict(listing_price=p, purchase_price=q, expenses_total=e, benefits_total=b,
             acquisition_cost=q + e, comparison_total=q + e - b, target_purchase_price=t,
             target_price_gap=g, unpriced_expense_count=u, is_provisional=u > 0,
             red_tag_amount=e, green_tag_amount=b, expense_count=len(expenses),
             benefit_count=len(benefits), included_expense_count=sum(i['included'] for i in expenses),
             included_benefit_count=sum(i['included'] for i in benefits)),
        dict(negotiated_price=s, seller_discount=None if s is None else p - s),
        dict(assessment=assessment, assessment_basis='listing' if s is None else 'seller'),
    )


def input_result(raw_body, price):
    def error(reason, field='negotiated_price', code='validation_error'):
        return dict(status=422, code=code, field=field, reason=reason)

    try:
        # Keep a lexically noninteger number distinct from an integer JSON token.
        body = json.loads(raw_body, parse_float=lambda value: value)
    except ValueError:
        return dict(status=400, code='invalid_request')
    if not isinstance(body, dict):
        return error('invalid_type', 'body')
    extra = body.keys() - {'negotiated_price'}
    if extra:
        return error('invalid_value', min(extra))
    if 'negotiated_price' not in body:
        return error('required')
    value = body['negotiated_price']
    if type(value) is not int:
        return error('invalid_integer')
    if value < 0:
        return error('invalid_negative')
    if value == 0:
        return error('out_of_range')
    if value > LIMIT:
        return error('out_of_range', code='amount_out_of_range')
    if value > price:
        return error('invalid_value')
    return dict(status=200)


def verify_examples(vectors, exchanges, root):
    schemas = root['components']['schemas']
    for case in vectors['economy']:
        economy, negotiation, assessment = calculate(case['input'])
        expected = case['expected']
        actual = economy | negotiation | assessment
        assert {k: actual[k] for k in expected} == expected, case['name']
        validate(economy, schemas['Economy'], root)
        validate(negotiation, schemas['Negotiation'], root)

    for case in vectors['validation']:
        result = input_result(case['raw_body'], case['listing_price'])
        assert result == case['expected'], case['name']
        if result['status'] == 200:
            validate(json.loads(case['raw_body']), schemas['NegotiationInput'], root)

    for row in vectors['migration']:
        p, old = row['p'], row['bargain']
        valid = 1 <= p <= LIMIT and old is not None and 0 <= old < p
        assert valid != row.get('reject', False), row['name']
        if valid:
            s = p - old if old > 0 else None
            q = p if s is None else s
            assert s == row['s'], row['name']
            assert row['a'] == (p - old) + row['e'] == q + row['e'], row['name']
            assert row['c'] == row['a'] - row['b'], row['name']

    for example in exchanges:
        request, response = example['request'], example['response']
        operation = root['paths'][NEW][request['method'].lower()]
        for parameter in operation['parameters']:
            schema = root['components']['parameters'][parameter['$ref'].split('/')[-1]]
            if schema['in'] == 'header':
                value = request['headers'][schema['name']]
                if schema['schema']['type'] == 'integer':
                    assert re.fullmatch(r'[1-9][0-9]*', value)
                    value = int(value)
                validate(value, schema['schema'], root)
            if schema['in'] == 'path':
                validate(request['path'].split('/')[3], schema['schema'], root)
        if request['method'] == 'PUT':
            validate(request['body'], operation['requestBody']['content']['application/json']['schema'], root)
        else:
            assert 'body' not in request
        wire_response = operation['responses'][str(response['status'])]
        assert response['headers']['Cache-Control'] == 'no-store'
        validate(response['body'], wire_response['content']['application/json']['schema'], root)
        if response['status'] == 200:
            car = response['body']
            assert car['id'] == request['path'].split('/')[3]
            assert car['revision'] == int(request['headers']['X-Car-Revision']) + 1
            s = request.get('body', {}).get('negotiated_price')
            economy, negotiation, _ = calculate(dict(
                listing_price=car['listing']['price'], negotiated_price=s,
                expenses=car['expenses'], benefits=car['benefits']))
            assert (car['economy'], car['negotiation']) == (economy, negotiation)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Write a copy of the validated 2.0 YAML')
    options = parser.parse_args()
    base_text = (ROOT / BASE).read_text(encoding='utf-8')
    base = read_yaml(base_text)
    draft_text = candidate(base_text)
    draft = read_yaml(draft_text)
    active_text = (ROOT / SPEC).read_text(encoding='utf-8')
    active = read_yaml(active_text)
    assert active == draft | {'info': draft['info'] | {'description': active['info']['description']}}
    specification = read_yaml((ROOT / 'tools/openapi-3.0-schema.yaml').read_text(encoding='utf-8'))
    Draft4Validator(specification, format_checker=FormatChecker()).validate(active)
    refs(active, active)
    verify_scope(base, active)
    vectors = json.loads((PROPOSAL / 'vectors.json').read_text(encoding='utf-8'))
    exchanges = json.loads((PROPOSAL / 'http-examples.json').read_text(encoding='utf-8'))
    verify_examples(vectors, exchanges, nullable_schema(active))
    if options.output:
        # Do not replace a tracked or existing YAML by accident.
        with options.output.open('x', encoding='utf-8', newline='\n') as out:
            out.write(active_text)
    print(f"OpenAPI {draft['info']['version']}: structure, references and change scope OK")
    for group, cases in vectors.items():
        print(f'{group}: {len(cases)} OK')
    print(f'HTTP examples: {len(exchanges)} OK')


if __name__ == '__main__':
    main()
