# 2026-12-16: Engine Zero quiescence search, move ordering and the analysis box

## What was done

### Engine analysis box (compact, toggleable)
- The box above the move list shows the engine's name and side, then Depth / Positions / Time, then the
  **best line only** with its evaluation. The line is wrapped to at most 2 rows and capped at `depth` moves.
  - Height: 192 px (was 320 with the top-5 version).
  - Move list: 752 px with the box, 960 px without.
- A **Show Analysis / Hide Analysis** button shares the Save PGN row (`MovePanel.configure(rect, toggle, analysis_on)`,
  action `"analysis"`).
- With two humans, or with the box hidden, the layout is exactly the original one: full-height list, and with two
  humans a full-width Save PGN and no toggle.
- The top-5 lines were dropped because they slowed Engine Zero about 2x (10.2 s against 4.7 s). Collecting the best
  line costs about 2%.
- Files: `analysis_panel.py`, `move_panel.py` (`_layout` / `configure`), `main.py` (`engine_playing`,
  `show_analysis`), `players.py` (`SearchInfo`, `AnalysisHistory`), `engines/random_engine.py` (template docs).

### Evaluation bug: "+1.00 after 5...Qe7" (game `games/2026-12-15_20-34-57_Human-vs-EngineZero.pgn`)
- **Not a bug in `evaluation` / `count_material`:** the material was equal (0.0).
- **The cause was the horizon effect:** the depth-4 search ended right after 6. Ng5 … 7. Nxh7 and never saw the
  recapture, so every Black move scored +1.00.
- **Fix in `engines/engine_zero.py`:**
  - `quiescence()`: at depth 0, keep searching captures, en passant and promotions, with "stand pat", and
    recognise mate and stalemate.
  - Helpers `is_capture` and `capture_order` (MVV-LVA).
  - `order_moves()`: captures first. Used in `search` and at the root, after the shuffle, so equal moves are still
    random.
- **Result:** after 5. Nf3 the evaluation is now +0.00.
- **Speed on the 9 test positions at depth 4:**

  | Version | Time |
  |---|---|
  | No quiescence | 4.8 s |
  | Quiescence, unordered | 74.2 s |
  | Quiescence + ordering | 2.9 s |

- **Verification:**
  - **Unordered reference:** written separately, with quiescence. 416 searches matched it exactly before the check
    timed out.
  - **No-pruning reference:** the 8 positions small enough for it all matched.
  - **`order_moves`:** kept every legal move exactly once, captures first, in 29,292 positions.

## Decisions
- Keep the analysis to a single best line, for speed. `SearchInfo.lines` stays a list, so multi-PV is possible later.
- The Show/Hide setting lasts for the whole session. It is not reset when switching to two humans and back.
- Positions in the analysis box now include quiescence positions. The displayed line stops at `depth`, and the
  quiescence captures are not appended.

## Pending / next steps
- Evaluation beyond material, e.g. piece-square tables. With equal material, the best lines look aimless
  (Qh5 Kd2 Kd8 Kc2).
- Possible further search work: iterative deepening, time limits, a transposition table using `board.hash`.
- The class docstring in `engine_zero.py` still describes a random engine. That is the user's text; mention it
  rather than change it.
- Older suggestions are still open: click-to-move, sounds, and PGN player names (see [[CLAUDE]] "Suggested next
  steps").

## Notes modified
- [[README]]: engine contract, quiescence and move ordering, analysis box and toggle controls.
- [[CLAUDE]]: handoff notes for the analysis box, quiescence and ordering; file map (`move_panel.py`,
  `analysis_panel.py`). Note: `CLAUDE.md` is not tracked in git, so it is not part of this commit.
