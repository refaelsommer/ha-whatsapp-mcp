package mcpserver

import "os"

// CloudCapabilityOptions returns a copy for the separate cloud constructor.
// It never mutates legacy options, read-only mode or recipient permissions.
// Changed catalogs still require a matching reviewed manifest and tool grants.
func CloudCapabilityOptions(base Options) Options {
	if os.Getenv("HA_DOT_CLOUD_ENABLED") != "true" {
		return base
	}
	base.GroupAdmin = base.GroupAdmin || os.Getenv("HA_DOT_CLOUD_GROUP_ADMIN") == "true"
	base.InviteLinks = base.InviteLinks || os.Getenv("HA_DOT_CLOUD_INVITE_LINKS") == "true"
	base.AllowStatus = base.AllowStatus || os.Getenv("HA_DOT_CLOUD_STATUS") == "true"
	return base
}
