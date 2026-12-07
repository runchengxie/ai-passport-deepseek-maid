# Voice terminal follow-up

Owner requested the remaining stability experiments and user-experience work. Routine
choices below are implementation decisions, delegated to the agent, not new user promises.

Keep ESP-IDF/C++ firmware and Python backend. Prefer small changes to existing APIs over
replacing the UI, transport or audio engine. Preserve persistent keys, partition layout,
voice configuration, token limits, 24-second live speech bounds and physical volume keys.

- Install the already merged LIGHT diagnostic app only after a verified full backup.
  Capture finite idle and owner-operated subtitle/audio phases, then restore ordinary Wi-Fi
  using another fresh backup. Fault-free finite checks are not a corruption fix or long-run pass.
- Text-answer mode defaults to concise replies (40 Chinese characters); explicit requests
  for explanation/story/steps may use up to 80 characters. Audio-only Realtime keeps its
  existing short budget. This changes instructions, not token/audio maxima, and actual
  generation still needs bounded live acceptance. No automatic multi-turn paid stress.
- Classify provider timeout, unavailable service and authentication/quota rejection into
  fixed localized codes; keep unknown errors generic and never transmit exception details.
  Device Wi-Fi/backend transport failures remain local and distinct from provider errors.
- Add a settings entry to review the current turn's assistant reply on static UTF-8-safe pages.
  Starting another recording or receiving user/STT text clears it before cache replacement;
  this is per-turn review, not persistent history. This avoids retaining another glyph cache
  in C3 RAM and prevents stale text after a failed next turn.
  Preserve short volume keys and long max/mute gestures outside settings. Review remains
  a menu state (wake inhibited); UP/DOWN pages, OK returns to settings. Retain at most
  1024 bytes, truncate on codepoint boundaries, show a truncation hint, never persist text.
- Add opt-in JSON export to the offline doctor: fixed check statuses only, no file paths,
  hosts, credentials, transcripts, provider requests or device probing. Refuse overwrite.

Alternatives: auto-expanding every reply obscures the character and changes idle behavior;
repurposing volume keys changes existing controls; a new renderer increases the fault
surface. Use the existing settings panel and catalogs instead.

Output pools, stack reductions and driver replacement remain evidence-gated experiments.
Custom wake training stays deferred and power acceptance needs real measuring equipment.
