"""Opt-in reaction read registration for an isolated cloud candidate build."""


def configure_reactions(options, cloud_ready, env):
    """Overwrite inherited flags; permission still comes from the cloud manifest.

    No credentials, recipient lists or policy files are modified. Read exposure
    requires a real boolean option and successful cloud endpoint provisioning.
    """
    enabled = cloud_ready is True and options.get('cloud_reaction_read_enabled') is True
    env['HA_DOT_REACTION_READ'] = 'true' if enabled else 'false'
    return enabled
