// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type progressEditIn struct {
	Chat    string `json:"chat_jid"`
	Job     string `json:"job"`
	Receipt string `json:"message_id"`
	Quote   string `json:"reply_to"`
	Text    string `json:"text"`
	Expires int64  `json:"expires"`
	Proof   string `json:"proof"`
}

var noticeID = regexp.MustCompile(`^[a-zA-Z0-9_-]{1,128}$`)
var noticeJob = regexp.MustCompile(`^media_[a-f0-9]{32}$`)

func verifiedNoticeEdit(key []byte, account string, in progressEditIn, now int64) bool {
	if len(key) != 32 || !noticeJob.MatchString(in.Job) || !noticeID.MatchString(in.Receipt) ||
		!noticeID.MatchString(in.Quote) || in.Expires < now || in.Expires-now > 30 ||
		in.Chat == "" || len(in.Chat) > 128 || len(in.Text) > 256 || !strings.HasPrefix(in.Text, "🤖 ") ||
		strings.ContainsRune(in.Chat+in.Text, 0) {
		return false
	}
	signature, err := hex.DecodeString(in.Proof)
	if err != nil {
		return false
	}
	mac := hmac.New(sha256.New, key)
	mac.Write([]byte(strings.Join([]string{"notice-edit-v1", account, in.Job, in.Chat, in.Receipt, in.Quote, in.Text, strconv.FormatInt(in.Expires, 10)}, "\x00")))
	return hmac.Equal(signature, mac.Sum(nil))
}

func registerNoticeEdit(server *mcp.Server, backend WhatsApp, st *store.Store, opts Options, account string) error {
	raw := os.Getenv("HA_DOT_NOTICE_EDIT_KEY")
	if raw == "" {
		return nil
	}
	key, err := hex.DecodeString(raw)
	if err != nil || len(key) != 32 || opts.ReadOnly {
		return errors.New("invalid notice edit configuration")
	}
	policy, err := newPolicy(opts)
	if err != nil {
		return err
	}
	t := &tools{wa: backend, store: st, policy: policy}
	mcp.AddTool(server, &mcp.Tool{Name: "edit_transfer_notice", Description: "Internal receipt-bound edit of a quoted transfer notice."},
		func(ctx context.Context, req *mcp.CallToolRequest, in progressEditIn) (*mcp.CallToolResult, Message, error) {
			denied := errors.New("progress edit denied")
			if !verifiedNoticeEdit(key, account, in, time.Now().Unix()) {
				return nil, Message{}, denied
			}
			target, err := st.MessageByID(ctx, in.Chat, in.Receipt)
			if err != nil || !target.FromMe || target.Forwarded || target.MediaType != "" || target.ReplyTo != in.Quote ||
				!strings.HasPrefix(target.Text, "🤖 ") {
				return nil, Message{}, denied
			}
			return t.editMessage(ctx, req, EditMessageIn{ChatJID: in.Chat, MessageID: in.Receipt, Text: in.Text})
		})
	return nil
}
