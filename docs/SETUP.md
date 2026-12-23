# Setup

Two machines: a **Mac** (the only place Reminders, Notes, Messages and Mail data can be reached) and a small
always-on **Linux box** (the public gateway; a Raspberry Pi is fine). Both join the same [Tailscale](https://tailscale.com) tailnet.

Tested on: macOS 15, Raspberry Pi 4 (Debian 13, Python 3.13), Tailscale, Claude custom connectors.

## 0. Prerequisites

- Tailscale on both machines. In the admin console enable **MagicDNS** and **HTTPS certificates**, and allow
  **Funnel** for the gateway node (`nodeAttrs` with `attr: ["funnel"]`).
- A Google Cloud **OAuth client** (type "Web application"). Redirect URI: `https://<gateway-host>/auth/callback`.
  If the app is in *Testing*, add your Google account as a test user.
- A Claude plan that supports **custom connectors** (add them on claude.ai; phone apps then use them).
- Optional: the free [ntfy](https://ntfy.sh) app for push approvals.
- Mac needs `uv` (Python) and Node (`npx`); the Linux box needs Python 3.11+.

## 1. The Mac bridge

```bash
git clone https://github.com/an20olives/cider-gate && cd cider-gate
bash mac/scripts/install.sh          # token in Keychain, builds CiderPress.app, installs the launch agent
sudo bash mac/scripts/install-power.sh   # keep awake with the lid closed, only on AC power
```

Turn Tailscale on (and "Run at login"), then forward the bridge's port to it. The bridge listens only on
`127.0.0.1`, so the macOS firewall can stay on without an exception. Run this once:

```bash
/Applications/Tailscale.app/Contents/MacOS/Tailscale serve --bg --tcp 8765 tcp://127.0.0.1:8765
```

The first calls trigger macOS permission prompts for the app
(Reminders, Calendar, Contacts, Notes automation, Mail automation). Click **Allow**. For Messages history grant
**Full Disk Access** to the app in System Settings. Check health any time: `bash mac/scripts/doctor.sh`.

**Native tags (optional):** install the third-party `AdvancedReminderEdit` Shortcut (see the
[mcp-server-apple-events](https://github.com/FradSer/mcp-server-apple-events) docs). Read its actions before adding it.

**Clean email sending:** macOS 15 wraps AppleScript-composed mail in a quoted block. Configure SMTP for the Mail server in
`~/Library/Application Support/apple-mail-mcp/config.json` (host, user, from, allowed aliases) and store the app-specific
password in the Keychain, as described in the [apple-mail-mcp](https://github.com/sweetrb/apple-mail-mcp) docs.

## 2. The gateway

On the Linux box (clone the repo there, or rsync it):

```bash
cp personal.example.toml personal/personal.toml   # edit: sender addresses, signatures
# secrets are read hidden and stored root-only:
sudo bash pi/scripts/set-secret.sh google_client_id
sudo bash pi/scripts/set-secret.sh google_client_secret
security find-generic-password -s cider-press -a bridge-token -w | ssh you@box 'sudo sh -c "umask 027; cat > /etc/ciderpress/mac_token"'
# settings:
sudo sh -c 'umask 027; cat > /etc/ciderpress/gateway.env' <<'ENV'
CIDER_MAC_URL=http://<mac-tailscale-ip>:8765/mcp
CIDER_PUBLIC_URL=https://<gateway-host>
CIDER_ALLOWED_EMAIL=you@example.com
ENV
sudo bash pi/scripts/install.sh      # venv, systemd units, signing key, private ntfy topic, personal config
```

Show the push topic **in your own terminal, never in chat or screenshots**, and subscribe the ntfy app to it:

```bash
sudo cat /etc/ciderpress/ntfy_topic
```

## 3. Make it public (Funnel, port 443)

```bash
sudo tailscale funnel --bg --https=443 18443
```

Claude's hosted connector check reaches public port **443**; other ports have been reported to fail. If something else
already owns 443 on that machine, run a second Tailscale identity just for the gateway
(see `pi/systemd/tailscaled-cider.service`) and tag it with a policy that grants only `funnel`.

## 4. Add the connector

claude.ai → Settings → Connectors → **Add custom connector** → `https://<gateway-host>/mcp` → sign in with the Google
account you allowed. It then appears in the phone app. Ask for "list my reminder lists" to test, then try a held send
(`mail_send` / `messages_send`) and approve it from your phone.

## 5. Operate

- Health: `bash mac/scripts/doctor.sh` (Mac), `bash pi/scripts/doctor.sh` (gateway).
- Security review: `python -m cider_gateway.secreport --hours 12` on the gateway.
- Alerts: the watcher pushes a notification if the Mac stays offline for 20 minutes or a queued change fails.
- Update rules: edit your guide, then re-run `pi/scripts/install.sh`.
