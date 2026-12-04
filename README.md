# Undervisited Radar — Rank the Next Roblox Breakout

[![make.fun · u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![Rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/jamete21/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![Reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/jamete21/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

A forecaster that reads one weekly snapshot of small Roblox games and ranks the
up to 10 it expects to pass 100,000 total visits within the next 30 days. Only
games under 25,000 visits are eligible. The entry is a single Python 3 file,
standard library only, fully deterministic, and runs in about 15 ms per
snapshot — far inside the 2-second cap.

## How it works

A real breakout is a smooth, sustained grower, not a one-day wonder. The
forecaster was built from first principles against the 12 public practice
snapshots:

- **Smooth exponential growth.** For every game with at least 7 nonzero days,
  it fits log(daily visits) against day over the last 10 nonzero days. The
  slope is the daily growth rate and the fit's R² is its smoothness. True
  breakouts are smooth growers (R² near 0.9); one-day spikes have a steep
  slope but a poor fit, so the effective growth rate is
  `slope × R²⁴ × quality × platform drift` — spikes die, smooth growers live.
- **Staying power.** The growth rate is scaled by a quality factor built from
  the game's favorites share and its average session length, both noisy
  signals that a game keeps its players.
- **Projection.** The fitted level (not the noisy last days) is projected
  forward 30 days, with growth sustained for 20 days then flat, and added to
  the game's current visits. Games projected to reach at least 70% of the
  100,000-visit bar are picked, ranked by projected final visits, at most 10.
- **Fading-spike guard.** A spike in the last days inflates both the slope and
  the fitted level of the log-linear fit, so a spiked game can project far
  above the bar while its real future is decay. A game is never picked when
  its peak over the last 3 days is more than 5× the median of the days before
  it and its last day has already fallen below 75% of that peak. A smooth
  grower passes this test by construction, and on the practice snapshots the
  guard removes only false positives — never a true breakout.
- **Young games.** Games with fewer than 7 nonzero days have no trend to fit;
  their future is estimated from their last day's visits times a launch
  multiplier that grows with quality and with the week's platform drift.
- **Dead weeks.** When a week holds almost no smooth, strongly growing games
  (none, or at most two on a flat platform), nothing is expected to break out
  and the answer is the empty list — the only answer that scores on a
  no-breakout week.

## Running it

Harness mode (how the grader runs it) — no arguments; it reads every `*.in`
file in the input directory and writes one `<id>.out` per case:

```sh
MAKEFUN_INPUT_DIR=/input MAKEFUN_OUTPUT_DIR=/output python3 main.py
```

Single-file mode, for local testing — one snapshot in, one answer out:

```sh
python3 main.py path/to/p01.in
```

The answer is `{"ranked": ["g123", "g45", ...]}`.

## Verification

Graded locally with the kit's own grader (`node cli/makefun.mjs grade-local
--kit . --bot <repo> --driver process`): **100 of 100 points, 13 of 13
public examples passed**, and the grader's regrade reproduces the outputs
byte for byte across runs.

## License

MIT — see [LICENSE](LICENSE).
