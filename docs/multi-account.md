# WhatsApp MCP accounts

Target: one gateway and one private WhatsApp MCP Tunnel, with up to ten separately paired account containers. The gateway dashboard owns account setup. Account references survive display-name changes. A/B keep their existing Supervisor slugs and data volumes.

When adopting existing workers, preserve each installation’s configured display
names for Person A and Person B. Keep reusable defaults generic and retain
stable account references, data volumes,
paired sessions, recipient permissions and invocation mappings. Neither existing
account should need a new QR scan. Before retiring the second tunnel, verify
that selecting each display name routes to its original WhatsApp account.

- [x] Define ten stable slot references and use the configured subset in dashboard rendering.
- [ ] Publish eight optional Supervisor worker slots backed by a generic worker image. Install on demand; each slot must own its own /data and credentials.
- [ ] Add an admin-only Add account flow: atomically reserve a free slot, install and start it through Supervisor, open its protected QR pairing view, verify login, and recover interrupted setup without creating another worker.
- [ ] Route shared MCP calls by explicit account reference; enforce account-specific recipient grants, aliases and file job ownership. Bind any default account at the authenticated client boundary. A missing account must never silently route to A.
- [ ] Verify A/B sessions, messaging, media, polls, wrong-account denial and reconnect on the shared tunnel. Exercise the tenth-account limit and recovery after HA restarts.
- [ ] Rename the A tunnel and switch Dot to the shared catalog. Retire the B tunnel after Dot verifies both accounts via the surviving route.
