# How your data is protected

_Written for you, the clinician using this app — not for engineers. It describes what the app does
**today, in this build**. Where something isn't built, or has a limit, it says so. Nothing here is
aspirational: if you find a claim on this page the software doesn't keep, that's a bug, and we want
to hear about it._

_**Rewritten 2026-08-04.** The previous version of this page was written at the first milestone and
described the app as local-only — no cloud option, no recording, no encryption at rest. All three
have since been built, and the page had not kept up. If you are reading a copy that still says
"there is no cloud option turned on", it is out of date._

## The short version

**Notes are drafted on equipment you control. Whether anything leaves it is your choice, made one
note at a time — and when something does leave, it is de-identified first and you can read exactly
what went.**

Pick a model that runs on your own equipment and **nothing goes to anyone else at all**. Pick a
cloud model and the app removes identifying details *before* anything leaves, sends only the
de-identified text to the AI provider you chose, and restores the real names in the result on your
own equipment. You can open any draft and read the exact text that was sent.

There is no middle ground where the app quietly decides for you. The model is a per-note choice, and
every note records which one drafted it.

## The one door

Almost every part of this system is incapable of reaching the internet — the code doesn't contain
the ability to try. Exactly **one** component is allowed to talk to the outside, and everything that
leaves goes through it. Think of a single locked door in an otherwise windowless building.

That door is also where de-identification happens, and it is **fail-closed**: if it cannot confirm
the text it is about to send is clean, it refuses to send rather than sending anyway. A refusal is
the door working, not a malfunction. That there is only one door is checked automatically every time
the code changes, not merely promised on this page.

## What the de-identification does — and what it does not

Before any text goes to a cloud model, the app finds and replaces **names, dates of birth, contact
details, addresses and ID numbers** with placeholders. The provider sees `[PERSON_1]`, not your
client. When the answer comes back, the real names are restored **on your own equipment** — the
provider never had them.

**The honest limit:** no system of this kind can promise it catches *every* identifier in *every*
phrasing. It reliably catches the common forms; unusual ones can slip past. That is precisely why
the app shows you the de-identified text instead of asking you to trust it — before you send a note
to a cloud model, you can look at what will go.

Two specific gaps, because naming them is worth more than a reassuring silence: an address written
without a street type (*"2200 Broadway"*, or a street corner) may not be caught, and neither may a
non-US address format.

## Session recordings — handled more strictly than anything else

- **No recording without consent.** Before the first recording you log your client's consent, and
  the app records **your attestation** — how consent was given, when, and which consent wording you
  used. It is your professional log, not a client signature. The app refuses to record without it,
  every time, and you can withdraw it at any moment, including mid-recording.
- **Consent covers one client.** If someone else takes part — a partner, a parent — the app has no
  way to log their consent yet, and the consent wording is written for one person. You would
  document their agreement your own way, outside the app. A real limit, named rather than glossed,
  and the next thing to build in this area.
- **Recordings never go to a cloud model. No override, no setting.** Audio is transcribed on
  equipment you control. A note built from a recording cannot use a cloud model at all — the option
  is unavailable for it, by design.
- **The audio is temporary.** It is kept only so you can replay it while checking the transcript,
  and is **deleted the moment you approve** that transcript.
- **You correct the record.** The transcript is editable before it is used, and the note is built
  from your corrected version — not from what the software thought it heard.

## What is kept, and what you can destroy

A note can be built from two kinds of material, and the app treats them separately: **your own
notes** (what you typed or dictated) and **session transcripts** (word-for-word, including what your
client said). You control whether each is kept — a default for every client, an override for one
client, an override for a single session; the narrowest setting wins.

**Deleting** removes the material itself, the draft it produced, and the related safety excerpts. It
cannot be undone. Two things it deliberately does not reach, because pretending otherwise would be
the lie: a **signed note is never deleted** — only the material it was written from — and where the
AI wrote its *own* words about your session (a mindmap label, or why it thinks two ideas connect),
those are the model's paraphrase rather than a copy of your client's words, so they remain. Every
signed note carries a panel showing exactly what is still held for it, and what was deleted.

**Archiving** a client hides them from your working list and destroys nothing.

## Storage on equipment you control

Your notes, your client list and everything you type live in a database on equipment you control.

**Encryption at rest is available, and is switched on by whoever set up your installation** — a
deployment setting, not something that is simply always true. Rather than have this page guess, the
app tells you the truth about *your* installation: the "How your data is protected" page inside the
app reads the running system and reports whether encryption at rest is on. If it cannot confirm, it
says nothing rather than claiming it.

If more than one clinician uses the same installation, each sees only their own clients and notes,
and each holds their own AI-provider keys.

## What the app checks — and what stays your judgment

- **Quotes are verified.** Where a draft attributes something to your client, the app checks it
  against what was actually said. A note that quotes nothing is displayed differently from one that
  was checked — "nothing to check" and "everything checked out" must never look the same.
- **Safety-critical content is flagged.** The app scans for statements about risk to self or others
  and surfaces them for your review. A second pair of eyes, **not** a replacement for yours.
- **Everything is a draft until you sign it.** Read what the app writes before it goes in a chart,
  the same as you would with any assistant.

## The bottom line

The claim this app makes is not "trust us". It is: **you choose what leaves, you can read exactly
what left, and you can look at the code.** Where something isn't built, or carries a limit, this
page says so — and the technical honest-state record kept alongside the source goes further still.
