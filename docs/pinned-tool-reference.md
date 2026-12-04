# Pinned MCP tool reference

Generated from the real SDK catalog with synthetic backends for both accounts.
Pinned upstream: `cae6b92eb3d750957beebf4b7d7f64c8033f9097`, plus this project’s patches.
The full-capability profile enables optional upstream features for schema inspection only.
**This is not a live authorization list.** Discover the account-qualified tools in Dot
and obey the current server policy, recipient/source permissions and owner approval.
Cloud grants may require arguments that the upstream schema marks optional.
Use the actual runtime schema if a reviewed newer version differs.

Exact input/output schemas and annotations: [JSON catalog](pinned-tool-catalog.json).
Project job/reaction/status tools have separate contracts in the operating guide.
Never infer that sending an operation twice is safe from its availability.

Regenerate using the synthetic inventory export and `scripts/render_tool_reference.py`.

## check_number

Find out whether phone numbers are on WhatsApp, and get the JID to pass to send_message. Give each number with its country code, as +31612345678 or 0031612345678; at most 10 per call. Only look up numbers you mean to message: WhatsApp treats bulk or speculative lookups as enumeration and may ban the account.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `phones` | yes | {"description": "numbers with a country code, such as +31612345678 or 0031612345678 (at most 10)", "items": {"type": "string"}, "type": ["null", "array"]} |

Input schema permits extra fields: `false`.

## check_text_send

Check one exact recipient and archived quote against current write policy without sending. Does not grant permission.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `canonical_jid` | yes | {"type": "string"} |
| `chat_ref` | yes | {"type": "string"} |
| `reply_to` | yes | {"type": "string"} |

Input schema permits extra fields: `false`.

## connection_status

Report whether the server is connected and paired to a WhatsApp account.

| Input | Required upstream | Schema |
| --- | --- | --- |
| — | — | Empty object `{}` |

Input schema permits extra fields: `false`.

## contact_info

A contact's about text, verified business name and whether they have a profile picture. jid is a JID or an international phone number. An about text hidden from you looks the same as none.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `jid` | yes | {"description": "a JID (from list_chats or search_contacts) or an international phone number such as +31612345678", "type": "string"} |

Input schema permits extra fields: `false`.

## create_group

Create a group with you as its admin and add people to it. Calling this again creates another group, so check the result before retrying: people WhatsApp refused are listed per member.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `name` | yes | {"description": "the group's name", "type": "string"} |
| `participants` | yes | {"description": "JIDs or international phone numbers of the people to add, at most 20", "items": {"type": "string"}, "type": ["null", "array"]} |

Input schema permits extra fields: `false`.

## delete_message

Delete one of your own messages for everyone in the chat. This cannot be undone. Only messages you sent can be deleted, and WhatsApp only allows it for a limited time after sending. Delete your own status update with chat_jid status@broadcast.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the chat's JID", "type": "string"} |
| `message_id` | yes | {"description": "id of your own message to delete", "type": "string"} |

Input schema permits extra fields: `false`.

## edit_message

Change the text, or the caption, of one of your own messages sent in the last 20 minutes. Everyone in the chat sees the new text, marked as edited. A reply keeps its quote, except for replies archived by an older version of this server, which lose it.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the chat's JID", "type": "string"} |
| `message_id` | yes | {"description": "id of your own message to edit", "type": "string"} |
| `text` | yes | {"description": "the new text, or the new caption of a photo, video or document", "type": "string"} |

Input schema permits extra fields: `false`.

## fetch_older_messages

Ask the phone for messages older than the oldest one archived in a chat, and archive them. Call it again to page further back. Needs the phone to be online. status is "fetched" (with the number of older messages now available via list_messages), "no_older_messages" (the archive reaches the start of the chat on the phone), or "pending" (no answer in time; a late answer is still archived, so check list_messages later).

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the chat's JID", "type": "string"} |
| `count` | no | {"description": "messages to request (default 50, max 50)", "type": "integer"} |
| `wait_seconds` | no | {"description": "how long to wait for the phone (default 30, max 60)", "type": "integer"} |

Input schema permits extra fields: `false`.

## forward_message

Forward an archived message to another chat, labelled "Forwarded" as on the phone. Text, images, videos, audio and documents can be forwarded; a file is downloaded and sent again, so one that has expired from WhatsApp's servers fails with an error.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `from_chat_jid` | yes | {"description": "the chat the message is in", "type": "string"} |
| `message_id` | yes | {"description": "id of the message to forward", "type": "string"} |
| `recipient` | yes | {"description": "where to forward it: a JID or an international phone number", "type": "string"} |

