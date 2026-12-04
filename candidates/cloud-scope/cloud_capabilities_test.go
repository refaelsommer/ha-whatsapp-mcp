package mcpserver

import (
	"context"
	"testing"
)

func TestCloudOptionalCapabilitiesLeaveLegacyAndWritePermissionsIntact(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			for _, enabled := range []string{"false", "true"} {
				t.Setenv("HA_DOT_CLOUD_ENABLED", enabled)
				for _, flag := range []string{"GROUP_ADMIN", "INVITE_LINKS", "STATUS"} {
					t.Setenv("HA_DOT_CLOUD_"+flag, "true")
				}
				base := Options{ReadOnly: true, AllowRecipients: []string{alice}}
				cloud := CloudCapabilityOptions(base)
				if base.GroupAdmin || base.InviteLinks || base.AllowStatus {
					t.Fatal("legacy capability mutated")
				}
				if !cloud.ReadOnly || len(cloud.AllowRecipients) != 1 || cloud.AllowRecipients[0] != alice {
					t.Fatal("write permissions changed")
				}
				want := enabled == "true"
				if cloud.GroupAdmin != want || cloud.InviteLinks != want || cloud.AllowStatus != want {
					t.Fatal("cloud activation mismatch")
				}
			}
			// Inspect the actual upstream catalog with writes enabled only in a fake fixture.
			base := Options{AllowRecipients: []string{alice}}
			cloud := CloudCapabilityOptions(base)
			legacyClient := connect(t, &fakeWA{}, interactStore(t), base)
			cloudClient := connect(t, &fakeWA{}, interactStore(t), cloud)
			legacyCatalog, err := legacyClient.ListTools(context.Background(), nil)
			if err != nil {
				t.Fatal(err)
			}
			cloudCatalog, err := cloudClient.ListTools(context.Background(), nil)
			if err != nil {
				t.Fatal(err)
			}
			if !call(t, legacyClient, "post_status", map[string]any{"text": "synthetic status"}, nil).IsError {
				t.Fatal("legacy status permission broadened")
			}
			if call(t, cloudClient, "post_status", map[string]any{"text": "synthetic status"}, nil).IsError {
				t.Fatal("explicit cloud status option denied")
			}
			for _, tool := range []string{"create_group", "leave_group", "update_group_members", "set_group_info", "group_invite_link"} {
				legacyHas, cloudHas := false, false
				for _, entry := range legacyCatalog.Tools {
					if entry.Name == tool {
						legacyHas = true
					}
				}
				for _, entry := range cloudCatalog.Tools {
					if entry.Name == tool {
						cloudHas = true
					}
				}
				if legacyHas || !cloudHas {
					t.Fatalf("capability not isolated: %s", tool)
				}
			}
		})
	}
}
