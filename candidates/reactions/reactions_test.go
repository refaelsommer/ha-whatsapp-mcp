// SPDX-License-Identifier: MPL-2.0
package store_test

import (
	"context"
	"fmt"
	"github.com/StephanMeijer/whatsapp-mcp/internal/db"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"testing"
)

func TestReactionLatestStateAndRestart(t *testing.T) {
	eachDB(t, func(t *testing.T, d *db.DB) {
		s := openStore(t, d)
		ctx := context.Background()
		must(t, s.Save(ctx, nil, []store.Message{msg("chat", "m", 1, "👨‍👩‍👧‍👦 👍🏽")}))
		r := store.Reaction{ChatJID: "chat", MessageID: "m", ReactorJID: "person", Emoji: "👍🏽", EventAt: 100, EventID: "a"}
		changed, err := s.RecordReaction(ctx, r)
		must(t, err)
		if !changed {
			t.Fatal("missing initial reaction")
		}
		changed, err = s.RecordReaction(ctx, r)
		must(t, err)
		if changed {
			t.Fatal("duplicate changed state")
		}
		r.Emoji = "❤️"
		r.EventAt = 200
		r.EventID = "b"
		_, err = s.RecordReaction(ctx, r)
		must(t, err)
		r.Emoji = ""
		r.EventAt = 300
		r.EventID = "c"
		_, err = s.RecordReaction(ctx, r)
		must(t, err)
		s = openStore(t, d)
		r.Emoji = "👍🏽"
		r.EventAt = 100
		r.EventID = "a"
		changed, err = s.RecordReaction(ctx, r)
		must(t, err)
		if changed {
			t.Fatal("old event restored removed reaction")
		}
		rows, err := s.MessageReactions(ctx, "chat", "m")
		must(t, err)
		if len(rows) != 0 {
			t.Fatal("removal not preserved")
		}
		r.Emoji = "👨‍👩‍👧‍👦"
		r.EventAt = 400
		r.EventID = "d"
		_, err = s.RecordReaction(ctx, r)
		must(t, err)
		rows, err = s.MessageReactions(ctx, "chat", "m")
		must(t, err)
		if len(rows) != 1 || rows[0].Emoji != r.Emoji {
			t.Fatal("unicode changed")
		}
	})
}

func TestReactionIsolationAndDeletion(t *testing.T) {
	eachDialect(t, func(t *testing.T, s *store.Store) {
		ctx := context.Background()
		must(t, s.Save(ctx, nil, []store.Message{msg("first", "m", 1, "first"), msg("second", "m", 1, "second")}))
		r := store.Reaction{ChatJID: "first", MessageID: "m", ReactorJID: "person", Emoji: "👍", EventAt: 100, EventID: "a"}
		_, err := s.RecordReaction(ctx, r)
		must(t, err)
		rows, err := s.MessageReactions(ctx, "second", "m")
		must(t, err)
		if len(rows) != 0 {
			t.Fatal("cross-chat reaction")
		}
		_, err = s.MarkDeleted(ctx, "first", "m")
		must(t, err)
		r.EventAt = 200
		r.EventID = "b"
		changed, err := s.RecordReaction(ctx, r)
		must(t, err)
		if changed {
			t.Fatal("reaction accepted after deletion")
		}
		if _, err = s.MessageReactions(ctx, "first", "m"); err == nil {
			t.Fatal("deleted target readable")
		}
	})
}

func TestReactionExpiryPurgesRows(t *testing.T) {
	eachDB(t, func(t *testing.T, d *db.DB) {
		ctx := context.Background()
		s := openStore(t, d)
		m := msg("chat", "m", 1, "temporary")
		m.ExpiresAt = 5
		must(t, s.Save(ctx, nil, []store.Message{m}))
		_, err := s.RecordReaction(ctx, store.Reaction{ChatJID: "chat", MessageID: "m", ReactorJID: "person", Emoji: "👍", EventAt: 100, EventID: "a"})
		must(t, err)
		_, err = s.ExpireMessages(ctx, 5)
		must(t, err)
		var count int64
		must(t, d.Gorm.Model(&store.Reaction{}).Count(&count).Error)
		if count != 0 {
			t.Fatal("expired reaction retained")
		}
	})
}

