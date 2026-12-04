"""Undervisited Radar: rank the Roblox games most likely to break out.

Reads one snapshot ({"snapshot_date": ..., "games": [...]}) from the single
*.in file under /input and writes {"ranked": [...]} to /output/<id>.out.

Method, from first principles on the 12 public practice snapshots:

* A breakout is a smooth, sustained grower.  For every game with at least
  7 nonzero days we fit log(daily visits) against day (last 10 nonzero
  days): the slope is the daily growth rate and the R^2 of that fit is the
  smoothness.  True breakouts are smooth exponential growers (R^2 ~ 0.9);
  one-day spikes that fade have a steep slope but a low R^2, so the
  effective growth rate is slope * R^2^4, which kills spikes.
* Staying power shows, noisily, in favorites share and session length, so
  the growth rate is scaled by a quality factor built from both.
* The fitted level (not the noisy last days) is projected forward 30 days
  with the effective growth rate sustained for up to 20 days, then flat;
  the projection plus current visits is the expected final visit count.
* Very young games (fewer than 7 nonzero days) have no usable trend: their
  expected future is their last day's visits times a launch multiplier
  that grows with quality and with the week's platform drift.
* Platform drift (late-week vs early-week total daily visits over all
  games) scales every growth rate: viral weeks grow faster.
* A week with almost no smooth strong growers (at most 1, or at most 2
  with a flat platform) is a week where nothing breaks out: answer [].
  Otherwise return, ranked by projected final visits, the games whose
  projection reaches at least 70% of the 100k breakout bar, at most 10.
* A one-day spike that fades is not a breakout, however tall it is.  The
  log-linear fit is fooled by spikes: a spike in the last days drags both
  the slope and the fitted level up, so a spiked game projects far above
  the bar while its real future is decay.  A spike is fading when its
  peak over the last 3 days is many times the median of the days before
  it and the last day has already fallen well below that peak; such a
  game is never picked, however high its projection.  A smooth grower
  fails this test by construction (its last day is at or near its peak),
  and on the 12 practice snapshots the guard removes only false
  positives, never a true breakout.

Deterministic: no randomness, no clock, no environment reads beyond the
input/output directories.  Pure standard library, well under the 2 s cap.
"""

import json
import math
import os
import statistics
import sys

INPUT_DIR = os.environ.get("MAKEFUN_INPUT_DIR") or os.environ.get("INPUT_DIR") or "/input"
OUTPUT_DIR = os.environ.get("MAKEFUN_OUTPUT_DIR") or os.environ.get("OUTPUT_DIR") or "/output"

BREAKOUT_BAR = 100000.0
ELIGIBLE_MAX = 25000
HORIZON = 20          # days the fitted growth rate is sustained
R2_POWER = 4.0        # smoothness exponent: spikes die, smooth growers live
GROWTH_CAP = 0.30     # cap on the effective daily growth rate
PICK_FRACTION = 0.7   # pick games projected to reach this share of the bar
YOUNG_BASE = 20.0     # launch multiplier for games with < 7 nonzero days
MAX_PICKS = 10
SPIKE_PEAK_MULT = 5.0  # fading-spike guard: last-3-days peak vs earlier median
SPIKE_DECAY_MAX = 0.75  # fading-spike guard: last day below this share of peak


def game_features(game):
    """Slope, smoothness and fitted level of log daily visits."""
    daily = game.get("daily_visits") or []
    points = [(i, math.log(v)) for i, v in enumerate(daily) if v > 0]
    slope = 0.0
    r2 = 0.0
    level = 0.0
    if len(points) >= 3:
        points = points[-10:]
        n = len(points)
        mx = sum(p[0] for p in points) / n
        my = sum(p[1] for p in points) / n
        den = sum((p[0] - mx) ** 2 for p in points)
        if den > 0:
            slope = sum((p[0] - mx) * (p[1] - my) for p in points) / den
            intercept = my - slope * mx
            ss_tot = sum((p[1] - my) ** 2 for p in points)
            ss_res = sum((p[1] - (intercept + slope * p[0])) ** 2
                         for p in points)
            if ss_tot > 0:
                r2 = 1.0 - ss_res / ss_tot
            level = math.exp(intercept + slope * (len(daily) - 1))
    return {
        "id": game["id"],
        "visits": game["visits"],
        "fav": game["favorites"] / game["visits"] if game["visits"] else 0.0,
        "sess": float(game["avg_session_min"]),
        "last1": daily[-1] if daily else 0,
        "nonzero": len(points),
        "slope": slope,
        "r2": max(0.0, min(1.0, r2)),
        "level": level,
    }


def platform_drift(games):
    """Late-week over early-week total daily visits across all games."""
    n = 0
    for game in games:
        daily = game.get("daily_visits") or []
        n = max(n, len(daily))
    if n < 4:
        return 1.0
    half = n // 2
    early = 0.0
    late = 0.0
    for game in games:
        daily = game.get("daily_visits") or []
        early += sum(daily[:half])
        late += sum(daily[half:])
    if early <= 0:
        return 1.0
    return (late / max(1, n - half)) / (early / max(1, half))


