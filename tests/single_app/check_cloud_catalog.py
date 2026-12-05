from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from cloud_catalog import AccountEndpoint, CloudCatalog


class Routing(unittest.TestCase):
    def test_qualified_discovery_and_calls(self):
        calls = []
        def endpoint(ref, tools):
            return AccountEndpoint(ref, frozenset(tools),
                lambda: [{'name': t, 'inputSchema': {'type': 'object'}} for t in ['list_messages','edit_message']],
                lambda name, args: calls.append((ref, name, args)))
        catalog = CloudCatalog([endpoint('person-a',['list_messages','edit_message']),
                                endpoint('person-b',['list_messages'])])
        self.assertEqual([t['name'] for t in catalog.list_tools()],
                         ['person_a__list_messages','person_a__edit_message','person_b__list_messages'])
        for name, args in [('list_messages',{}),('person_j__list_messages',{}),
                           ('person_b__edit_message',{}),
                           ('person_a__list_messages',{'account_ref':'person-b'})]:
            with self.assertRaises(ValueError):
                catalog.call_tool(name, args)
        self.assertEqual(calls, [])
        catalog.call_tool('person_b__list_messages', {'limit': 3})
        self.assertEqual(calls, [('person-b','list_messages',{'limit': 3})])
        with self.assertRaises(ValueError):
            CloudCatalog([endpoint('person-a',[]),endpoint('person-a',[])])


if __name__ == '__main__':
    unittest.main()
