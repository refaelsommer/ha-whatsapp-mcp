"""Build-time explicit account resume wiring; no runtime activation discovery."""


def wire(source,account,replace_once):
    source=source.replace('recovery_tokens=None):','recovery_tokens=None, resume_factory=None):')
    source=replace_once(source,'    recovery_service = None',
        '    recovery_service = None\n    resume_service = restarted_workers = None')
    source=replace_once(source,'from managed_runtime import wait_managed_backend, finish_managed_children',
        'from managed_runtime import wait_managed_backend, finish_managed_children, RestartedWorkers\nfrom cloud_resume_transport import ResumeServer')
    source=replace_once(source,'    from contextlib import ExitStack',
        "    if resume_factory is not None and not callable(resume_factory):raise ValueError('Invalid resume factory')\n    from contextlib import ExitStack")
    source=replace_once(source,'standby_owner=standby_owner, recovery_tokens=recovery_tokens)',
        'standby_owner=standby_owner, recovery_tokens=recovery_tokens, resume_factory=resume_factory)')
    source=replace_once(source,'        if maintenance_enabled:\n            signal.signal',
        "        if resume_factory is not None and (not maintenance_enabled or standby_requests is None or not observation_artifact):\n            raise ValueError('Resume requires owned standby and observation')\n        if maintenance_enabled:\n            signal.signal")
    source=replace_once(source,"status_directory=str(DATA / 'cloud-maintenance/observation') if observation_artifact else None)",
        "status_directory=str(DATA / 'cloud-maintenance/observation') if observation_artifact else None,\n                reviewed_restart=resume_factory is not None)")
    old=f"        media_child = MediaChild(media_owner, 'person-{account}', UID, GID, archive_enabled=env.get('HA_DOT_ARCHIVE_ENABLED') == 'true', maintenance_enabled=env.get('HA_DOT_MAINTENANCE_ENABLED') == 'true')"
    new=f"""        media_arguments = (media_owner, 'person-{account}', UID, GID)
        media_options = dict(archive_enabled=env.get('HA_DOT_ARCHIVE_ENABLED') == 'true', maintenance_enabled=env.get('HA_DOT_MAINTENANCE_ENABLED') == 'true')
        def start_media():return MediaChild(*media_arguments, **dict(media_options))
        media_child = start_media()"""
    source=replace_once(source,old,new)
    old='        proc = subprocess.Popen(\n            ["su-exec", f"{UID}:{GID}", "/usr/local/bin/whatsapp-mcp"], env=env\n        )'
    new='''        backend_command = ("su-exec", f"{UID}:{GID}", "/usr/local/bin/whatsapp-mcp")
        backend_environment = dict(env)
        def start_backend():return subprocess.Popen(list(backend_command), env=dict(backend_environment))
        proc = start_backend()'''
    source=replace_once(source,old,new)
    source=replace_once(source,'        code = wait_managed_backend(',"""        if resume_factory is not None:
            resume_service = resume_factory(controller_child, standby_requests.parent_binding())
            if type(resume_service) is not ResumeServer:raise ValueError('Invalid resume service owner')
            standby_owner.callback(resume_service.close)
            resume_service.verify_binding(standby_requests.parent_binding())
            resume_service.start();resume_service.check()
            restarted_workers = RestartedWorkers(controller_child, start_backend,
                publisher_factory=publisher_child.replacement if publisher_child is not None else None,
                media_factory=start_media)
        code = wait_managed_backend(""")
    source=source.replace('recovery_service=recovery_service)',
        'recovery_service=recovery_service, resume_service=resume_service, restarted_workers=restarted_workers)')
    return source
