"""Expose explicitly bound account tools through a single MCP catalog."""
from copy import deepcopy
from dataclasses import dataclass
import re
from typing import Callable

from accounts import SLOTS
from automation_library import TOOLS as AUTOMATION_TOOLS


@dataclass(frozen=True)
class AccountEndpoint:
    """Trusted server-side account grant and its scoped MCP transport.

    The transport must independently enforce its account policy on every call.
    Never bind the unrestricted worker MCP here.
    """
    ref: str
    allowed_tools: frozenset
    list_tools: Callable
    call_tool: Callable


class CloudCatalog:
    def __init__(self, endpoints):
        self.library = None
        self.routes = {}
        self.endpoints = {}
        for endpoint in endpoints:
            if endpoint.ref not in SLOTS or endpoint.ref in self.endpoints:
                raise ValueError('Invalid or duplicate account binding')
            self.endpoints[endpoint.ref] = endpoint
            for tool in endpoint.allowed_tools:
                if not isinstance(tool, str) or not re.fullmatch('[a-z][a-z0-9_]{0,49}', tool):
                    raise ValueError('Invalid tool binding')
                self.routes[self.name(endpoint.ref, tool)] = endpoint, tool

    @staticmethod
    def name(ref, tool):
        return ref.replace('-', '_') + '__' + tool

    def list_tools(self):
        result = []
        for ref, endpoint in self.endpoints.items():
            seen = set()
            for entry in endpoint.list_tools():
                original = entry['name']
                if original not in endpoint.allowed_tools:
                    continue
                if original in seen:
                    raise ValueError('Ambiguous upstream catalog')
                seen.add(original)
                exposed = deepcopy(entry)
                exposed['name'] = self.name(ref, original)
                exposed['description'] = f'Account {ref}. ' + entry.get('description', '')
                result.append(exposed)
        if self.library:
            result.extend(deepcopy(AUTOMATION_TOOLS))
        return result

    def call_tool(self, name, arguments):
        if self.library and any(t['name'] == name for t in AUTOMATION_TOOLS):
            return self.library.call(name, arguments)
        if not isinstance(name, str) or name not in self.routes or not isinstance(arguments, dict):
            raise ValueError('Unknown or unauthorized account operation')
        endpoint, original = self.routes[name]
        # The tool name fixes the account before any user arguments reach the
        # transport. A body-supplied account selector cannot change the binding.
        if 'account' in arguments or 'account_ref' in arguments:
            raise ValueError('Conflicting account selector')
        return endpoint.call_tool(original, arguments)
