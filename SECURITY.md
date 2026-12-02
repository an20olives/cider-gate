# Security policy

Cider Gate sits between an AI assistant and your personal data, so please report problems privately.

- Use GitHub's **Report a vulnerability** (Security tab → Advisories) on this repository.
- Do not open a public issue for anything that could expose someone's data or let a message be sent without approval.
- Include what you saw, how to reproduce it, and the version/commit. You will get an acknowledgement within a few days.

In scope: the gateway (auth bypass, allowlist bypass, approval bypass, request smuggling), the bridge, the install
scripts, and anything that leaks secrets or personal data into logs or the repository.
Out of scope: attacks that require physical access to the Mac or the Linux box, or a compromised Apple/Google/
Tailscale account.

See [docs/SECURITY-MODEL.md](docs/SECURITY-MODEL.md) for what the design is meant to guarantee, and its known limits.
