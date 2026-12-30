FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-refael:0.1.68@sha256:a95dd63674dfd98eaca0a6147db50282f1173ef8ad08095403558ea9a5bb9467 AS worker
FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-gateway:0.0.8@sha256:184b2357d483d41b2c0bf721aea62d2db86f20565e946b200bd95697b06ca999 AS tunnel
FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-refael:0.1.56@sha256:74fb085f76b846a9c7b54d33ffe4ef38e865f786b569a6d0e5bd02baaa3c8484
# Upgrade only the shared native worker. Keep the existing Python provisioning and runtime.
COPY --from=worker /usr/local/bin/whatsapp-mcp /usr/local/bin/whatsapp-mcp
ENV WA_PACKAGED_REVISION_PAIR=93fa5a8db66bf8c6cb633d014a2c65d92d48a1d3,7ef3ebc015826c6fef59d6601c38133f4e329761,8eea2107ef158d3da27aacabc0b23c9813720d57,5f0eb3b722d856157077dbebb1d77296878be0f2,d6e0054c3271d23349014d39888eaa096cd8d2f8,bc7a10c803c750e36d6f9a5576d1e1cf5a1fed7c,e36796145040c9fe984cd08ea74a95abe4ff440b,77d03a4d4e1462368af55b62b3f7ea9e2dfc4300,099de2c686587aeeeb90a04c75c16fbdb7dfc5e5,ee3f31db743b061f83377e258f579438b16e6583,2deae70eb2a872c21b60c151d40abcd8de13bcb4,41b5670785a6ce36ec4e4ad22309aac234ee1dd6,b1543fd4a9a777dad24f2aa6ae7c28075430c19d,6405867e95aeb8eebeede0b35194a07e8538a576,636d0d3dad1394c09ed3c25ff683abc9d80a6fda,1e524112c58fd5e247908b42cd483df971960f64:159e36727d7217ad530643a8f2917ddeee69accd
# The worker embeds CloudBuildRevision via -ldflags. Reject stale manifest targets before shipping.
RUN python3 -c 'import mmap, os, sys; rev=os.environ["WA_PACKAGED_REVISION_PAIR"].split(":")[1].encode(); f=open("/usr/local/bin/whatsapp-mcp", "rb"); sys.exit(0 if len(rev)==40 and mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ).find(rev)>=0 else "Worker policy revision does not match binary")'
COPY --from=tunnel /usr/local/bin/tunnel-client /usr/local/bin/tunnel-client
RUN /usr/local/bin/tunnel-client run --help >/dev/null
RUN apk add --no-cache ffmpeg
WORKDIR /app/single
COPY locales/ ./locales/
COPY translation.py audio_check.ogg audio_check_wide.ogg ./
COPY --from=worker /media_admission.py /media_controller.py /media_manager.py /media_ledger.py /media_provider.py /
COPY media_rpc.py media_service.py media_workers.py media_drive.py drive_delivery.py drive_staging.py drive_jobs.py http_response.py /
RUN cp /cloud_provision.py /media_*.py ./
COPY account_inventory.py context_accounts.py context_sync.py context_repository.py context_transport.py sync_view_model.py context_service.py context_audit.py context_health.py context_alerts.py snapshot_history.py snapshot_restore.py dashboard_snapshots.py context_readback.py context_handoff.py context_merge.py context_v5.sql owner_phone_policy.py sync_views.py owner_pairing.py accounts.py account_admin.py account_delegation.py account_detail.py account_overview.py account_settings_views.py action_history.py alias_restore.py archive_client.py \
     approval_notice_client.py approval_notices.py assignment_notices.py assignments.py automation_library.py automation_schema.py automation_snapshot.py automation_state.py \
     backup_dashboard.py backup_files.py backup_repository.py booking_review.py chat_alias.py chat_registration.py chat_payloads.py chat_permissions.py chat_permission_views.py permission_directory.py cloud_catalog.py \
     cloud_listener.py tool_failures.py codex_sends.py config.yaml config_json.py dashboard.css \
     dashboard.py dashboard_confirmations.py dashboard_controls.py dashboard_forms.py dashboard_language.py dashboard_layout.py dashboard_members.py dashboard_permissions.py dashboard_queues.py dashboard_responder.py dashboard_views.py drive_admin.py drive_jobs.py \
     finish_repository.py grok_runtime.py grok_trial.py icon.png invocation_outbox.py invocation_provider.py \
     invocation_feedback.py invocation_removal.py invocation_steer.py invocation_text.py live_steer.py invocation_identity.py invocation_queue.py invocation_session.py invocation_timing.py invoked_approval.py keyed_locks.py \
     legacy_permissions.py media_restore.py member_admission.py member_context.py member_history.py member_contract.py member_directory.py member_grok.py \
     member_picker.py member_roster.py member_policy.py member_responder.py member_steer.py member_review.py member_runtime.py \
     member_wakes.py active_chats.py archive_search.py search_scope.py search_sql.py history_search.py named_archive.py message_options.py message_insights.py named_chat_catalog.py named_chat_reads.py named_chat_writes.py named_chats.py policy_restore.py \
     profile_import.py queue_views.py reaction_scope.py read_requests.py register_restore.py registry_schema.py owner_requests.py request_resume.py group_creation.py image_finish.py owner_chat_adapter.py owner_request_guard.py \
     responder.py responder_context.py responder_settings_views.py responder_transport.py rule_controls.py run.py runtime_config.py \
     runtime_lifecycle.py schedule_dispatch.py scoped_client.py scoped_endpoint.py scoped_invocation.py \
     scoped_progress.py services_provider.py session_restore.py session_snapshot.py \
     signal_lists.py trigger_policy.py trigger_requests.py watch_registry.py slack_signal.py slack_transport.py stage_account.py \
     transcript_cache.py transfer_notice.py tunnel.py upload_progress.py \
     transfer_progress.py audio_transfer.py video_document.py video_upload.py video_preview.py video_audio.py worker_download.py voice_window.py voice_pipeline.py voice_stages.py voice_service.py voice_outcome.py voice_audio.py voice_format.py voice_progress.py paired_audio.py voice_transcription.py whisper_client.py worker_entry.py http_response.py worker_http.py \
     worker_media.py worker_archive_policy.py worker_policy.py worker_sessions.py worker_signals.py worker_snapshots.py \
     workers.py ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python3", "/app/single/run.py"]
