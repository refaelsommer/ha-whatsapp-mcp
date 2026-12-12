"""Copy one validated Drive object into an account-local media job."""
import hashlib

from drive_jobs import PROGRESS_BUCKETS, valid_receipt

CHUNK = 256 * 1024


def stage_and_commit(source, controller, arguments, on_fetch=None):
    """Controller belongs to the authenticated account and enforces recipients.

    Replaying begin with identical metadata returns the same media job. An
    already committed or uncertain send must only be observed, never resent.
    """
    if source.size != arguments['size'] or source.digest != arguments['sha256']:
        raise ValueError('Transfer metadata mismatch')
    job = controller.begin(arguments)
    job_id = job['job']
    if job['state'] != 'receiving':
        return job
    with source.open() as stream:
        digest = hashlib.sha256()
        offset = 0
        last_bucket = 0
        while offset < source.size:
            chunk = stream.read(min(CHUNK, source.size - offset))
            if not chunk:
                raise ValueError('Incomplete Drive download')
            digest.update(chunk)
            controller.upload(job_id, offset, chunk, hashlib.sha256(chunk).hexdigest())
            offset += len(chunk)
            bucket = offset * PROGRESS_BUCKETS // source.size
            if on_fetch and bucket > last_bucket and offset < source.size:
                on_fetch(offset)
                last_bucket = bucket
        if stream.read(1) or digest.hexdigest() != source.digest:
            raise ValueError('Drive content mismatch')
    if on_fetch:
        on_fetch(source.size)
    return controller.commit(job_id)


def finish_cleanup(source, controller, job_id, *, delete_accepted=False, record_acceptance=None):
    """Cleanup is separate from dispatch so a cleanup retry cannot send again."""
    job = controller.status(job_id)
    if job.get('state') != 'succeeded' or not valid_receipt(job.get('receipt')):
        return {**job, 'drive_cleanup': 'awaiting_receipt'}
    try:
        if not delete_accepted:
            source.delete()
            if record_acceptance is not None:
                record_acceptance()
        source.verify_deleted()
    except Exception:
        return {**job, 'drive_cleanup': 'unconfirmed'}
    return {**job, 'drive_cleanup': 'deleted'}
