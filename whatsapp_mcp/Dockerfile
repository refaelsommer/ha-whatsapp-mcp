FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-gateway:0.0.8@sha256:184b2357d483d41b2c0bf721aea62d2db86f20565e946b200bd95697b06ca999 AS tunnel
FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-refael:0.1.56@sha256:74fb085f76b846a9c7b54d33ffe4ef38e865f786b569a6d0e5bd02baaa3c8484
ENV WA_PACKAGED_REVISION_PAIR=93fa5a8db66bf8c6cb633d014a2c65d92d48a1d3,7ef3ebc015826c6fef59d6601c38133f4e329761,8eea2107ef158d3da27aacabc0b23c9813720d57,5f0eb3b722d856157077dbebb1d77296878be0f2,d6e0054c3271d23349014d39888eaa096cd8d2f8,bc7a10c803c750e36d6f9a5576d1e1cf5a1fed7c,e36796145040c9fe984cd08ea74a95abe4ff440b:77d03a4d4e1462368af55b62b3f7ea9e2dfc4300
COPY --from=tunnel /usr/local/bin/tunnel-client /usr/local/bin/tunnel-client
RUN /usr/local/bin/tunnel-client run --help >/dev/null
RUN apk add --no-cache ffmpeg
WORKDIR /app/single
COPY media_rpc.py media_drive.py drive_delivery.py drive_staging.py /
RUN cp /cloud_provision.py /media_*.py ./
COPY booking_review.py member_responder.py member_policy.py member_picker.py drive_admin.py ./
COPY config.yaml ./config.yaml
COPY member_grok.py member_wakes.py member_review.py member_policy.py member_picker.py member_responder.py assignments.py schedule_dispatch.py invocation_timing.py voice_transcription.py whisper_client.py transcript_cache.py reaction_scope.py approval_notices.py grok_trial.py responder.py invocation_queue.py legacy_permissions.py chat_permissions.py read_requests.py codex_sends.py slack_signal.py slack_transport.py scoped_invocation.py invocation_session.py invocation_outbox.py invocation_provider.py scoped_progress.py transfer_notice.py named_archive.py named_chats.py upload_progress.py backup_dashboard.py icon.png invoked_approval.py automation_library.py automation_state.py accounts.py workers.py worker_entry.py worker_policy.py worker_signals.py worker_media.py worker_http.py signal_lists.py member_directory.py rule_controls.py action_history.py dashboard_controls.py dashboard_views.py dashboard.css dashboard.py cloud_catalog.py cloud_listener.py scoped_endpoint.py session_restore.py session_snapshot.py stage_account.py alias_restore.py register_restore.py media_restore.py profile_import.py policy_restore.py tunnel.py runtime_config.py runtime_lifecycle.py services_provider.py run.py ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python3", "/app/single/run.py"]
