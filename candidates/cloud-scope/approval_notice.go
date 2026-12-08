// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"encoding/json"
	"io"
	"net"
	"os"
	"strings"
	"syscall"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
)

// Private parent-to-worker IPC. No MCP client can supply a destination or custom reply.
func startApprovalNotices(backend WhatsApp, st *store.Store, opts Options) error {
	if opts.ReadOnly || os.Getenv("HA_APPROVAL_NOTICES") != "1" {
		return nil
	}
	const path = "approval-notice.sock"
	if fi, err := os.Lstat(path); err == nil && fi.Mode()&os.ModeSocket != 0 {
		if err = os.Remove(path); err != nil {
			return err
		}
	}
	listener, err := net.ListenUnix("unix", &net.UnixAddr{Name: path, Net: "unix"})
	if err != nil {
		return err
	}
	go func() {
		for {
			c, err := listener.AcceptUnix()
			if err != nil {
				return
			}
			go func() {
				defer c.Close()
				c.SetDeadline(time.Now().Add(15 * time.Second))
				raw, err := c.SyscallConn()
				if err != nil {
					return
				}
				root := false
				raw.Control(func(fd uintptr) {
					u, e := syscall.GetsockoptUcred(int(fd), syscall.SOL_SOCKET, syscall.SO_PEERCRED)
					root = e == nil && u.Uid == 0
				})
				if !root {
					return
				}
				var in struct {
					Chat, Source, Phase, Language, Kind string
					Stamp                               int64
				}
				if json.NewDecoder(io.LimitReader(c, 1024)).Decode(&in) != nil || !noticeID.MatchString(in.Source) || !identityJID.MatchString(in.Chat) {
					return
				}
				ctx, cancel := context.WithTimeout(context.Background(), 12*time.Second)
				defer cancel()
				m, err := st.MessageByID(ctx, in.Chat, in.Source)
				now := time.Now().Unix()
				if err != nil || m.Deleted || m.ChatJID != in.Chat || m.MessageID != in.Source || m.ExpiresAt > 0 && m.ExpiresAt <= now {
					return
				}
				if in.Kind == "reaction" {
					witness, ok := backend.(interface {
						HasOwnerInvocationReaction(string, string, int64) bool
					})
					if !ok || !witness.HasOwnerInvocationReaction(in.Chat, in.Source, in.Stamp) {
						return
					}
				} else {
					if !m.FromMe || m.Forwarded {
						return
					}
					ts := m.Timestamp
					if in.Kind == "edit" {
						ts = m.EditedAt
					} else if in.Kind != "new" || m.EditedAt != 0 {
						return
					}
					if ts != in.Stamp || ts > now || now-ts > store.InvocationWindowSeconds || strings.HasPrefix(strings.TrimSpace(m.Text), "🤖") || strings.Contains(strings.ToLower(m.Text), "codex-dot-test") {
						return
					}
					matched := false
					for _, n := range strings.Split(os.Getenv("HA_DOT_INVOCATION_NAMES"), ",") {
						n = strings.TrimSpace(n)
						if n != "" && strings.Contains(strings.ToLower(m.Text), strings.ToLower(n)) {
							matched = true
							break
						}
					}
					if !matched {
						return
					}
				}
				optsForSource := opts
				optsForSource.AllowRecipients = []string{in.Chat}
				policy, err := newPolicy(optsForSource)
				if err != nil {
					return
				}
				t := tools{wa: backend, store: st, policy: policy}
				receipt := ""
				switch in.Phase {
				case "eyes", "thinking":
					emoji := "👀"
					if in.Phase == "thinking" {
						emoji = "🤔"
					}
					_, _, err = t.react(ctx, nil, ReactIn{ChatJID: in.Chat, MessageID: in.Source, Emoji: emoji})
				case "notice":
					text := "🤖 This chat needs approval before I can answer. Open the WhatsApp MCP bell in Home Assistant and approve Write for this chat."
					if in.Language == "he" {
						text = "🤖 כדי שאוכל לענות כאן, צריך לאשר כתיבה לצ׳אט הזה דרך הפעמון של WhatsApp MCP ב־Home Assistant."
					}
					var sent Message
					_, sent, err = t.sendMessage(ctx, nil, SendMessageIn{Recipient: in.Chat, ReplyTo: in.Source, Text: text})
					receipt = sent.ID
				default:
					return
				}
				if err == nil {
					json.NewEncoder(c).Encode(map[string]any{"accepted": true, "receipt": receipt})
				}
			}()
		}
	}()
	return nil
}