Input schema permits extra fields: `false`.

## get_media

Download the photo, sticker, video, voice note or document attached to a message (a message whose media_type is set, other than poll, location or contact). Images are returned as images you can look at. Files up to 16 MB; media WhatsApp no longer stores cannot be retrieved.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the chat's JID", "type": "string"} |
| `message_id` | yes | {"description": "id of a message with media_type set (not a poll, location or contact)", "type": "string"} |

Input schema permits extra fields: `false`.

## get_profile_picture

The profile picture of a contact or group, returned as an image you can look at. Set preview for the small thumbnail. Pictures hidden from you, or not set, give an error saying so.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `jid` | yes | {"description": "a contact's or group's JID, or an international phone number", "type": "string"} |
| `preview` | no | {"description": "return the small thumbnail instead of the full picture", "type": "boolean"} |

Input schema permits extra fields: `false`.

## group_info

Show a group's description, settings and members with their names and admin roles. chat_jid must be a group JID (ending in @g.us), from list_chats.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the group's JID, ending in @g.us", "type": "string"} |

Input schema permits extra fields: `false`.

## group_invite_link

Get a group's invite link, which lets anyone who has it join. With reset, the old link stops working and a new one is returned.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the group's JID", "type": "string"} |
| `reset` | no | {"description": "revoke the current link and return a new one", "type": "boolean"} |

Input schema permits extra fields: `false`.

## leave_group

Leave a group. You can only get back in if an admin adds you or you have an invite link.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the group's JID", "type": "string"} |

Input schema permits extra fields: `false`.

## list_calls

Incoming calls, newest first: who called, audio or video, when, and whether it is still ringing, was answered (on one of your devices), rejected, missed or ended (answered, then hung up). Use it to find a ringing call to reject. For calls still marked answered the end time is not known: WhatsApp only tells the device that took the call.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `limit` | no | {"description": "maximum results (default 20, max 500)", "type": "integer"} |
| `since` | no | {"description": "RFC 3339; only calls that started at or after this time", "type": "string"} |

Input schema permits extra fields: `false`.

## list_chats

List chats, pinned first, then most recently active, optionally filtered by name or JID. Archived chats are left out unless archived is include or only.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `archived` | no | {"description": "exclude (default), include or only", "type": "string"} |
| `limit` | no | {"description": "maximum results (default 50, max 500)", "type": "integer"} |
| `query` | no | {"description": "case-insensitive substring of the chat name or JID", "type": "string"} |

Input schema permits extra fields: `false`.

## list_messages

List a chat's messages, newest first. Page backwards by passing the id of the last message returned as before_id; before (a time) is only for jumping to a date and can skip messages.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `before` | no | {"description": "RFC 3339; only messages sent before this time (coarse: skips messages sharing that second, so prefer before_id for paging)", "type": "string"} |
| `before_id` | no | {"description": "id of the last message of the previous page; returns the messages before it (overrides before)", "type": "string"} |
| `chat_jid` | yes | {"description": "the chat's JID, from list_chats", "type": "string"} |
| `limit` | no | {"description": "maximum results (default 50, max 500)", "type": "integer"} |

Input schema permits extra fields: `false`.

## list_status_updates

Status updates (stories) from your contacts, grouped by person, by default from the last 24 hours. They are not part of list_chats, recent_messages or search_messages. Fetch a photo or video with get_media using chat_jid status@broadcast and the update's id; WhatsApp may delete status media sooner than chat media.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `from` | no | {"description": "only this person's updates: a JID or an international phone number", "type": "string"} |
| `limit` | no | {"description": "maximum updates in total (default 50, max 500)", "type": "integer"} |
| `since` | no | {"description": "RFC 3339; updates at or after this time (default: the last 24 hours, how long WhatsApp shows them)", "type": "string"} |

Input schema permits extra fields: `false`.

## mark_read

Mark a chat as read: senders of its latest messages see blue ticks, and the unread badge clears on all your devices.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the chat's JID", "type": "string"} |

Input schema permits extra fields: `false`.

## message_context

The conversation around one message: up to `before` messages before it and `after` after it in the same chat, oldest first. messages[target_index] is the requested message. Pass the chat_jid and id from a search_messages or list_messages result.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `after` | no | {"description": "messages after it (default 5, max 50)", "type": ["null", "integer"]} |
| `before` | no | {"description": "messages before it (default 5, max 50)", "type": ["null", "integer"]} |
| `chat_jid` | yes | {"description": "the chat's JID, from a search or list result", "type": "string"} |
| `message_id` | yes | {"description": "the message id, from a search or list result", "type": "string"} |

Input schema permits extra fields: `false`.

