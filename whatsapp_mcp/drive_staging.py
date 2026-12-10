"""Access exact private Drive staging objects using an operator-authorized token."""
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://www.googleapis.com/drive/v3/files/"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class StagedFile:
    def __init__(self, file_id, folder_id, expected_size, sha256, token):
        if not all(isinstance(x, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,256}', x)
                   for x in (file_id, folder_id)):
            raise ValueError("Invalid Drive reference")
        if type(expected_size) is not int or not 0 < expected_size <= 2_000_000_000:
            raise ValueError("Invalid file size")
        if not re.fullmatch('[0-9a-f]{64}', sha256):
            raise ValueError("Invalid SHA-256")
        self.url = API + file_id
        self.folder = folder_id
        self.size = expected_size
        self.digest = sha256
        self.token = token
        self.opener = build_opener(NoRedirect())

    def request(self, query, method='GET'):
        request = Request(self.url + '?' + urlencode(query), method=method,
                          headers={'Authorization': 'Bearer ' + self.token()})
        return self.opener.open(request, timeout=60)

    def validate(self):
        with self.request({'fields': 'parents,trashed,size,sha256Checksum,mimeType,ownedByMe'}) as response:
            data = json.loads(response.read(8192))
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
            from urllib.parse import urlsplit
            parts = urlsplit(session)
            if (parts.scheme, parts.netloc, parts.path) != ('https','www.googleapis.com','/upload/drive/v3/files'):
                raise ValueError('Unexpected Drive session')
            try:
                with self.opener.open(Request(session, method='DELETE'), timeout=30) as response:
                    if response.status not in (200,204):
                        raise ValueError('Upload session cancellation unconfirmed')
            except HTTPError as error:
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
        self.verify_deleted()

    def verify_deleted(self):
        try:
            with self.request({'fields': 'id'}):
                pass
        except HTTPError as error:
            if error.code == 404:
                return
            raise
        raise ValueError("Drive file still accessible")


def access_token(credentials):
    """Refresh a dedicated Drive grant. Never follow redirects with credentials."""
    body = urlencode({key: credentials[key] for key in
                      ('client_id', 'client_secret', 'refresh_token')} |
                     {'grant_type': 'refresh_token'}).encode()
    request = Request('https://oauth2.googleapis.com/token', data=body)
    with build_opener(NoRedirect()).open(request, timeout=30) as response:
        value = json.loads(response.read(16384)).get('access_token')
    if not isinstance(value, str) or not value or not value.isascii() or not value.isprintable():
        raise ValueError('Drive access token unavailable')
    return value


def begin_upload(folder_id, size, digest, token):
    """Allocate an app-owned ID and one private upload session for Dot."""
    opener = build_opener(NoRedirect())
    headers = {'Authorization': 'Bearer ' + token()}
    with opener.open(Request(API + 'generateIds?count=1&space=drive',
                             headers=headers), timeout=30) as response:
        file_id, = json.loads(response.read(4096))['ids']
    staged = StagedFile(file_id, folder_id, size, digest, token)
    metadata = {'id': file_id, 'parents': [folder_id], 'name': 'wa-transfer-' + file_id}
    headers.update({'Content-Type': 'application/json', 'X-Upload-Content-Length': str(size),
                    'X-Upload-Content-Type': 'application/octet-stream'})
    request = Request('https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable',
                      data=json.dumps(metadata).encode(), headers=headers)
    with opener.open(request, timeout=30) as response:
        location = response.headers['Location']
    from urllib.parse import urlsplit
    parsed = urlsplit(location)
    if parsed.scheme != 'https' or parsed.netloc != 'www.googleapis.com' or not parsed.query:
        raise ValueError('Unexpected Drive upload session')
    return staged, file_id, location
