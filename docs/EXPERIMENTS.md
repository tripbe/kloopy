# Experiments

Ideas that are **not planned**: worth keeping with what we already found out, and looked at again
later. Agreed features are in [TODO.md](TODO.md), decisions in [DECISIONS.md](DECISIONS.md).

When an idea is reviewed, it moves to TODO.md, or its status here becomes "dropped" with the
reason, so it isn't worked out twice.

| Idea | Noted | Status |
|---|---|---|
| [Short and long flicks](#short-and-long-flicks) | 2026-12-24 | to review |
| [12 gesture directions](#12-gesture-directions) | 2026-12-24 | to review; short and long flicks look better |

For a new entry, copy this:

```markdown
## Name
**Idea:** one or two sentences.
**Why:** the problem it solves.
**Known so far:** facts and costs, and whether they are measured or estimated.
**Against it:** risks and downsides.
**Cheapest test:** what would settle it with the least work.
**Review when:** the event that makes it worth another look.
```

## Short and long flicks

**Idea:** the same 8 directions, but a long flick does something else than a short one: up to 16
actions per layer.

**Why:** more gestures without narrower angles.

**Known so far** (from the code, nothing built):

- 8 more button-map cells per layer: 8 × 8 layers × 2 bytes = 128 bytes of the macro space (about
  3.5 KB with gestures per layer).
- The firmware caps the measured distance at twice the threshold (`PK_GESTURE_TRAVEL_CAP`), so that
  turning back stays easy. "Long" needs a limit below that, a higher cap, or its own measurement.
- The gesture guide gets the movement while the ball rolls, so it could show when a flick becomes
  long. A direction without a long action should do its short one.
- The button map gets wider: flash, backup and restore, and files with 8 gestures must still load.
- Also touched: the picture, the guide's ring, profiles, layer files, presets and their collection.

**Against it:** the distance has to be learned, and a fast short flick can come out long.

**Cheapest test:** no new firmware. Read the gesture events of normal use and see whether short
and long flicks can be told apart; the cap limits what can be seen to twice the threshold.

**Review when:** 8 gestures per layer have been in daily use for a while and aren't enough.

## 12 gesture directions

**Idea:** 12 directions instead of 8.

**Why:** more gestures per layer.

**Known so far** (from the code, nothing built):

- 30° per direction instead of 45°, so 15° of room on each side instead of 22.5°. The diagonals
  move from 45° to 30° and 60°.
- 4 more cells per layer: 4 × 8 layers × 2 bytes = 64 bytes of the macro space.
- The slice count is one number in `pk_gesture_direction`, but "8" is also in the cells, the event
  protocol's directions, the guide's ring, the picture, the 4-way option, profiles and presets.
- The same wider button map as above, and existing files need their directions converted.

**Against it:** more wrong gestures, for fewer extra actions than short and long flicks.

**Cheapest test:** no new firmware. Record the angles of real flicks from the gesture events and
count how many would land in the wrong 30° slice.

**Review when:** short and long flicks are reviewed; take one of the two, not both.
