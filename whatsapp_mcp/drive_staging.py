"""Access exact private Drive staging objects using an operator-authorized token."""
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from drive_jobs import MAX_UPLOAD_BYTES
from http_response import ResponseBodyError, read_bounded_body


API = "https://www.googleapis.com/drive/v3/files/"
UPLOAD_PATH = '/upload/drive/v3/files'
UPLOAD_ENDPOINT = 'https://www.googleapis.com' + UPLOAD_PATH
CONTROL_TIMEOUT_SECONDS = 30
FILE_TIMEOUT_SECONDS = 60
ID_RESPONSE_BYTES = 4096
METADATA_RESPONSE_BYTES = 8192
TOKEN_RESPONSE_BYTES = 16384


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read_object(response, limit):
    try:
        body = read_bounded_body(response, limit)
    except ResponseBodyError as error:
        raise ValueError(str(error)) from None
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError('Invalid Drive response')
    return data


def check_upload_session(location):
    parts = urlsplit(location)
    if ((parts.scheme, parts.netloc, parts.path) != ('https', 'www.googleapis.com', UPLOAD_PATH)
            or not parts.query or parts.fragment):
        raise ValueError('Unexpected Drive upload session')


class StagedFile:
    def __init__(self, file_id, folder_id, expected_size, sha256, token, *, opener=None):
        if not all(isinstance(x, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,256}', x)
                   for x in (file_id, folder_id)):
            raise ValueError("Invalid Drive reference")
        if type(expected_size) is not int or not 0 < expected_size <= MAX_UPLOAD_BYTES:
            raise ValueError("Invalid file size")
        if not isinstance(sha256, str) or not re.fullmatch('[0-9a-f]{64}', sha256):
            raise ValueError("Invalid SHA-256")
        self.url = API + file_id
        self.folder = folder_id
        self.size = expected_size
        self.digest = sha256
        self.token = token
        self.opener = build_opener(NoRedirect()) if opener is None else opener

    def request(self, query, method='GET'):
        request = Request(self.url + '?' + urlencode(query), method=method,
                          headers={'Authorization': 'Bearer ' + self.token()})
        return self.opener.open(request, timeout=FILE_TIMEOUT_SECONDS)

    def validate(self):
        with self.request({'fields': 'parents,trashed,size,sha256Checksum,mimeType,ownedByMe'}) as response:
            data = read_object(response, METADATA_RESPONSE_BYTES)
        if (data.get('parents') != [self.folder] or data.get('trashed') is not False
                or data.get('ownedByMe') is not True or data.get('size') != str(self.size)
                or data.get('sha256Checksum') != self.digest):
            raise ValueError("Object does not match the approved staging upload")

    def open(self):
        self.validate()
        return self.request({'alt': 'media'})

    def delete(self):
        self.validate()
        with self.request({}, 'DELETE') as response:
            if response.status != 204:
                raise ValueError("Drive deletion unconfirmed")

    def close_upload(self, session):
        # A missing file alone is insufficient: a live resumable URL could recreate it.
        if session:
            check_upload_session(session)
            try:
                with self.opener.open(Request(session, method='DELETE'), timeout=CONTROL_TIMEOUT_SECONDS) as response:
                    if response.status not in (200,204):
                        raise ValueError('Upload session cancellation unconfirmed')
            except HTTPError as error:
                error.close()
                if error.code not in (404,410,499):
                    # Completed uploads may reject session cancellation. Require the
                    # exact completed file before proceeding with normal deletion.
                    self.validate()

    def discard_upload(self):
        try:
            self.delete()
        except HTTPError as error:
            if error.code != 404:
                raise
            error.close()
        self.verify_deleted()

    def verify_deleted(self):
        try:
            with self.request({'fields': 'id'}):
                pass
        except HTTPError as error:
            if error.code == 404:
                error.close()
                return
            raise
        raise ValueError("Drive file still accessible")


class DriveReauthorizationRequired(ValueError):
    pass


def access_token(credentials):
    """Refresh a dedicated Drive grant. Never follow redirects with credentials."""
    body = urlencode({key: credentials[key] for key in
                      ('client_id', 'client_secret', 'refresh_token')} |
                     {'grant_type': 'refresh_token'}).encode()
    request = Request('https://oauth2.googleapis.com/token', data=body)
    try:
        response = build_opener(NoRedirect()).open(request, timeout=CONTROL_TIMEOUT_SECONDS)
    except HTTPError as exc:
        with exc:
            if exc.code == 400 and read_object(exc, TOKEN_RESPONSE_BYTES).get('error') == 'invalid_grant':
                raise DriveReauthorizationRequired('Drive reauthorization required') from None
        raise
    with response:
        value = read_object(response, TOKEN_RESPONSE_BYTES).get('access_token')
    if not isinstance(value, str) or not value or not value.isascii() or not value.isprintable():
        raise ValueError('Drive access token unavailable')
    return value


def begin_upload(folder_id, size, digest, token):
    """Allocate an app-owned ID and one private upload session for Dot."""
    opener = build_opener(NoRedirect())
    headers = {'Authorization': 'Bearer ' + token()}
    with opener.open(Request(API + 'generateIds?count=1&space=drive',
                             headers=headers), timeout=CONTROL_TIMEOUT_SECONDS) as response:
        ids = read_object(response, ID_RESPONSE_BYTES).get('ids')
    if not isinstance(ids, list) or len(ids) != 1:
        raise ValueError('Invalid Drive file ID response')
    file_id = ids[0]
    staged = StagedFile(file_id, folder_id, size, digest, token, opener=opener)
    metadata = {'id': file_id, 'parents': [folder_id], 'name': 'wa-transfer-' + file_id}
    headers.update({'Content-Type': 'application/json', 'X-Upload-Content-Length': str(size),
                    'X-Upload-Content-Type': 'application/octet-stream'})
    request = Request(UPLOAD_ENDPOINT + '?uploadType=resumable',
                      data=json.dumps(metadata).encode(), headers=headers)
    with opener.open(request, timeout=CONTROL_TIMEOUT_SECONDS) as response:
        location = response.headers['Location']
    check_upload_session(location)
    return staged, file_id, location
