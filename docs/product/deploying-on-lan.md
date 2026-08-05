<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

# Deploying TherapyNotes on your home LAN

This guide hosts TherapyNotes on one machine (e.g. a Mac Studio) and lets a small number of
therapists on the same home network use it from their own computers' browsers, over HTTPS.

It is the **Multi-user LAN "slice D"** deployment: one encrypted front door, every other part of the
system kept private inside the host. Everything before this point (login, per-therapist data,
per-therapist cloud keys) was built loopback-only; this is what makes it safe to reach across the LAN.

> **Threat model & honest bounds.** This is designed for a **trusted home network** — a handful of
> therapists you know, on a router you control. It is not hardened for a hostile network or the public
> internet (no public exposure, no port-forwarding — see "What this does NOT do"). The encryption keys
> live in a file on the host, so anyone with full access to the host machine can read the data; protect
> the host itself (disk encryption, a strong login, physical security).

---

## 0. What you need

- The **host**: one always-on machine (a Mac Studio / Mac mini / Linux box) with Docker installed, on
  your home LAN. It holds the database and the only copy of the notes.
- The **therapists' computers**: each on the same LAN, with a modern browser. You'll do a one-time
  certificate install on each (Section 3).
- 15 minutes.

---

## 1. First-time host setup

On the host, from the project directory:

1. **Create the secrets file** from the template:
   ```bash
   cp .env.prod.example .env.prod
   ```
2. **Fill in `.env.prod`** (open it in an editor). At minimum:
   - `TN_HOSTNAME` — the name therapists will type in their browser. The simplest choice on a Mac LAN
     is the host's own Bonjour name, e.g. `mac-studio.local` (find it in System Settings → General →
     Sharing → "Local hostname"). Macs on the LAN resolve `*.local` automatically — no router setup.
   - `API_ENCRYPTION_KEY` and `GATEWAY_ENCRYPTION_KEY` — generate each with:
     ```bash
     python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
     ```
     > ⚠️ **These two keys are the ONLY way to read the encrypted notes and saved cloud keys.**
     > Back them up somewhere **separate and safe** (a password manager). If you lose them, the
     > encrypted data is **unrecoverable**. If you change them later, everything they encrypted must be
     > re-entered (it is a wipe-and-reseed, not a migration).
   - `POSTGRES_PASSWORD` — change it from the default.
   - `OLLAMA_CLOUD_API_KEY` / `ANTHROPIC_API_KEY` — optional deployment-wide cloud keys. Leave empty to
     require each therapist to enter their own in Settings (recommended). Empty = that cloud tier is
     simply unavailable until a key is set; nothing breaks.

   Encryption-at-rest is **on** in this deployment (the two keys above): notes, client profiles, safety
   spans, and saved cloud keys are all stored encrypted. Because this is a fresh deployment, there is no
   data to convert — it just starts encrypted.

3. **Start the stack** (this is the standalone production compose — run it *alone*, not merged with the
   dev `docker-compose.yml`):
   ```bash
   docker compose -f docker-compose.prod.yml up -d --build
   ```
   The database schema is created automatically on first start. The services restart themselves on a
   host reboot or crash (`restart: unless-stopped`).

**What is now exposed:** only the front door, on `https://$TN_HOSTNAME`. The database, the inference
gateway, and the api are reachable only *inside* the host — they publish no network port. You can
confirm this:
```bash
docker compose -f docker-compose.prod.yml ps
```
Only the `caddy` row shows host ports (`0.0.0.0:443`, `0.0.0.0:80`); every other row shows a bare
container port (`8000/tcp`, `8100/tcp`, …) with no `0.0.0.0:` mapping.

---

## 2. Provision the therapists' accounts

There is **no sign-up page** — accounts are created on the host only. For each therapist:
```bash
docker compose -f docker-compose.prod.yml exec api python -m app.manage create-user
```
(It prompts for a username and password; the password is never shown or passed on the command line.)
Each therapist logs in with their own account and sees only their own clients and notes.

---

## 3. Trust the certificate on each therapist's computer (one-time)

The site uses HTTPS with a certificate from the host's own private certificate authority (CA). Browsers
don't know that CA yet, so you install its root certificate once per computer — after that, the padlock
is green and there are no warnings.

