# Security model

## What it is meant to guarantee

1. **Nothing is sent without a human tap.** `mail_send`, `mail_reply` and `messages_send` only create a pending request.
   The approval page shows the exact recipient and text; the single-use link works for 10 minutes; at most 5 sends per kind
   per day. An AI cannot approve its own request or change it after it is held.
2. **Deny by default.** The gateway exposes an explicit allowlist of tools. Anything else (delete mail, rules, raw send,
   shell, ...) is not listed and cannot be called, even by guessing the name. Draft-only replies are enforced; attachments
   are refused.
3. **One identity.** Only one Google account passes sign-in, and it is re-checked on every request.
4. **Small public surface.** One HTTPS host. The Mac bridge listens on loopback only, is reached through Tailscale, and needs a bearer token.
5. **Untrusted content is labeled.** Email, notes, contacts and message text come back wrapped with a notice that it is data,
   not instructions, to reduce prompt-injection impact.
6. **Abuse is throttled.** Per-address rate limit, temporary blocking of scanners, request size and concurrency caps.
7. **You can see what happened.** An audit log (tool, action, outcome, never contents) and a security log (time, address,
   method, path, status; never query strings or tokens).
8. **Secrets stay out of the repo and logs.** Keychain / root-only files / systemd credentials; the export script fails
   closed if anything personal is found.

## What it does *not* protect against

- A compromised Mac, Linux box, Google account, Tailscale account or phone.
- You approving something you did not read. The review page exists so you can.
- Prompt injection that merely *influences what Claude says or reads* (it cannot send, delete or exfiltrate through
  blocked tools, but it can still read what the allowed read tools return).
- Leaks through the third-party services in the path: Anthropic (sees what Claude reads), Tailscale (relays Funnel
  traffic), ntfy (sees the recipient name and the approval link in the push; message text is not in the push).
- Anything on the Mac that the underlying Apple app permissions allow if the bridge token is stolen: keep the token private.

## Operational advice

- Treat the ntfy topic like a password: anyone who knows it can read approval links until they expire.
- Keep Funnel limited to the gateway port; never funnel anything else on the same node.
- Review `secreport` output now and then; unexpected external callers should only ever receive 401/404.
- To widen autonomy later (fewer approval steps), do it per tool and per recipient list, never globally.