func TestReactionIdentityMergeKeepsRemovalAndDropsDeletedTarget(t *testing.T) {
	eachDB(t, func(t *testing.T, d *db.DB) {
		ctx := context.Background()
		s := openStore(t, d)
		must(t, s.Save(ctx, nil, []store.Message{msg("old", "m", 1, "old"), msg("new", "m", 1, "new"), msg("group", "g", 1, "group"), msg("old", "deleted", 1, "old"), msg("new", "deleted", 1, "new")}))
		for _, r := range []store.Reaction{
			{ChatJID: "old", MessageID: "m", ReactorJID: "old", Emoji: "", EventAt: 300, EventID: "removed"},
			{ChatJID: "new", MessageID: "m", ReactorJID: "new", Emoji: "👍", EventAt: 100, EventID: "earlier"},
			{ChatJID: "group", MessageID: "g", ReactorJID: "old", Emoji: "❤️", EventAt: 200, EventID: "group"},
			{ChatJID: "old", MessageID: "deleted", ReactorJID: "old", Emoji: "👍", EventAt: 100, EventID: "deleted"},
		} {
			_, err := s.RecordReaction(ctx, r)
			must(t, err)
		}
		_, err := s.MarkDeleted(ctx, "new", "deleted")
		must(t, err)
		_, err = s.MergeJIDs(ctx, map[string]string{"old": "new"})
		must(t, err)
		rows, err := s.MessageReactions(ctx, "new", "m")
		must(t, err)
		if len(rows) != 0 {
			t.Fatal("merge resurrected removed reaction")
		}
		rows, err = s.MessageReactions(ctx, "group", "g")
		must(t, err)
		if len(rows) != 1 || rows[0].ReactorJID != "new" || rows[0].Emoji != "❤️" {
			t.Fatal("reactor migration failed")
		}
		var count int64
		must(t, d.Gorm.Model(&store.Reaction{}).Where("chat_jid = ? OR reactor_jid = ? OR message_id = ?", "old", "old", "deleted").Count(&count).Error)
		if count != 0 {
			t.Fatal("stale or deleted reaction rows remain")
		}
		n, err := s.MergeJIDs(ctx, map[string]string{"old": "new"})
		must(t, err)
		if n != 0 {
			t.Fatal("repeat merge changed archive")
		}
	})
}

// Arrival order must not turn a timestamp tie into a resurrected reaction.
func TestReactionTimestampTieConverges(t *testing.T) {
	eachDB(t, func(t *testing.T, d *db.DB) {
		ctx := context.Background()
		s := openStore(t, d)
		must(t, s.Save(ctx, nil, []store.Message{msg("chat", "forward", 1, "fixture"), msg("chat", "reverse", 1, "fixture")}))
		for _, id := range []string{"forward", "reverse"} {
			events := []store.Reaction{
				{ChatJID: "chat", MessageID: id, ReactorJID: "person", Emoji: "👍🏽", EventAt: 100, EventID: "a"},
				{ChatJID: "chat", MessageID: id, ReactorJID: "person", Emoji: "", EventAt: 100, EventID: "b"},
			}
			if id == "reverse" {
				events[0], events[1] = events[1], events[0]
			}
			for _, r := range events {
				_, err := s.RecordReaction(ctx, r)
				must(t, err)
			}
		}
		s = openStore(t, d)
		for _, id := range []string{"forward", "reverse"} {
			rows, err := s.MessageReactions(ctx, "chat", id)
			must(t, err)
			if len(rows) != 0 {
				t.Fatal("timestamp tie resurrected reaction")
			}
			var r store.Reaction
			must(t, d.Gorm.Where("chat_jid = ? AND message_id = ?", "chat", id).Take(&r).Error)
			if r.EventID != "b" || r.Emoji != "" {
				t.Fatal("timestamp tie did not converge to removal tombstone")
			}
		}
	})
}

