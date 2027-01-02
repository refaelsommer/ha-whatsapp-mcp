# Choose your installation

[Back to the README](../README.md) · [Nexus architecture proposal](nexus-architecture.md)

The available package is **WhatsApp MCP for Home Assistant OS**. Home Assistant OS (HAOS) manages the app, its private storage and the admin dashboard. You can start without an existing HA installation by using a virtual machine (VM) or a dedicated Raspberry Pi. Installing Docker or the Home Assistant Container alone does not provide the HA app store.

**Want to run without Home Assistant?** The standalone Nexus AI Hub packages are [planned](#standalone-nexus-roadmap). This repository does not yet provide an independent installer, a supported Compose stack or a Nexus boot image. A VM still runs Home Assistant.

## Existing Home Assistant OS

1. Check **Settings → System → Repairs → System information** for the installation type and architecture. Use HAOS on ARM64 (`aarch64`) or x86-64 (`amd64`) with an administrator login. If you already have WhatsApp MCP, open the installed app. Preserve its data before upgrading. Do not create a second instance for the same phone.
2. In **Settings → Apps**, open the app store and choose **⋮ → Repositories**. Add the following repository URL once.

   ```text
   https://github.com/refaelsommer/ha-whatsapp-mcp
   ```

3. Refresh the store and install **WhatsApp MCP**. Choose the single multi-account app. Skip the historical gateway and per-account packages. On a clean install leave **Reserve existing accounts** off.
4. Select **Start**, then **Open Web UI**. Verify the installed version. Enable **Start on boot** if this host should serve requests after a reboot. The manifest defaults to manual startup.
5. In **Add account**, enter a display name and scan the private QR from **WhatsApp → Linked devices → Link a device**. See [Link one phone](fresh-install.md#link-one-phone) for the full checklist. Verify the intended account shows **Logged in**. Make an encrypted backup including app data and store the recovery key separately. When the queue and transfers are idle, restart the app and verify the same login remains.
6. For a local dashboard you can stop here. For assistant replies, follow [private connection setup](fresh-install.md#provision-the-private-connection) and [connect a responder](fresh-install.md#connect-the-responder). Use your own provider credentials and access rules. Connecting a phone alone does not activate an assistant.

Keep QR codes, tokens and private data out of Git, issue reports and screenshots. Never publish the raw dashboard, MCP listener or worker ports to the internet. WhatsApp group creation and member additions via MCP remain disabled.

## Windows PC

**Available today via a VM.** Start with the [official Windows installation guide](https://www.home-assistant.io/installation/windows/).

1. Check that hardware virtualization is enabled. Reserve at least 2 virtual CPUs and 2 GB of RAM for HAOS, with additional capacity for the app and any other services. Select a supported hypervisor. For example, use VirtualBox with its matching HAOS VDI or Hyper-V with the VHDX.
2. Follow the hypervisor-specific steps in the guide to attach the extracted disk. In VirtualBox, select **Use EFI** and configure a bridged network adapter.
3. Boot the VM, open [Home Assistant](http://homeassistant.local:8123) or the VM's IP on port 8123 and create your local owner account.
4. Continue with [installing the app](#existing-home-assistant-os). Keep the PC awake and the VM running for scheduled work. Test automatic VM startup separately from app startup.

If you want to avoid HA entirely, wait for the standalone Windows pilot. No Nexus setup executable is available yet.

## Mac

**Available today via a VM on supported Apple silicon Macs.** Use the [official macOS installation guide](https://www.home-assistant.io/installation/macos/).

1. On Apple silicon with macOS 14.5 or later, open the Home Assistant Installer. Follow its instructions to set up UTM and create an ARM64 HAOS VM. On Intel Macs the installer can prepare boot media for a different machine, such as a Pi 5.
2. Start the VM, finish Home Assistant onboarding in the browser and [install WhatsApp MCP](#existing-home-assistant-os).
3. The Mac must stay awake for continuous service. A Mac can also be a browser client for a separate always-on Pi or server. No second phone link is needed for that.

## Linux server and Docker

**Available today via HAOS in a VM.** On a supported x86-64 host follow the [official Linux guide](https://www.home-assistant.io/installation/linux/) and select **Home Assistant Operating System**, for example KVM with the QCOW2 image. Give the VM persistent storage and reachable private networking. Start it, finish onboarding, then [install the app](#existing-home-assistant-os).

For a Docker-only server, see the [standalone roadmap](#standalone-nexus-roadmap). The current [Dockerfile](../whatsapp_mcp/Dockerfile) packages an HA app with runtime assumptions about configuration, worker identities and ingress. Do not expose that image as a standalone service or mount a running HA database into a second writer.

## Raspberry Pi 5 boot media

**Available today with the official HAOS image.** This is a dedicated machine option. To keep an existing Pi OS installation, use separate blank media. The Nexus-only image is a future option.

1. Prepare a Pi 5, suitable power supply, Ethernet and a spare microSD card of at least 32 GB. Keep extra space for messages, backups and temporary transfers. Back up the target first. **Writing an image erases the selected media.**
2. On another computer open the [official Raspberry Pi installation guide](https://www.home-assistant.io/installation/raspberrypi/). Use the Home Assistant Installer, select **Raspberry Pi 5**, then verify the target drive and write the matching 64-bit HAOS image. Do not flash this repository or a Docker image.
3. Eject the card, insert it into the powered-off Pi, connect Ethernet and power on. Allow first boot to complete. On the same network open [Home Assistant](http://homeassistant.local:8123) or use the Pi's IP on port 8123.
4. Create your owner account and [install the app](#existing-home-assistant-os). Enable **Start on boot**. With an encrypted backup and no active jobs, reboot once and confirm the dashboard and linked account return without manual startup.

## Standalone Nexus roadmap

| Proposed distribution | Planned setup without HA | Required before publishing |
| --- | --- | --- |
| Windows 11 x64 | Signed setup wizard installs a local Nexus server with a managed runtime and optional automatic startup. | Test a clean PC, reboot, sign-out, sleep and recovery. |
| macOS | Signed, notarized installer sets up a local server, a managed runtime and an optional background service. | Test supported CPU types, updates and Keychain access. |
| Linux Docker server | Versioned Compose bundle with pinned amd64 and arm64 images, private service networking and durable volumes. | Verify initial owner setup, upgrade, rollback and restore on both architectures. |
| Raspberry Pi 5 appliance | Bootable ARM64 image with the same stack and a first-run owner wizard. | Verify image signatures, unique first-boot secrets, power-loss recovery and unattended reboot on real hardware. |

These packages must work with HA absent. A separately configured HA connection would be optional. Until each package passes its checks, use the HAOS routes above. Installers must never include another user's credentials, phone sessions, memory or backups.

## Desktop setup wizards

**Proposed experience for Windows and Mac.** The aim is one download, with no terminal commands, separate Home Assistant installation, manual Docker setup or VM configuration.

1. **Open the installer.** The wizard checks the computer, available storage, virtualization and ports. It explains any system approval or restart before proceeding.
2. **Choose Install local server.** The wizard installs the runtime and starts Nexus on this computer. The dashboard is local by default. Choose whether the server should start automatically.
3. **Open dashboard.** Set up the owner, save the recovery key and connect one account. Confirm the local server stays available when the dashboard closes.

Sleep and shutdown interrupt service. Verify whether your platform requires sign-in after a restart. For continuous availability, prefer Home Assistant OS, a dedicated Pi or an always-on server. See [service startup and recovery tests](nexus-architecture.md#desktop-server-lifecycle).