## message_receipts

Who has received, read or played one of your messages, with times; in a group, per member. People who turned off read receipts only ever show as delivered. Receipts are only known for messages sent while this server was running.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the chat's JID", "type": "string"} |
| `message_id` | yes | {"description": "the id of a message you sent", "type": "string"} |

Input schema permits extra fields: `false`.

## poll_results

A poll's options with how many people chose each and who. A later vote replaces an earlier one. Votes are missing only on polls this server never received.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the chat's JID", "type": "string"} |
| `message_id` | yes | {"description": "id of a message with media_type poll", "type": "string"} |

Input schema permits extra fields: `false`.

## post_status

Post a status update (story): text, or a photo or video with an optional caption. It goes to everyone your phone's status privacy settings allow, and disappears after 24 hours.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `caption` | no | {"description": "text shown with a photo or video", "type": "string"} |
| `data` | no | {"description": "the file, base64-encoded; or use path", "type": "string"} |
| `kind` | no | {"description": "for a file: image or video", "type": "string"} |
| `mime_type` | no | {"description": "optional; detected from the content otherwise", "type": "string"} |
| `path` | no | {"description": "a file in the server's media folder, relative to it", "type": "string"} |
| `text` | no | {"description": "a text status; or post a photo or video with data or path", "type": "string"} |

Input schema permits extra fields: `false`.

## react

React to a message with an emoji, visible to everyone in the chat. An empty emoji removes your reaction.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the chat's JID", "type": "string"} |
| `emoji` | yes | {"description": "a single emoji, or empty to remove your reaction", "type": "string"} |
| `message_id` | yes | {"description": "id of the message to react to", "type": "string"} |

Input schema permits extra fields: `false`.

## recent_messages

Messages received since a point in time across all chats, for questions like "what did I miss?". Grouped per chat, most recently active chat first, messages oldest first within a chat. Excludes your own messages unless include_from_me is set. If truncated is true, only the newest messages were returned: narrow since, or use list_messages for a single chat.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | no | {"description": "restrict to this chat", "type": "string"} |
| `include_from_me` | no | {"description": "also return messages you sent (default false)", "type": "boolean"} |
| `limit` | no | {"description": "maximum messages in total (default 200, max 500)", "type": "integer"} |
| `since` | yes | {"description": "RFC 3339; messages at or after this time", "type": "string"} |
| `until` | no | {"description": "RFC 3339; only messages before this time", "type": "string"} |

Input schema permits extra fields: `false`.

## reject_call

Decline an incoming call that is still ringing; the caller sees it as declined.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `call_id` | yes | {"description": "from list_calls", "type": "string"} |

Input schema permits extra fields: `false`.

## resolve_chat_reference

