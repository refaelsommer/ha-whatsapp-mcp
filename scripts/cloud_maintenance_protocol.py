"""Wire contract shared by private maintenance participants and their controller."""
import re


PARTICIPANT_ROUTE = '/participant'
CONTROL_SOCKET_NAME = 'controller.sock'
MAX_BODY_BYTES = 4096
REQUEST_DEADLINE_SECONDS = 2
CLIENT_TIMEOUT_SECONDS = 1.5


def valid_participant_token(value):
    return type(value) is str and re.fullmatch(r'[\x21-\x7e]{32,256}', value) is not None
