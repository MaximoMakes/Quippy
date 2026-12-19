# Quippy 7.0 preview

The 21 original catalogue IDs and rules remain available and remain the default. Select 7.0 Preview in the menu's Game rules field or the host's lobby Game rules dropdown; it cannot be switched during an active game. The host can queue the three-game test playlist. Returning to original rules keeps the room, player identities, avatars and narrator.

## Playable redesigns

- **Understaffed (3–8):** Three rotating shifts, a 20-second guided opening (progress carries forward), separate kitchen/packing/dispatch information and ticket lanes. Share notes, plate two ordered ingredients, pack and seal, then route to a booking. Warm-started tickets give every player a task, errors return an order to an earlier station, a changed reservation and finite express lift escalate the service. A disconnected station is covered by a connected player. TV ticket rail is redacted.
- **Absolute Cinema (3–12):** Three films, rotating writers/directors, casting, opening, interruption, rescue and callback. Accepted dialogue is never silently dropped; a complete captioned premiere plays independently of voice completion. One optional non-self award on a contribution, ties shared and no personal points. Voice cache prepares finalized lines only.
- **Disaster Department (3–8):** Five linked crises, private departmental forecasts, a three-token budget, proposals/endorsements, revised report, rotating manager, timeout fallback and deterministic resource ledger. Outstanding obligations carry forward; an emergency restructuring keeps the group playing.

## Verification commands

```sh
python -m unittest discover -s tests -v
PYTHONPATH=. python tools/simulate_company.py --version both --seeds 500 --workers 2 --csv /tmp/company-balance.csv
PYTHONPATH=. python tools/benchmark_preview.py
```

500 seeds per policy and player count (24,000 simulations across both engines).
Original random survival: 499/500 at three players and 500/500 at each of four through eight.
Preview random survival: 46, 113, 100, 84, 55, 59 out of 500 for three through eight. Current-report-aware planning survives 500/500 at each count; the policy has no future incident access, but assumes perfect planning/communication. This is a balance check, not human playtest evidence. Ten-room local action/projection benchmark: 60 simulated players, 4,072 attempted actions, p95 0.898 ms per room step (no transport, browser, or voice inference).

## Release boundaries

This is an opt-in technical preview, not the completed 7.0 release. The initial balance and pacing are provisional. The later 18 redesigns, larger scenario libraries, fully bespoke artwork and sound cues, audience interventions, durable anonymous playtest metrics and real multi-device browser/voice load testing remain follow-up work. No human replay or communication criterion has been measured. Keep the original rules default until those tests justify changing it. The existing native voice worker and CPU allocation remain unchanged; the balance simulator uses at most two processes.
