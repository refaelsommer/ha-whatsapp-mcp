"""Compose member review, wake delivery and restricted discovery at startup."""
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
import json

from member_grok import GrokMember
from member_responder import MemberResponder, bind_member_credentials
from member_review import MemberReview
from member_wakes import configure


@dataclass(frozen=True, repr=False)
class MemberRuntime:
    routes: dict
    shared_signals: dict
    hosted: MemberResponder | None
    local_run: Callable | None
    discovery_principals: dict
    review_configured: bool

    @property
    def wake_bots(self):
        return frozenset(self.shared_signals) | ({'grok'} if self.local_run else set())


def configure_member_runtime(root, options, services, cloud):
    accounts, profiles = services.accounts, services.profiles
    archive = services.member_roster.archive
    review_config = json.loads(options.get('member_policy_review', '{}'))
    reviewer = MemberReview(review_config) if review_config else None
    credentials = json.loads(options.get('member_responder_credentials', '{}'))
    forbidden = {options.get('codex_cloud_token'), options.get('grok_discovery_token'),
                 *(profile.get('token') for profile in profiles.values())}
    verifier_files = (root / 'grok-runtime.sha256', root / 'grok-self-trial.sha256')
    verifier_hashes = [path.read_text().strip() for path in verifier_files if path.exists()]
    projects = None
    if options.get('member_projects'):
        if 'dot' not in credentials or reviewer is None:
            raise ValueError('Member projects require isolated Dot credentials and review')
        projects = services.member_projects(options['member_projects'], forbidden | set(credentials.values())
            | {options.get('shared_cloud_token'), options.get('member_xai_key')}
            | {entry['token'] for entry in json.loads(options.get('requester_credentials','{}')).values()})
    bind_member_credentials(cloud, accounts, credentials, archive, reviewer,
                            forbidden=forbidden, verifier_hashes=verifier_hashes, projects=projects)
    signals = {ref: profile.get('signal', {}) for ref, profile in profiles.items()}
    routes = configure(json.loads(options.get('member_wake_routes', '{}')), credentials,
                       [signal.get('webhook') for signal in signals.values()])
    shared = {bot: dict(signals) for bot in credentials}
    discovery_principals = {}
    if 'grok' in credentials:
        bearer = ('Bearer ' + credentials['grok']).encode()
        discovery_principals[bearer] = cloud.principals[bearer]

    key, model_name = options.get('member_xai_key'), options.get('member_xai_model')
    dedicated_grok = 'grok' in credentials or (key and model_name)
    hosted = local_run = None
    if (root / 'grok-runtime.sha256').exists() and (options.get('member_grok_webhook_grant') or not dedicated_grok):
        # Hosted Grok judges answer scope; HA verifies the source and destination.
        hosted = MemberResponder(accounts, 'grok', cloud.catalog, archive, lambda policy, source, text: True)
        shared['grok'] = {}
    elif key and model_name:
        model = GrokMember(key, model_name)
        executor = MemberResponder(accounts, 'grok', cloud.catalog, archive, model.review)
        local_run = partial(model.run, executor)
    return MemberRuntime(routes, shared, hosted, local_run, discovery_principals,
                         any(value is not None for value in (reviewer, hosted, local_run)))