> **Do this BEFORE the first visit to the site.** The site sends a strict-transport (HSTS) header, so a
> browser that has visited once will refuse to let you click through a certificate warning. Install the
> CA first and there is no warning to click through.

On the **host**, export the CA root certificate:
```bash
docker compose -f docker-compose.prod.yml exec caddy cat /data/caddy/pki/authorities/local/root.crt > tn-root-ca.crt
```
Copy `tn-root-ca.crt` to each therapist's computer and install it as **trusted**:
- **macOS:** double-click the file → it opens Keychain Access → add it to the **login** keychain →
  find "Caddy Local Authority" → double-click → Trust → "When using this certificate: **Always Trust**".
- **Windows:** double-click → Install Certificate → Local Machine → "Place all certificates in the
  following store" → **Trusted Root Certification Authorities**.

Then browse to **`https://$TN_HOSTNAME`** (e.g. `https://mac-studio.local`) and log in.

---

## 4. Backups (do this — it's the only copy)

The host holds the only copy of every note. Back it up on a schedule you're comfortable with (weekly is
a reasonable floor for light use). Three things must be captured **together**:

1. **The database** (all notes, clients, accounts):
   ```bash
   docker compose -f docker-compose.prod.yml exec -T postgres \
     pg_dump -U therapynotes therapynotes > tn-backup-$(date +%Y%m%d).sql
   ```
   (Run this on the host; `date` is a host command, so type the real date if your shell doesn't expand it.)
2. **The saved cloud keys** (the gateway's encrypted volume):
   ```bash
   docker run --rm -v tn-prod_gateway_data:/data -v "$PWD":/backup alpine \
     tar czf /backup/tn-gateway-$(date +%Y%m%d).tgz -C /data .
   ```
   (Replace `tn-prod_gateway_data` with your actual volume name — `docker volume ls | grep gateway_data`.)
3. **`.env.prod`** — kept **separately and securely** (it holds the master keys). A database backup is
   **useless without these keys**: the notes in it are ciphertext. Store the keys somewhere different
   from the database backup so a single leak doesn't expose both.

**Restore drill** (practice it once so you know it works): on a fresh host, restore `.env.prod`, start
the stack (Section 1.3), then load the database dump:
```bash
docker compose -f docker-compose.prod.yml exec -T postgres psql -U therapynotes therapynotes < tn-backup-YYYYMMDD.sql
```
and restore the gateway volume from its tarball. Log in and confirm a note decrypts.

---

## 5. Day-to-day operations

- **Reaching it:** therapists browse to `https://$TN_HOSTNAME`. If a Mac can't resolve the `.local`
  name, confirm both machines are on the same network and that "Local hostname" is set on the host.
- **Restarts:** the stack comes back automatically after a host reboot. To restart manually:
  `docker compose -f docker-compose.prod.yml restart`.
- **Logs:** `docker compose -f docker-compose.prod.yml logs -f api` (or `caddy`, `gateway`). No note
  text or key is ever logged.
- **Cloud keys:** each therapist manages their own cloud provider key in Settings; it is used only for
  their own generation and is stored encrypted on the host. Rotating a therapist's key is just
  re-entering it in Settings.
- **Login lockout:** five wrong passwords in a row locks that account (from that computer) for a short
  while, then it clears — this is the brute-force protection. A therapist who forgets their password can
  wait it out, or you can re-provision the account on the host.

---

## What this does NOT do (deliberately, for now)

- **No public internet access.** It is LAN-only. Do not port-forward it or expose it to the internet —
  the certificate trust model assumes the private CA and the LAN. Remote access (e.g. a therapist at
  home) would be a future VPN/mesh setup, not this.
- **No automated backups.** The commands above are manual; wire them into a scheduler yourself if you
  want. (Tracked in `docs/DEFERRED-WORK.md`.)
- **No master-key rotation tooling.** Changing `API_ENCRYPTION_KEY`/`GATEWAY_ENCRYPTION_KEY` means
  re-seeding. (Tracked.)
- **Full-host compromise is out of scope.** Anyone with the host's disk *and* `.env.prod` can read the
  data. Protect the host machine itself.
