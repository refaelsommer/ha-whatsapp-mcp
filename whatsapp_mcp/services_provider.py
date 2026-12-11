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
