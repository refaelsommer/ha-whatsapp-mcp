"""Unwired deterministic identity primitive for future exact-send reconciliation.

An identity is not a receipt and never authorizes a resend. The validated grant
fingerprint already binds account, intent, recipient, file metadata and lifetime.
Future dispatch must persist/check this ID before calling WhatsApp, and prove
that the provider actually used it. Existing jobs have no such evidence.
"""
import hashlib
import re

from media_ledger import TransferError


def planned_message_id(grant_fingerprint):
    if not isinstance(grant_fingerprint, str) or not re.fullmatch(r'[a-f0-9]{64}', grant_fingerprint):
        raise TransferError('Invalid dispatch binding')
    digest = hashlib.sha256(('ha-whatsapp-media-dispatch-v1\n'+grant_fingerprint).encode('ascii')).hexdigest()
    # Match the pinned whatsmeow web ID shape: 3EB0 plus nine hash bytes.
    return '3EB0'+digest[:18].upper()
