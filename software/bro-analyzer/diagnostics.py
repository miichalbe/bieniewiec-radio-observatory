"""Exploratory RFI state and persistent narrowband candidate rules."""
import numpy as np

STATE_METHOD = "bro.relative-noise-state/1"
NARROW_METHOD = "bro.narrowband-relative/1"
US = 1_000_000


def noise_states(starts, sessions, background, eligible, candidates, period_rows, groups, parsed_time):
    """Five-minute flags relative to eligible same-session daily P20.
    'quiet_candidate' means relatively low power, not verified quiet sky.
    Periodicity is a contextual hourly flag, not five-minute detection.
    """
    state = np.full(len(starts), "unknown", dtype="U20")
    tone = np.full(len(starts), "unknown", dtype="U12")
    baselines = {s: np.percentile(background[(sessions == s) & eligible], 20)
                 for s in set(sessions) if np.count_nonzero((sessions == s) & eligible) >= 60}
    hourflags = {}
    for ts, session, rank, _, _, amp, r2 in period_rows:
        key = (round(parsed_time(ts).timestamp()*US), session)
        hourflags[key] = hourflags.get(key, False) or (amp >= .2 and r2 >= .15)
    rows = []
    for bucket, session, ix in groups(starts, sessions, 300):
        q = ix[eligible[ix]]
        flag = "unknown"
        base = baselines.get(session)
        if base is not None and len(q) >= 15:
            if np.any(candidates[q]):
                flag = "impulsive"
            elif np.median(background[q]) > base + .4:
                flag = "elevated"
            else:
                flag = "quiet_candidate"
            state[q] = flag
        hour = hourflags.get((bucket // (3600*US)*(3600*US), session))
        tone[q] = "unknown" if hour is None else ("present" if hour else "not_detected")
        rows.append((bucket, session, len(ix), len(q), flag, tone[q[0]] if len(q) else "unknown",
                     float(base) if base is not None else ""))
    return state, tone, rows


def narrowband(starts, ends, sessions, means, background, eligible, broadband, freq, mask):
    """Transient 1–5 contiguous bins >6 dB above same-session spectral shape,
    after removing broadband median power. Require recurrence in two adjacent records
    (within one bin); exclude known masked bins and broadband candidate intervals.
    Not a calibrated false-alarm probability; persistent carriers may be absorbed by the reference.
    """
    hits = [[] for _ in starts]
    for session in set(sessions):
        ix = np.flatnonzero((sessions == session) & eligible & ~broadband)
        if len(ix) < 60:
            continue
        shape = 10*np.log10(means[ix]) - background[ix, None]
        excess = shape - np.median(shape, axis=0)
        for k, i in enumerate(ix):
            active = np.flatnonzero((excess[k] > 6) & mask)
            for run in np.split(active, np.flatnonzero(np.diff(active) != 1)+1):
                if 1 <= len(run) <= 5 and not (
                        (run[0] > 0 and not mask[run[0]-1]) or
                        (run[-1] < len(mask)-1 and not mask[run[-1]+1])):
                    peak = run[np.argmax(excess[k,run])]
                    hits[i].append((int(run[0]), int(run[-1]), int(peak), float(excess[k,peak])))
    def adjacent(i, j, lo, hi):
        if not (0 <= j < len(starts)) or sessions[i] != sessions[j]:
            return False
        if j < i and ends[j] != starts[i] or j > i and ends[i] != starts[j]:
            return False
        return any(a <= hi+1 and b >= lo-1 for a,b,_,_ in hits[j])
    for i, groups in enumerate(hits):
        for lo,hi,peak,excess in groups:
            if adjacent(i,i-1,lo,hi) or adjacent(i,i+1,lo,hi):
                yield i, int(freq[lo]), int(freq[hi]), int(freq[peak]), excess
