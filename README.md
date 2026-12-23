<p align="center"><img src="assets/banner.svg" alt="Cider Gate" width="100%"></p>

<p align="center">
  <a href="https://github.com/an20olives/cider-gate/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/an20olives/cider-gate/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg">
  <img alt="Status: personal project" src="https://img.shields.io/badge/status-personal%20project-orange.svg">
</p>

**Cider Gate is a private, approval-gated [MCP](https://modelcontextprotocol.io) gateway that lets Claude (and
Claude Duet) on your phone work with your Apple Reminders, Calendar, Contacts, Notes, Mail and Messages.**

Reminders, Notes and Messages have no cloud API, so the only way in is from a Mac signed in to your Apple ID.
Cider Gate runs a small bridge on that Mac and puts a locked-down public gateway in front of it, so you can add
one custom connector URL in Claude and use your Apple data from anywhere, without handing an AI free rein over it.

> **Heads up.** This is a personal project that works on the author's setup (macOS 15, Raspberry Pi 4 on Debian 13,
> Tailscale). It has not been independently audited. Read [the security model](docs/SECURITY-MODEL.md) before
> putting anything sensitive behind it. Not affiliated with Apple or Anthropic.

## What you get

| Area | Claude can | Guardrails |
|---|---|---|
| **Reminders** | read, create, edit, complete, delete one at a time, subtasks, native tags | no list deletes, no bulk deletes; your own rules served to every client |
| **Calendar** | read, create, edit events | same delete limits |
| **Contacts** | search | read-only, by construction |
| **Notes** | search, read, create | no edit, move or delete |
| **Mail** | search, read, drafts | **sending is held for your phone approval**; no delete, move, forward or rules |
| **Messages** | read history | **sending is held for your phone approval**, saved contacts only |

Also: an **offline cache and write queue** (your phone keeps working while the Mac sleeps; changes replay in order
when it is back), **push alerts** when the Mac stays down, and a **security log** you can actually read.

## How it works

<p align="center"><img src="assets/architecture.svg" alt="Architecture: phone, Anthropic cloud, gateway, Mac bridge, Apple apps" width="900"></p>

1. **Bridge (Mac):** wraps the Apple apps as MCP tools, listens on loopback only (Tailscale forwards to it), needs a bearer token.
2. **Gateway (always-on Linux box):** the only public surface. Google sign-in for one account, rate limiting,
   a deny-by-default tool allowlist, untrusted-content labels, held sends, offline queue, logs.
3. **Approval:** a send creates a pending request and pings your phone; the link opens a page showing the exact
   recipient and text; only the Approve button on that page sends. Links are single use and expire in 10 minutes.

## Quick start

You need: a Mac (macOS 15), a small always-on Linux box (a Raspberry Pi is fine), [Tailscale](https://tailscale.com)
with Funnel, a Google OAuth client, a Claude plan that supports custom connectors, and optionally [ntfy](https://ntfy.sh)
for push approvals. Full walkthrough: **[docs/SETUP.md](docs/SETUP.md)**. The short version:

```bash
# On the Mac: bridge, permissions app, launch agent, keep-awake while plugged in
bash mac/scripts/install.sh
sudo bash mac/scripts/install-power.sh

# On the Linux box: secrets, personal config, gateway service
cp personal.example.toml personal/personal.toml   # then edit it
sudo bash pi/scripts/install.sh
```

Then add `https://<your-host>/mcp` as a custom connector in Claude and sign in.

## Make it yours

Everything personal lives in one file that is never committed: [`personal.example.toml`](personal.example.toml)
(sender addresses, signatures, the path to your own rules file). The packaged
[`reminders_system.example.md`](pi/gateway/src/cider_gateway/reminders_system.example.md) is a generic starting
point for the rules your assistant follows (lists, titles, tags, notes, triage); replace it with yours.

## Layout

```
mac/bridge/     MCP bridge for Apple apps (Python, FastMCP)           mac/app/   permissions app wrapper
pi/gateway/     public gateway: OAuth, allowlist, approvals, queue    pi/systemd/ pi/scripts/
tools/          export + privacy scanner, skill generator
docs/           setup, security model, tool reference
```

## Limits (honest list)

- Reminders: the tools cannot create repeat rules or alerts, and Apple exposes no API for Smart Lists.
  Native tags need a third-party Shortcut you install and inspect yourself; otherwise tags are text in the notes.
- Notes cannot be edited or deleted through this; Contacts are read-only; no mail attachments.
- It needs a Mac that stays on, awake and logged in. After a reboot, FileVault needs your password once.
- Internal identifiers (launch agent, app bundle, Keychain item) still use the project's earlier working name
  `ciderpress`; they are stable on purpose so existing macOS permissions keep working.

## Contributing and security

Issues and PRs welcome. Run `python tools/pii_scan.py .` before pushing: it fails if anything personal slipped in.
Report vulnerabilities privately: see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE).
