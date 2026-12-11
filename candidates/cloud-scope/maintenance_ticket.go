package mcpserver

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"time"
)

const maintenanceConfirmationTimeout = 2 * time.Second

// A ticket starts with an unknown outcome so a panic or interrupted handler
// leaves work available for reconciliation.
type maintenanceTicket struct {
	participant maintenanceParticipant
	id          string
	unknown     bool
}

func admitMaintenance(ctx context.Context, participant maintenanceParticipant, prefix, kind string) (*maintenanceTicket, error) {
	var nonce [16]byte
	if _, err := rand.Read(nonce[:]); err != nil {
		return nil, err
	}
	id := prefix + hex.EncodeToString(nonce[:])
	admission, cancel := context.WithTimeout(ctx, maintenanceConfirmationTimeout)
	defer cancel()
	if err := participant.Admit(admission, id, kind); err != nil {
		return nil, err
	}
	return &maintenanceTicket{participant: participant, id: id, unknown: true}, nil
}

// A cancelled request still needs its outcome recorded. Losing that confirmation
// leaves the controller in charge of recovery and preserves the caller's receipt.
func (ticket *maintenanceTicket) finish() {
	ctx, cancel := context.WithTimeout(context.Background(), maintenanceConfirmationTimeout)
	defer cancel()
	_ = ticket.participant.Finish(ctx, ticket.id, ticket.unknown)
}
