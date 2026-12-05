"""Compare OAS 3.0 and 3.1 schema semantics and validate real responses."""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = yaml.safe_load((ROOT / "shared/openapi.yaml").read_text())
CONTRACT_V1 = yaml.safe_load((ROOT / "shared/contracts/1.0.0/openapi.yaml").read_text())


def operations(contract):
    return {op["operationId"]: (path, method, op)
            for path, methods in contract["paths"].items() for method, op in methods.items()}


OPERATIONS = operations(CONTRACT)


def resolve(document, node):

    if "$ref" not in node:
        return node
    _, section, group, name = node["$ref"].split("/")
    return document[section][group][name]


def schema(document, node):
    """Expand component refs and normalize differences in dialect and presentation."""
    node = resolve(document, node)
    result = {k: v for k, v in node.items() if k not in {
        "title", "description", "discriminator", "nullable", "example", "examples",
    }}
    if result.get("default") is None:
        result.pop("default", None)
    if "const" in result:
        result["enum"] = [result.pop("const")]
    if result.get("exclusiveMinimum") is True:
        result["exclusiveMinimum"] = result.pop("minimum")
    if result.get("exclusiveMaximum") is True:
        result["exclusiveMaximum"] = result.pop("maximum")
    if "required" in result:
        result["required"] = sorted(result["required"])
    if "properties" in result:
        result["properties"] = {name: schema(document, child) for name, child in result["properties"].items()}
    if "items" in result:
        result["items"] = schema(document, result["items"])
    if node.get("nullable"):
        if result.get("enum") == [None]:
            return {"type": "null"}
        if "enum" in result:
            result["enum"] = [value for value in result["enum"] if value is not None]
        result = {"anyOf": [result, {"type": "null"}]}
    for key in ("oneOf", "anyOf", "allOf"):
        if key in result:
            result[key] = sorted((schema(document, child) for child in result[key]),
                                 key=lambda branch: json.dumps(branch, sort_keys=True))
    if "enum" in result:
        result["enum"] = sorted(result["enum"], key=str)
    return result


def validate_schema(spec, value, contract=CONTRACT):
    Draft202012Validator(schema(contract, spec), format_checker=FormatChecker()).validate(value)


def validate_response(operation, status, headers, body, *, contract=CONTRACT):
    spec = operations(contract)[operation][2]["responses"][str(status)]
    headers = {key.lower(): value for key, value in headers.items()}
    for name, definition in spec.get("headers", {}).items():
        definition = resolve(contract, definition)
        value = headers[name.lower()] if definition.get("required") else headers.get(name.lower())
        if definition["schema"]["type"] == "integer":
            assert re.fullmatch(r"[0-9]+", value)
            value = int(value)
        validate_schema(definition["schema"], value, contract)
    if "content" not in spec:
        assert body is None
    else:
        validate_schema(spec["content"]["application/json"]["schema"], body, contract)


class ContractHTTP:
    def __init__(self, client):
        self.client = client
        self.operations = set()

    def request(self, method, url, **kwargs):
        path = urlsplit(url).path
        operation = next(name for name, (template, verb, _) in OPERATIONS.items()
                         if verb == method.lower() and re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", template), path))
        response = self.client.request(method, url, **kwargs)
        validate_response(operation, response.status_code, response.headers,
                          response.json() if response.content else None)
        self.operations.add(operation)
        return response

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)
