"""A validator for the JSON Schema subset the schemas use: type, required, enum, minLength, maxLength,
pattern, additionalProperties: false and items. Other keywords are ignored, so keep schemas to this subset.
"""

import json
import os
import re

SCHEMA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "schema")
TYPES = {"string": str, "array": list, "object": dict, "integer": int, "boolean": bool}
_cache = {}


def load(name):
    """The schema named `name` (learning, lexicon, decision, registry)."""
    if name not in _cache:
        with open(os.path.join(SCHEMA_DIR, "%s.schema.json" % name), encoding="utf-8") as f:
            _cache[name] = json.load(f)
    return _cache[name]


def errors(value, schema, path=""):
    """[(field path, rule)] for every way value breaks schema; empty when it is valid."""
    out = []
    t = schema.get("type")
    if t and not (isinstance(value, TYPES[t]) and not (t == "integer" and isinstance(value, bool))):
        return [(path or "<record>", "type %s" % t)]
    if "enum" in schema and value not in schema["enum"]:
        out.append((path, "enum %s" % schema["enum"]))
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            out.append((path, "minLength %d" % schema["minLength"]))
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            out.append((path, "maxLength %d (got %d)" % (schema["maxLength"], len(value))))
        if "pattern" in schema and not re.search(schema["pattern"], value):
            out.append((path, "pattern %s" % schema["pattern"]))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in value:
                out.append((k if not path else "%s.%s" % (path, k), "required"))
        for k, v in value.items():
            sub = k if not path else "%s.%s" % (path, k)
            if k in props:
                out += errors(v, props[k], sub)
            elif schema.get("additionalProperties") is False:
                out.append((sub, "additionalProperties false"))
    if isinstance(value, list) and "items" in schema:
        for i, v in enumerate(value):
            out += errors(v, schema["items"], "%s[%d]" % (path, i))
    return out


def key_order(name):
    return list(load(name).get("properties", {}))