def quality(feat):
    """Staying-power factor from favorites share and session length."""
    fav_part = min(feat["fav"] / 0.06, 1.6)
    sess_part = min(feat["sess"] / 16.0, 1.6)
    return 0.5 * fav_part + 0.5 * sess_part


def projected_final(feat, week_factor):
    """Expected visits 30 days after the snapshot."""
    q = quality(feat)
    if feat["nonzero"] >= 7:
        smooth = feat["r2"] ** R2_POWER
        growth = max(-0.10, min(feat["slope"], 0.35))
        growth = growth * smooth * q * week_factor
        growth = max(-0.10, min(growth, GROWTH_CAP))
        base = feat["level"]
        if base <= 0:
            base = float(feat["last1"])
        if growth <= 0:
            future = base * 30.0 * 0.8
        else:
            total = 0.0
            for day in range(1, 31):
                total += math.exp(growth * min(day, HORIZON))
            future = base * total
        return feat["visits"] + future
    # Young launch: no trend to fit; the explosion is a lottery weighted
    # by quality and by how alive the platform is this week.
    multiplier = YOUNG_BASE * q * week_factor * week_factor
    return feat["visits"] + feat["last1"] * multiplier


def is_fading_spike(game):
    """True when a game's recent jump is a spike already fading away.

    Derivation: a sustained grower climbs day after day, so its last day
    sits at or near its recent peak.  A spike instead jumps far above
    the game's own earlier level and then falls: the peak of the last 3
    days is many times the median of the days before them, while the
    last day has already dropped well below that peak.  Both halves of
    the test are needed: a fast smooth grower can clear the peak test
    (its level rises several-fold over the window) but fails the decay
    test, and a noisy flat game can dip below its peak but fails the
    peak test.  Games with fewer than 7 nonzero days have no earlier
    level to compare against, so they are never flagged here.
    """
    daily = game.get("daily_visits") or []
    nonzero = [v for v in daily if v > 0]
    if len(nonzero) < 7 or len(daily) < 4:
        return False
    tail = daily[-3:]
    head = [v for v in daily[:-3] if v > 0]
    if len(tail) < 3 or not head:
        return False
    base = statistics.median(head)
    if base <= 0:
        return False
    peak = max(tail)
    return peak > SPIKE_PEAK_MULT * base and daily[-1] < SPIKE_DECAY_MAX * peak


def forecast(snapshot):
    games = snapshot.get("games") or []
    drift = platform_drift(games)
    week_factor = max(0.85, min(drift, 1.6)) ** 0.5

    feats = []
    by_id = {}
    for game in games:
        if game.get("visits", 0) >= ELIGIBLE_MAX:
            continue
        feats.append(game_features(game))
        by_id[game["id"]] = game
    if not feats:
        return []

    # How many smooth, strongly growing games does this week hold?  A
    # breakout week always has several; a dead week has at most one or
    # two on a flat platform.  With no smooth grower at all there is
    # nothing to rank, whatever the platform does.
    smooth_strong = sum(
        1 for f in feats
        if f["nonzero"] >= 7 and f["slope"] > 0.08 and f["r2"] > 0.7
    )
    if smooth_strong == 0 or (smooth_strong <= 2 and drift < 1.08):
        return []

    ranked = sorted(
        ((projected_final(f, week_factor), f["id"]) for f in feats),
        key=lambda item: (-item[0], item[1]),
    )
    # A fading spike projects far above the bar on a fit its own spike
    # inflated, but its future is decay, not growth: never pick it.
    return [gid for proj, gid in ranked
            if proj >= PICK_FRACTION * BREAKOUT_BAR
            and not is_fading_spike(by_id[gid])][:MAX_PICKS]


def main():
    # Single-file mode (local testing): python3 main.py <path>.in
    if len(sys.argv) > 1:
        in_path = sys.argv[1]
        case_id = os.path.splitext(os.path.basename(in_path))[0]
        with open(in_path, encoding="utf-8") as handle:
            snapshot = json.load(handle)
        picks = forecast(snapshot)
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        out_path = os.path.join(OUTPUT_DIR, case_id + ".out")
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"ranked": picks}) + "\n")
        return 0

    # Harness mode: no arguments; process EVERY *.in file in INPUT_DIR
    # and write one <id>.out per case to OUTPUT_DIR.
    in_files = []
    if os.path.isdir(INPUT_DIR):
        in_files = sorted(
            name for name in os.listdir(INPUT_DIR) if name.endswith(".in")
        )
    if not in_files:
        return 0
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    for name in in_files:
        case_id = os.path.splitext(name)[0]
        in_path = os.path.join(INPUT_DIR, name)
        with open(in_path, encoding="utf-8") as handle:
            snapshot = json.load(handle)
        picks = forecast(snapshot)
        out_path = os.path.join(OUTPUT_DIR, case_id + ".out")
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"ranked": picks}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