Resolve exactly one account-local chat reference to its archived identity. Does not grant read or write permission.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_ref` | yes | {"description": "one explicit account-local AUTO alias or chat JID", "type": "string"} |

Input schema permits extra fields: `false`.

## search_contacts

Search the address book by name, push name or phone number.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `query` | yes | {"description": "case-insensitive substring of name, push name or phone number", "type": "string"} |

Input schema permits extra fields: `false`.

## search_messages

Full-text search message text and captions, optionally within one chat. All words must match. Use message_context with a result's chat_jid and id to see the conversation around it.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | no | {"description": "restrict to this chat", "type": "string"} |
| `limit` | no | {"description": "maximum results (default 50, max 500)", "type": "integer"} |
| `query` | yes | {"description": "words to search for", "type": "string"} |

Input schema permits extra fields: `false`.

## send_contact

Send a contact card with a name and phone number, delivered immediately; the recipient can tap it to chat or save the contact.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `name` | yes | {"description": "the contact's name, as shown on the card", "type": "string"} |
| `phone` | yes | {"description": "the contact's number with country code, such as +31612345678", "type": "string"} |
| `recipient` | yes | {"description": "a JID or an international phone number", "type": "string"} |

Input schema permits extra fields: `false`.

## send_location

Send a location pin, with an optional place name and address, delivered immediately.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `address` | no | {"description": "the place's address, shown under the name", "type": "string"} |
| `latitude` | yes | {"description": "degrees, -90 to 90", "type": "number"} |
| `longitude` | yes | {"description": "degrees, -180 to 180", "type": "number"} |
| `name` | no | {"description": "the place's name, shown on the pin", "type": "string"} |
| `recipient` | yes | {"description": "a JID or an international phone number", "type": "string"} |

Input schema permits extra fields: `false`.

## send_media

Send a photo, video, audio file or document, delivered immediately. Pass the file as base64 in data, or as path to a file in the server's media folder if one is configured. data/path remain limited to 16 MiB. For large files use source_url (public HTTPS) and kind=document, up to 2000000000 bytes (2 GB), with file_name. Photos/videos can be sent as documents to preserve original bytes. Only one streamed send per account; allow up to 60 minutes. No retained local payload; encrypted temporary storage is unlinked immediately. Message metadata remains archived. On timeout/unknown send outcome inspect this chat before any retry to avoid duplicates; never retry blindly. Images must be JPEG/PNG, video MP4, audio OGG/MP3/M4A/AAC.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `caption` | no | {"description": "text shown with an image, video or document", "type": "string"} |
| `data` | no | {"description": "the file, base64-encoded; or use path", "type": "string"} |
| `file_name` | no | {"description": "for documents; defaults to the name of path", "type": "string"} |
| `kind` | yes | {"description": "image, video, audio or document", "type": "string"} |
| `mime_type` | no | {"description": "optional; detected from the content otherwise", "type": "string"} |
| `path` | no | {"description": "a file in the server's media folder, relative to it", "type": "string"} |
| `recipient` | yes | {"description": "a JID or an international phone number", "type": "string"} |
| `source_url` | no | {"description": "Public HTTPS download URL (including signed URLs). Use instead of data/path for streamed files. Documents up to 2000000000 bytes; other kinds 16 MiB. Never send local paths or multi-GB base64.", "type": "string"} |

Input schema permits extra fields: `false`.

## send_message

Send a text message. This is delivered immediately and cannot be undone. Set reply_to to a message id in the same chat to send it as a reply quoting that message.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `recipient` | yes | {"description": "a JID (from list_chats or search_contacts) or an international phone number such as +31612345678", "type": "string"} |
| `reply_to` | no | {"description": "id of a message in the same chat to reply to (quoted)", "type": "string"} |
| `text` | yes | {"description": "the message text", "type": "string"} |

Input schema permits extra fields: `false`.

## send_poll

Send a poll with 2 to 12 options, delivered immediately. People choose one option, or any number with multiple set. See the answers with poll_results.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `multiple` | no | {"description": "let people choose more than one option", "type": "boolean"} |
| `options` | yes | {"description": "2 to 12 different options", "items": {"type": "string"}, "type": ["null", "array"]} |
| `question` | yes | {"type": "string"} |
| `recipient` | yes | {"description": "a JID or an international phone number", "type": "string"} |

Input schema permits extra fields: `false`.

## set_chat_state

Archive or unarchive, pin or unpin, and mute or unmute a chat, synced to your phone. Archiving also unpins. mute is off, forever, or a duration such as 8h or 168h.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `archived` | no | {"type": ["null", "boolean"]} |
| `chat_jid` | yes | {"description": "the chat's JID", "type": "string"} |
| `mute` | no | {"description": "off, forever, or a duration such as 8h or 168h", "type": "string"} |
| `pinned` | no | {"type": ["null", "boolean"]} |

Input schema permits extra fields: `false`.

## set_disappearing_timer

Turn disappearing messages on or off for a chat, as on the phone: new messages then vanish after the timer. timer is off, 24h, 7d or 90d. In a direct chat WhatsApp announces the change in the chat.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the chat's JID", "type": "string"} |
| `timer` | yes | {"description": "off, 24h, 7d or 90d", "type": "string"} |

Input schema permits extra fields: `false`.

## set_group_info

Rename a group and/or change its description; an empty description removes it.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the group's JID", "type": "string"} |
| `description` | no | {"description": "the new description; empty removes it", "type": ["null", "string"]} |
| `name` | no | {"description": "the new name", "type": ["null", "string"]} |

Input schema permits extra fields: `false`.

## typing

Set the temporary typing indicator for an explicitly allowed chat. Set on=false when the reply is ready or abandoned. Does not send a message or mark it read.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `chat_jid` | yes | {"description": "the explicitly authorized chat JID", "type": "string"} |
| `on` | yes | {"description": "true to show typing, false to stop", "type": "boolean"} |

Input schema permits extra fields: `false`.

## update_group_members

Add, remove, promote to admin or demote people in a group you admin, up to 20 per call. Each person's outcome is listed; the call fails only when nobody could be changed.

| Input | Required upstream | Schema |
| --- | --- | --- |
| `action` | yes | {"description": "add, remove, promote or demote", "type": "string"} |
| `chat_jid` | yes | {"description": "the group's JID", "type": "string"} |
| `members` | yes | {"description": "JIDs or international phone numbers, at most 20", "items": {"type": "string"}, "type": ["null", "array"]} |

Input schema permits extra fields: `false`.
