"""UTF-8 JSON decoding shared by private maintenance and observation endpoints."""
import json


def _unique_fields(pairs):
    fields = {}
    for name, value in pairs:
        if name in fields:
            raise ValueError()
        fields[name] = value
    return fields


def _reject_constant(value):
    raise ValueError()


def decode_protocol_json(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_fields,
                      parse_constant=_reject_constant)
