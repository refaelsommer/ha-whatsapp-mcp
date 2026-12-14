"""Account services shared by the dashboard, scoped listeners and workers."""
from dataclasses import dataclass
import json

from accounts import Accounts
from member_roster import MemberRoster
from invoked_approval import InvokedApprovals
from signal_lists import SignalLists
from worker_policy import parse_profiles
from worker_sessions import WorkerSessions
from workers import Workers


@dataclass(frozen=True)
class ServicesProvider:
    accounts: Accounts
    profiles: dict
    signal_lists: SignalLists
    workers: Workers
    worker_sessions: WorkerSessions
    member_roster: MemberRoster

    @classmethod
    def create(cls, root, storage, options):
        accounts = Accounts(root / 'registry', reserve_legacy=options.get('reserve_existing_accounts') is True)
        try:
            profiles = parse_profiles(options.get('worker_cloud_policies', '{}'))
        except (ValueError, TypeError, RecursionError):
            raise SystemExit('Invalid private worker cloud policies') from None
        lists = SignalLists(accounts, profiles)
        for ref in lists.base:
            profiles[ref]['signal'] = lists.signal(ref)
        approvals = InvokedApprovals(accounts, root, profiles,
            json.loads(options.get('invocation_approval_records', '{}')))
        workers = Workers(accounts, storage, profiles=profiles, approvals=approvals, signal_lists=lists)
        return cls(accounts, profiles, lists, workers, WorkerSessions(workers), MemberRoster(storage))

    def create_owner_pairing(self, options, routes, library):
        """Prepare optional owner routes before constructing the shared catalog."""
        if not options.get('owner_phone_pairing'):
            return None
        from owner_pairing import OwnerPairing
        pairing = OwnerPairing(self, json.loads(options['owner_phone_pairing']), routes, library)
        self.workers.approvals.pairing = pairing
        return pairing

    def member_projects(self, raw, forbidden):
        """Private, opt-in group bindings. Never allow the caller to supply a destination."""
        from config_json import unique_fields
        from member_projects import Binding, MemberProjects
        from project_broker import ProjectBroker
        try:
            config = json.loads(raw, object_pairs_hook=unique_fields)
            if type(config) is not dict or set(config) != {'routes', 'bindings'}:
                raise ValueError
            routes, grants = config['routes'], config['bindings']
            if type(grants) is not list or not 0 < len(grants) <= 256:
                raise ValueError
            broker = ProjectBroker(routes)
            if any(r['secret'] in forbidden for r in routes.values()):
                raise ValueError
            bindings = []
            for item in grants:
                if type(item) is not dict or type(item['kinds']) is not list:
                    raise ValueError
                bindings.append(Binding(**dict(item, kinds=tuple(item['kinds']))))
            if {b.project for b in bindings} != set(routes):
                raise ValueError
            return MemberProjects(tuple(bindings), broker)
        except (KeyError, TypeError, ValueError, RecursionError):
            raise ValueError('Invalid private member project configuration') from None

    def bind_context_sync(self, catalog):
        """The listener, monitor and dashboard share a single handoff coordinator."""
        from context_sync import Sync
        self.accounts.context_sync = catalog.context_sync = Sync(self.accounts)

    def bind_context_readers(self, options, catalog, cloud, discovery):
        """Bind scoped readers after all listener principals are known."""
        from context_service import ContextService
        from archive_client import paired_identity
        config = json.loads(options['context_service'])
        if not cloud or not discovery or not catalog.library or not getattr(self.accounts,'context_sync',None):
            raise ValueError('Both responder listeners are required')
        service = ContextService(self.accounts.context_sync,config,catalog=catalog,
                                 resolve_self=lambda ref: paired_identity(self.workers.storage,ref))
        if not service.managed:  # Scope validation only for standalone backups.
            return
        for bot,listener in [('grok',discovery),('dot',cloud)]:
            if service.owner_reader(bot) or (bot=='grok' and service.grok_mcp_readback):
                continue
            token = config['reader_tokens'][bot]
            if (any(('Bearer '+token).encode() in node.principals for node in (cloud,discovery))
                    or token==options.get('codex_cloud_token') or any(token==p.get('token') for p in self.profiles.values())):
                raise ValueError('Separate responder credential required')
            service.bind(bot,listener,token)