func TestReactionInvalidAndMissingTargetsLeaveNoRows(t *testing.T) {
	eachDB(t, func(t *testing.T, d *db.DB) {
		ctx := context.Background()
		s := openStore(t, d)
		must(t, s.Save(ctx, nil, []store.Message{msg("chat", "m", 1, "fixture")}))
		valid := store.Reaction{ChatJID: "chat", MessageID: "m", ReactorJID: "person", Emoji: "👍", EventAt: 100, EventID: "event"}
		for _, mutate := range []func(*store.Reaction){
			func(r *store.Reaction) { r.ChatJID = "" },
			func(r *store.Reaction) { r.MessageID = "" },
			func(r *store.Reaction) { r.ReactorJID = "" },
			func(r *store.Reaction) { r.EventID = "" },
			func(r *store.Reaction) { r.EventAt = 0 },
			func(r *store.Reaction) { r.EventAt = -1 },
			func(r *store.Reaction) { r.Emoji = string([]byte{0xff}) },
			func(r *store.Reaction) { r.Emoji = string(make([]byte, 129)) },
		} {
			r := valid
			mutate(&r)
			if changed, err := s.RecordReaction(ctx, r); err == nil || changed {
				t.Fatal("invalid reaction accepted")
			}
		}
		missing := valid
		missing.MessageID = "missing"
		changed, err := s.RecordReaction(ctx, missing)
		must(t, err)
		if changed {
			t.Fatal("missing target accepted")
		}
		// Late target arrival does not imply the ignored event was recovered.
		must(t, s.Save(ctx, nil, []store.Message{msg("chat", "missing", 1, "late fixture")}))
		var count int64
		must(t, d.Gorm.Model(&store.Reaction{}).Count(&count).Error)
		if count != 0 {
			t.Fatal("invalid or missing-target metadata retained")
		}
	})
}

func TestReactionConflictingIdentityIsHiddenUntilNewerEvent(t *testing.T) {
	eachDB(t, func(t *testing.T, d *db.DB) {
		ctx := context.Background()
		s := openStore(t, d)
		for _, id := range []string{"forward", "reverse", "removal"} {
			must(t, s.Save(ctx, nil, []store.Message{msg("chat", id, 1, "fixture")}))
			first := store.Reaction{ChatJID: "chat", MessageID: id, ReactorJID: "person", Emoji: "👍🏽", EventAt: 100, EventID: "same"}
			second := first
			second.Emoji = "❤️"
			if id == "reverse" {
				first, second = second, first
			}
			if id == "removal" {
				second.Emoji = ""
			}
			_, err := s.RecordReaction(ctx, first)
			must(t, err)
			changed, err := s.RecordReaction(ctx, second)
			must(t, err)
			if !changed {
				t.Fatal("conflict not recorded")
			}
			s = openStore(t, d)
			var saved store.Reaction
			must(t, d.Gorm.Where("chat_jid = ? AND message_id = ?", "chat", id).Take(&saved).Error)
			if !saved.Conflicted || saved.Emoji != "" {
				t.Fatal("conflicting payload chosen as truth")
			}
			for _, event := range []store.Reaction{first, second} {
				changed, err = s.RecordReaction(ctx, event)
				must(t, err)
				if changed {
					t.Fatal("conflicting replay changed state")
				}
			}
			rows, err := s.MessageReactions(ctx, "chat", id)
			must(t, err)
			if len(rows) != 0 {
				t.Fatal("conflicting reaction exposed")
			}
			newer := first
			newer.EventAt = 101
			newer.EventID = "newer"
			newer.Emoji = "👨‍👩‍👧‍👦"
			_, err = s.RecordReaction(ctx, newer)
			must(t, err)
			rows, err = s.MessageReactions(ctx, "chat", id)
			must(t, err)
			if len(rows) != 1 || rows[0].Conflicted || rows[0].Emoji != newer.Emoji {
				t.Fatal("newer event did not resolve conflict")
			}
		}
	})
}

