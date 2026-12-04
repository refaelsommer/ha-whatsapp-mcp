"""Read-only prerequisite for presenting beside gateway credentials.

Never chmod, follow a data-directory link, read options, or repair permissions.
The optional panel stays unavailable if the deployment has not provisioned this
private boundary. Existing gateway services do not depend on panel readiness.
"""
import os
import stat

from cloud_maintenance_gate import MaintenanceError


def check_private_storage(path='/data', *, owner=0):
    directory=None
    try:
        if type(owner) is not int or owner<0:raise ValueError()
        directory=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        info=os.fstat(directory)
        if info.st_uid!=owner or stat.S_IMODE(info.st_mode)&0o077:raise ValueError()
        options=os.stat('options.json',dir_fd=directory,follow_symlinks=False)
        if (not stat.S_ISREG(options.st_mode) or options.st_uid!=owner or
                options.st_nlink!=1 or stat.S_IMODE(options.st_mode)&0o077):raise ValueError()
    except (OSError,ValueError,TypeError):
        raise MaintenanceError('Private gateway storage unavailable') from None
    finally:
        if directory is not None:os.close(directory)
