# Quippy 7 • Preview pack

All 21 original game IDs remain available with original rules by default. The 19 previews share the existing `7.0-preview` identifier so the first three previews and saved queues work with the same host controls. Classic Quippy and Player Prompts have no preview.

## Run a session

Use Python 3.11 or later. From the source folder run the following commands.

```sh
python -m pip install -r requirements.txt
python -m quippy.cli --headless --bind 127.0.0.1 --port 8080
```

Open the [local menu](http://127.0.0.1:8080/). Choose a game, then **7.0 Preview** under Game rules. The loopback address works on one computer. For phones on a trusted LAN, use `--bind 0.0.0.0` and the LAN address printed by the server. Use a fresh room for each independent group. Return to the lobby and choose **Original rules** to roll back with the same room code and players.

On the host dashboard select a Party night preset, edit or remove individual entries, save the queue and choose **Next Playlist Game**. Check the required group size before starting. A disconnected player still occupies a seat. The server checks upcoming games again at each transition. Return to the lobby to substitute a compatible game if someone leaves. A new saved queue starts from its first entry.

| Party night | Games in order | Preview group |
|---|---|---|
| Friendship Destroyer | Hive Mind → The Impostor → Bluff Battle | 4–12 |
| Corporate Failure | Terrible Investments → The Deal Room → Disaster Department | 3–8 |
| Creative Catastrophe | Doodle Duel → Absolute Cinema → Chain Reaction | 3–8 |
| Big Brain | Black Box → Loose Ends → Certified Liar | 3–10 |
| Absolute Mayhem | Understaffed → Absolute Chaos → The Court of Quippy | 3–8 |
| Everyone Is an Idiot | Context Collapse → Quippy News Network → Hive Mind | 3–12 |

## What to try

| Preview | Decision to test |
|---|---|
| Understaffed | Reserve a route before packing, correct a changed address, and decide whether to spend 40 points on the next shift. |
| Absolute Cinema | Choose production details, write dialogue and see the prop return in the callback. Local export requires every player to opt in before choosing a casting task. The TV must also enable capture. |
| Disaster Department | Pick a sector, challenge the leading package with a custom plan and track the effect of a promise or refund three crises later. |
| Doodle Duel | Draw, adapt a friend's work in five strokes and guess both assignments. Guesses use literal prompt matching. |
| Hive Mind | Replace or pass on a question, predict privately, optionally explain a choice and let the subject reveal it. |
| Absolute Chaos | Use a practice tap or request timing-light challenges in the opening demonstration. The pool has ten challenges and each session has eight slots. |
| The Impostor | Commit to a location and encounter, question a witness and accuse privately. A detective gets one private check at six players and a witness gets extra information at seven. |
| Loose Ends | Pin the museum evidence, choose two checks, correct a clock and link the evidence to a named suspect and time. |
| Black Box | Spend a credit, challenge a theory, then predict three unseen inputs. |
| The Deal Room | Counter a private offer, nominate an auction lot and find a mutual partner for the final market. |
| Terrible Investments | Price and sketch a product, invest in a rival and manage two operating cycles. |
| The Court of Quippy | Demand a five-word argument, then compare jury verdicts across parallel cases. |
| The Defendant | Examine an exhibit and compare the initial and final anonymous jury distributions. |
| Context Collapse | Find the original question among player submissions. Matching entries share credit. |
| Chain Reaction | Write a consequence from the previous link, guess the starting incident and choose the turning point. |
| Quippy News Network | Choose a producer interruption and lead feed, then correct the bulletin and hear the wrap-up. |
| Breaking News | Compare early publication, verification, correction and withdrawal across three fictional stories. |
| Certified Liar | Spend a chip on a clue and revise a wager after seeing the room’s confidence. |
| Bluff Battle | Flag a suspicious entry, write a defence and decide whether to double down. |

## First group session

Use the same group for both rulesets and alternate which goes first across groups. Use the host lobby to switch and check that everyone keeps their identity. Start muted and try a remote phone at 360 CSS pixels. Record only aggregate results with permission.

1. **Understaffed, six players.** Ask for a recipe during practice. Skip to service and check the new rail. Send a rush order to a wrong address, pause during the return and reconnect Packing. Ask who can rescue the order and how much it is worth. In shift three, compare a three-second delivery with the single instant lift. Both require an address.
2. **Absolute Cinema, six or twelve players.** Ask one writer to miss a deadline. After the premiere, privately ask each player which moment they created. Flag missing dialogue, unreadable captions, production choices that felt invisible and callbacks that made no sense.
3. **Disaster Department, eight players.** Have each pair propose both options in its department. Try building a custom plan with a bridge loan and watch the next ledger. Ask which decision caused the bill and whether 15 seconds felt sufficient. On a repeat run, leave confirmation to the endorsement fallback.

Ask individually whether players would replay, switch or stop. Keep original rules as default while testing. These checks do not establish enjoyment or balance.

## Group-test protocol

The worksheet in `docs/playtest.csv` has eight independent group slots per preview. The first four slots cover first-time groups and the other four cover returning groups. Alternate the order of the two rulesets. Use one row per game and group. Empty fields mean unmeasured. Get agreement before recording anonymous aggregate observations. Leave names, free text, drawings, recordings and private clues out of the sheet.

1. Observe time until the first meaningful action, avoidable waits, corrections, successful recoveries and whether anyone could skip instructions.
2. Repeat with a muted TV, reduced motion, one remote phone, one 360-pixel phone and a mid-round reconnect. Test minimum, typical and maximum groups.
3. Ask privately what happened, when the player waited, what they would change and whether they would replay, switch or stop. Record counts only. Ask whether the story involved another player.
4. For Doodle Duel, check whether the room reacts before the assignment reveal. For Hive Mind, watch for pressure to disclose. For Absolute Chaos, compare remote and local results. Try Alibi only after this group session.
5. Review each game independently. Rework games that still draw little replay interest after two iterations. Keep showcase promotion and default changes separate from testing.

## Automated verification

Run from the project root. The browser smoke test additionally needs Playwright and Chromium. The socket benchmark uses WebSockets and either FFmpeg with Flite or the optional Pocket TTS dependencies. It binds only to loopback. The full Python suite needs HTTPX for FastAPI tests.

```sh
python -m unittest discover -s tests -v
PYTHONPATH=. python tools/stress_previews.py
PYTHONPATH=. python tools/check_studio_ui.py
PYTHONPATH=. python tools/simulate_company.py --version both --seeds 500 --workers 2 --csv /tmp/company-balance.csv
PYTHONPATH=. python tools/benchmark_preview.py
PYTHONPATH=. python tools/benchmark_studio.py
PYTHONPATH=. QUIPPY_BENCH_POCKET=1 QUIPPY_TTS_THREADS=1 python tools/benchmark_studio.py
```

The stress run covers 19 games, 10 seeds and two plays per room, with simulated connection changes. The Chromium test uses a local host and three 360-pixel player sessions to exercise preset selection, both Doodle Duel layers, draft recovery and guessing. It does not simulate three independent people.

In 500 seeds per group size, random preview company survival was 45, 97, 90, 91, 59 and 54 for three through eight players. Forecast-aware planning survived 500 of 500 at every group size. The policy sees the current report and assumes perfect coordination. The baseline original random policy survived 499 of 500 at three and 500 of 500 at each larger size.

One local run of 10 flagship rooms with 60 simulated players gave a 0.685 ms 95th percentile for the action and projection step. A separate 80-socket run with six phones, a host and a TV per room measured 120 host acknowledgements in each condition. The 95th percentile was 29.11 ms muted and 56.92 ms under competing Pocket TTS Sidekick jobs. Only one clip completed in the timed window. These measurements do not establish WAN fairness, long-run speech throughput or production capacity. The custom voice model required separately authorised weights.

## Release boundaries

This is a playable preview build. The social prototypes and Alibi have not passed a group session. No human replay, accessibility or enjoyment data has been collected. The worksheet is local and optional. No automatic analytics service is installed.

The game pool uses a limited authored deck. Some roadmap ideas remain open, including extra Doodle and Hive variants, the accomplice and unreliable witness, full HR and Legal departments, and additional sector-specific crises. Several games use shared animated cards and text cues while their custom illustrated sets and sound design remain unfinished. Silent Orchestra uses visual taps and a short synthesized ensemble. The timing-light selection may revisit the steering mechanic. Exact reaction-time rankings and full character-specific voice casting are pending. The live Railway service and production voice worker have not been changed.
