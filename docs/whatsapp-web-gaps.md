# WhatsApp Web features missing from MCP

Compared with the standard account tools in WhatsApp MCP 0.0.282. A feature may also depend on the account, permissions or WhatsApp rollout.

**Added in 0.0.282** — [Observed read receipts and poll results](history-search.md#read-receipts-and-poll-results) on authorized message reads.

## Present in the underlying worker, missing from the standard MCP tools

| Area | WhatsApp Web actions |
| --- | --- |
| Inbox | Archive or unarchive, pin a chat, mute a chat, mark a chat as read |
| Messages | Forward a message natively |
| Contacts and places | Search contacts, share a contact or location |
| [Groups](https://faq.whatsapp.com/493270532852273/?cms_platform=web) | Manage participants and administrator roles |
| [Status](https://faq.whatsapp.com/643144237275579/?cms_platform=web) | View or post status updates |
| Calls | Inspect call history or reject a call |

See the [worker inventory](pinned-tool-reference.md). Worker support alone does not grant access through the account API.

## Missing from the pinned worker tools too

- **Organization** — [Star messages](https://faq.whatsapp.com/1221996151866148/?cms_platform=web), [pin an individual message](https://faq.whatsapp.com/294619079641794/?cms_platform=web) and [manage favorites](https://faq.whatsapp.com/793081752968367/?cms_platform=web).
- **Planning** — [Create and respond to native group events](https://faq.whatsapp.com/3313983622238973/?cms_platform=web). Calendar integrations are separate.
- **People and privacy** — [Add and manage contacts](https://blog.whatsapp.com/making-it-easier-to-add-and-manage-contacts), [block or report](https://faq.whatsapp.com/1142481766359885/?cms_platform=web).
- **Media** — [Record and preview a voice note](https://faq.whatsapp.com/1044960269529733/?cms_platform=web), [work with stickers and albums](https://faq.whatsapp.com/453914586839706/?cms_platform=web), [annotate photos](https://faq.whatsapp.com/2609871315819906/?cms_platform=web). Sending existing audio and images is already supported.
- **Networks** — [Communities](https://faq.whatsapp.com/438859978317289/?cms_platform=web) and [Channels](https://faq.whatsapp.com/214063281402212/?cms_platform=web).
- **Live communication** — [Voice and video calls, screen sharing and call transfer](https://about.fb.com/news/2026/07/whatsapp-web-calling-new-features/).

For current access, [discover the actual account tools](agent-discovery.md). Individual hosted clients can expose fewer tools than the server.
