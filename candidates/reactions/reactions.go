// SPDX-License-Identifier: MPL-2.0
package store

import (
	"context"
	"errors"
	"unicode/utf8"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"
)

// Reaction is the latest observed state for a reactor on an archived message.
// Empty Emoji is a removal tombstone, retained to reject older replays.
// EventAt is the sender's event time in milliseconds, not ingestion time.
// Equal timestamps use EventID as a deterministic tie-break, not proof of order.
type Reaction struct {
	ChatJID    string `gorm:"column:chat_jid;primaryKey"`
	MessageID  string `gorm:"primaryKey"`
	ReactorJID string `gorm:"column:reactor_jid;primaryKey"`
	Emoji      string `gorm:"not null"`
	EventAt    int64  `gorm:"not null"`
	EventID    string `gorm:"not null"`
	Conflicted bool   `gorm:"not null;default:false"`
}

// Identical event identity with different payload is ambiguous, not a newer
// event. Persist a hidden conflict marker until a strictly newer event arrives.
// Share this policy with identity merging so arrival/merge order cannot choose
// an arbitrary emoji as if it were verified state.
func reactionUpsert() clause.OnConflict {
	same := "excluded.event_at = reactions.event_at AND excluded.event_id = reactions.event_id"
	return clause.OnConflict{
		Columns: []clause.Column{{Name: "chat_jid"}, {Name: "message_id"}, {Name: "reactor_jid"}},
		DoUpdates: clause.Assignments(map[string]any{
			"emoji":      gorm.Expr("CASE WHEN " + same + " THEN '' ELSE excluded.emoji END"),
			"event_at":   gorm.Expr("excluded.event_at"),
			"event_id":   gorm.Expr("excluded.event_id"),
			"conflicted": gorm.Expr("CASE WHEN " + same + " THEN true ELSE excluded.conflicted END"),
		}),
		Where: clause.Where{Exprs: []clause.Expression{clause.Expr{SQL: "excluded.event_at > reactions.event_at OR (excluded.event_at = reactions.event_at AND excluded.event_id > reactions.event_id) OR (" + same + " AND NOT reactions.conflicted AND (excluded.conflicted OR excluded.emoji <> reactions.emoji))"}}},
	}
}

// RecordReaction accepts canonical identities from the event adapter. It does
// not establish read authorization. Unknown/deleted targets are ignored; the
// future ingestion layer must explicitly track missing-target coverage gaps.
func (s *Store) RecordReaction(ctx context.Context, r Reaction) (bool, error) {
	if r.ChatJID == "" || r.MessageID == "" || r.ReactorJID == "" || r.EventID == "" ||
		r.EventAt <= 0 || len(r.Emoji) > 128 || !utf8.ValidString(r.Emoji) || r.Conflicted {
		return false, errors.New("invalid reaction event")
	}
	changed := false
	err := s.db.WithContext(ctx).Transaction(func(tx *gorm.DB) error {
		var target Message
		err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).
			Where("chat_jid = ? AND message_id = ? AND deleted = ?", r.ChatJID, r.MessageID, false).Take(&target).Error
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return nil
		}
		if err != nil {
			return err
		}
		result := tx.Clauses(reactionUpsert()).Create(&r)
		changed = result.RowsAffected > 0
		return result.Error
	})
	return changed, err
}

// MessageReactions returns active observed reactions, never removal tombstones.
// An empty result does not prove complete historical reaction coverage.
func (s *Store) MessageReactions(ctx context.Context, chat, id string) ([]Reaction, error) {
	if _, err := s.MessageByID(ctx, chat, id); err != nil {
		return nil, err
	}
	var result []Reaction
	// Repeat target visibility in the query so a concurrent deletion cannot expose
	// metadata after the initial existence check.
	visible := s.db.Model(&Message{}).Select("1").Where("chat_jid = ? AND message_id = ? AND deleted = ?", chat, id, false)
	err := s.db.WithContext(ctx).Where("chat_jid = ? AND message_id = ? AND emoji <> '' AND NOT conflicted AND EXISTS (?)", chat, id, visible).
		Order("reactor_jid ASC").Limit(MaxLimit + 1).Find(&result).Error
	return result, err
}

// mergeReactions runs after the message rows have moved, within MergeJIDs'
// transaction. It merges both chat and reactor identities using the same event
// ordering as ingestion, including removal tombstones.
func mergeReactions(tx *gorm.DB, oldJID, newJID string) (int64, error) {
	var rows []Reaction
	if err := tx.Where("chat_jid = ? OR reactor_jid = ?", oldJID, oldJID).Find(&rows).Error; err != nil {
		return 0, err
	}
	for _, r := range rows {
		moved := r
		if moved.ChatJID == oldJID {
			moved.ChatJID = newJID
		}
		if moved.ReactorJID == oldJID {
			moved.ReactorJID = newJID
		}
		var count int64
		if err := tx.Model(&Message{}).Where("chat_jid = ? AND message_id = ? AND deleted = ?", moved.ChatJID, moved.MessageID, false).Count(&count).Error; err != nil {
			return 0, err
		}
		if count == 0 {
			continue
		}
		if err := tx.Clauses(reactionUpsert()).Create(&moved).Error; err != nil {
			return 0, err
		}
	}
	result := tx.Where("chat_jid = ? OR reactor_jid = ?", oldJID, oldJID).Delete(&Reaction{})
	if result.Error != nil {
		return 0, result.Error
	}
	if err := dropRowsOfDeleted(tx); err != nil {
		return 0, err
	}
	return result.RowsAffected, nil
}