func TestReactionIdentityMergePreservesConflict(t *testing.T) {
	eachDB(t, func(t *testing.T, d *db.DB) {
		ctx := context.Background()
		s := openStore(t, d)
		must(t, s.Save(ctx, nil, []store.Message{msg("old", "m", 1, "fixture"), msg("new", "m", 1, "fixture")}))
		for _, chat := range []string{"old", "new"} {
			emoji := "👍"
			if chat == "new" {
				emoji = "❤️"
			}
			_, err := s.RecordReaction(ctx, store.Reaction{ChatJID: chat, MessageID: "m", ReactorJID: "person", Emoji: emoji, EventAt: 100, EventID: "same"})
			must(t, err)
		}
		_, err := s.MergeJIDs(ctx, map[string]string{"old": "new"})
		must(t, err)
		rows, err := s.MessageReactions(ctx, "new", "m")
		must(t, err)
		if len(rows) != 0 {
			t.Fatal("merge chose conflicting emoji")
		}
		var saved store.Reaction
		must(t, d.Gorm.Where("chat_jid = ? AND message_id = ?", "new", "m").Take(&saved).Error)
		if !saved.Conflicted {
			t.Fatal("merge lost conflict marker")
		}
		_, err = s.MergeJIDs(ctx, map[string]string{"old": "new"})
		must(t, err)
		rows, err = s.MessageReactions(ctx, "new", "m")
		must(t, err)
		if len(rows) != 0 {
			t.Fatal("repeat merge exposed conflict")
		}
	})
}

func TestReactionConcurrentTargetDeletionLeavesNoVisibleOrOrphanState(t *testing.T) {
	eachDB(t, func(t *testing.T, d *db.DB) {
		ctx := context.Background()
		s := openStore(t, d)
		for iteration := 0; iteration < 12; iteration++ {
			id := fmt.Sprintf("concurrent-%d", iteration)
			must(t, s.Save(ctx, nil, []store.Message{msg("chat", id, 1, "fixture")}))
			start := make(chan struct{})
			done := make(chan error, 2)
			go func() {
				<-start
				_, err := s.RecordReaction(ctx, store.Reaction{ChatJID: "chat", MessageID: id, ReactorJID: "person", Emoji: "👍🏽", EventAt: 100, EventID: "event"})
				done <- err
			}()
			go func() { <-start; _, err := s.MarkDeleted(ctx, "chat", id); done <- err }()
			close(start)
			must(t, <-done)
			must(t, <-done)
			if _, err := s.MessageReactions(ctx, "chat", id); err == nil {
				t.Fatal("deleted target readable")
			}
			var count int64
			must(t, d.Gorm.Model(&store.Reaction{}).Where("chat_jid = ? AND message_id = ?", "chat", id).Count(&count).Error)
			if count != 0 {
				t.Fatal("orphan reaction after deletion race")
			}
		}
	})
}

func TestReactionConcurrentExpirationLeavesNoOrphanState(t *testing.T) {
	eachDB(t, func(t *testing.T, d *db.DB) {
		ctx := context.Background()
		s := openStore(t, d)
		for iteration := 0; iteration < 20; iteration++ {
			id := fmt.Sprintf("expiring-%d", iteration)
			target := msg("chat", id, 1, "fixture")
			target.ExpiresAt = 5
			must(t, s.Save(ctx, nil, []store.Message{target}))
			if iteration%2 == 0 {
				_, err := s.RecordReaction(ctx, store.Reaction{ChatJID: "chat", MessageID: id, ReactorJID: "person", Emoji: "❤️", EventAt: 99, EventID: "before"})
				must(t, err)
			}
			start := make(chan struct{})
			done := make(chan error, 2)
			go func() {
				<-start
				_, err := s.RecordReaction(ctx, store.Reaction{ChatJID: "chat", MessageID: id, ReactorJID: "person", Emoji: "👍🏽", EventAt: 100, EventID: "event"})
				done <- err
			}()
			go func() { <-start; _, err := s.ExpireMessages(ctx, 5); done <- err }()
			close(start)
			must(t, <-done)
			must(t, <-done)
			if _, err := s.MessageReactions(ctx, "chat", id); err == nil {
				t.Fatal("expired target readable")
			}
			var count int64
			must(t, d.Gorm.Model(&store.Reaction{}).Where("chat_jid = ? AND message_id = ?", "chat", id).Count(&count).Error)
			if count != 0 {
				t.Fatal("orphan reaction after expiry race")
			}
		}
	})
}
