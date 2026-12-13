"""Read complete, size-limited HTTP response bodies before interpreting them."""
from http.client import HTTPException


class ResponseBodyError(OSError):
    """The HTTP response body cannot be used as a complete result."""


class ResponseTooLarge(ResponseBodyError):
    """The response crossed the encoded transport budget."""


def read_bounded_body(response, limit):
    # HTTPResponse.read(size) can silently return short bytes at EOF.
    # Its length attribute is the remaining length and changes during read().
    declared = getattr(response, 'length', None)
    try:
        body = response.read(limit + 1)
    except HTTPException:
        raise ResponseBodyError('Incomplete HTTP response') from None
    if len(body) > limit:
        raise ResponseTooLarge('HTTP response too large')
    if declared is not None and len(body) != declared:
        raise ResponseBodyError('Incomplete HTTP response')
    return body
