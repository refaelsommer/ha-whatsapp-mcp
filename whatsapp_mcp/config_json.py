"""Shared JSON field validation for account configuration and migration inputs."""


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate configuration field')
    return result
