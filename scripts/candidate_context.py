"""Publish a completed candidate build directory without replacing an existing output."""
from contextlib import contextmanager
from pathlib import Path
import os
import shutil
import tempfile


# Both legacy accounts have the same source filenames; their contents retain their own defaults.
ACCOUNT_FILES = (
    'DOCS.md', 'Dockerfile', 'activity-events.patch', 'chat-aliases.patch', 'cloud-read-identity.patch',
    'cloud-write-preflight.patch', 'config.yaml', 'edit-events.patch', 'invocation-events.patch',
    'large-media-send.patch', 'media-limit-fix.patch', 'media-stream.patch', 'reply-context.patch',
    'run.py', 'slack_signal.py', 'typing.patch',
)

GATEWAY_FILES = (
    'CHANGELOG.md', 'DOCS.md', 'Dockerfile', 'config.yaml', 'dashboard.py', 'drive_delivery.py',
    'drive_jobs.py', 'drive_staging.py', 'file_send.py', 'http_response.py', 'pilot.py', 'read_config.py',
    'read_policy.py', 'run.py', 'send_ledger.py', 'synthetic.py', 'upstream.py', 'write_config.py',
    'write_policy.py', 'write_worker.py',
)

CLOUD_SCOPE_GO = (
    'account_config_root.go', 'approval_notice.go', 'cloud_authorization_status.go', 'cloud_capabilities.go',
    'cloud_endpoint.go', 'cloud_manifest.go', 'cloud_progress_edit.go', 'cloud_scope.go',
    'cloud_startup.go', 'maintenance_calls.go', 'maintenance_client.go', 'maintenance_config.go',
    'maintenance_http.go', 'maintenance_legacy.go', 'maintenance_ticket.go', 'operator_health.go',
    'operator_health_config.go', 'operator_health_server.go', 'standing_text.go', 'standing_group.go',
)

MEDIA_BRIDGE_GO = (
    'media_admission_config.go', 'media_admission_provider.go', 'media_bootstrap.go', 'media_config.go',
    'media_dispatch_identity.go', 'media_download.go', 'media_download_config.go', 'media_download_jobs.go',
    'media_download_ledger.go', 'media_download_tools.go', 'media_jobs.go', 'media_listener.go',
    'media_provider.go', 'media_reconciliation.go', 'media_reconciliation_config.go', 'media_reconciliation_handler.go',
)

MEDIA_MODULES = (
    'media_admission.py', 'media_admission_config.py', 'media_config.py', 'media_controller.py',
    'media_daemon.py', 'media_dispatch_identity.py', 'media_download_provision.py', 'media_drive.py',
    'media_ledger.py', 'media_manager.py', 'media_payload.py', 'media_provider.py', 'media_provision.py',
    'media_reconciliation.py', 'media_reconciliation_config.py', 'media_reconciliation_provision.py',
    'media_reconciliation_worker.py', 'media_reservation.py', 'media_review.py', 'media_rpc.py',
    'media_service.py', 'media_supervisor.py', 'media_upload_maintenance.py', 'media_workers.py',
)


def copy_inputs(source, destination, names):
    for name in names:
        shutil.copy2(source / name, destination / name)


@contextmanager
def candidate_context(source, output, files):
    source = Path(source).resolve()
    output = Path(output)
    if os.path.lexists(output):
        raise ValueError('Candidate output must not already exist')
    if source in output.resolve().parents:
        raise ValueError('Build the candidate outside its source directory')

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.wa-candidate-') as work:
        staged = Path(work) / 'context'
        staged.mkdir()
        copy_inputs(source, staged, files)
        yield staged
        if os.name == 'nt':
            # Windows rename refuses every existing destination, including an empty directory.
            staged.rename(output)
            return
        # POSIX rename may overwrite an empty directory. Reserve the name exclusively
        # before replacing our own empty directory with the fully assembled context.
        try:
            output.mkdir(mode=0o700)
        except FileExistsError:
            raise ValueError('Candidate output must not already exist') from None
        try:
            staged.replace(output)
        except OSError:
            try:
                output.rmdir()
            except OSError:
                pass
            raise
