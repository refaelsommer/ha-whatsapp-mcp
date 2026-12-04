"""Render a synthetic SDK catalog into the generic Dot capability reference."""
import argparse
import json
from pathlib import Path


def render(catalog):
    names = [tool['name'] for tool in catalog]
    if len(names) != len(set(names)):
        raise ValueError('duplicate tool')
    lines = ['# Pinned MCP tool reference', '',
             'Generated from the real SDK catalog with synthetic backends for both accounts.',
             'Pinned upstream: `cae6b92eb3d750957beebf4b7d7f64c8033f9097`, plus this project’s patches.',
             'The full-capability profile enables optional upstream features for schema inspection only.',
             '**This is not a live authorization list.** Discover the account-qualified tools in Dot',
             'and obey the current server policy, recipient/source permissions and owner approval.',
             'Cloud grants may require arguments that the upstream schema marks optional.',
             'Use the actual runtime schema if a reviewed newer version differs.', '',
             'Exact input/output schemas and annotations: [JSON catalog](pinned-tool-catalog.json).',
             'Project job/reaction/status tools have separate contracts in the operating guide.',
             'Never infer that sending an operation twice is safe from its availability.', '',
             'Regenerate using the synthetic inventory export and `scripts/render_tool_reference.py`.', '']
    for tool in sorted(catalog, key=lambda tool: tool['name']):
        lines += ['## '+tool['name'], '', tool.get('description', ''), '',
                  '| Input | Required upstream | Schema |', '| --- | --- | --- |']
        schema = tool.get('inputSchema', {})
        required = schema.get('required', [])
        properties = schema.get('properties', {})
        if not properties:
            lines.append('| — | — | Empty object `{}` |')
        for name, value in properties.items():
            description = json.dumps(value, ensure_ascii=False, sort_keys=True).replace('|', '&#124;').replace('`', '&#96;')
            lines.append('| `'+name+'` | '+('yes' if name in required else 'no')+' | '+description+' |')
        lines += ['', 'Input schema permits extra fields: `'+str(schema.get('additionalProperties', True)).lower()+'`.', '']
    return '\n'.join(lines)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.write_text(render(json.loads(args.catalog.read_text())), encoding='utf-8')
