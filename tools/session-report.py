#!/usr/bin/env python3
"""Summarise stream sessions from pulled chiaki logs.

Reads the `Playback: health` lines the app writes every 5 s (StreamHealthLog.swift), splits them into
sessions and prints a side-by-side table plus flags. Standard library only; run with `python3 -I`.

    python3 -I tools/session-report.py --root DIR             # newest pull under DIR (default: ../.build/device-logs)
    python3 -I tools/session-report.py --all                # every pull, lines deduplicated
    python3 -I tools/session-report.py DIR [DIR ...]        # given pulls (or single log files)
    python3 -I tools/session-report.py --all --last 2 --csv /tmp/health.csv

Sessions start at a `Playback: Local/Remote console` route line (or when `t=` goes backwards, or the app
relaunches) and end at the `Playback: summary` line. Fields missing from older builds show as `-`.

`Playback: TEST ...` lines come from the in-stream test panel (StreamTestLog.swift):
  TEST smoothness=auto|lowest|smooth t=<stream s>s source=start|panel   the smoothness setting taking effect
  TEST mark=choppy|good n=<count> t=<stream s>s setting=... fps_in=...   a moment the tester marked
  TEST preset=competitive|cinematic|cool|custom t=... source=start|panel|menu [next_stream=yes]
  TEST bitrate=<Mbps> t=... source=start|panel [next_stream=yes]          the bitrate (next stream when chosen)
  TEST setting=<name> value=<value> t=... source=menu                     a picture setting changed mid-stream
Preset, bitrate and setting lines are listed per session under "settings timeline (TEST)".
Each health row is tagged with the setting in effect over its 5 s window (`mixed` when a switch fell inside
it); sessions that ran more than one setting get a column per setting, and every mark is listed with the
health rows within +-10 s of it.
"""
import argparse
import csv
import os
import re
import statistics
import sys
from datetime import datetime, timezone

LOG_ORDER = ["chiaki.3.log", "chiaki.2.log", "chiaki.1.log", "chiaki.log"]
LINE_RE = re.compile(r"^(\d{4}-\d\d-\d\dT[\d:.]+Z) \[(\w+)\] \[[^\]]*\] (.*)$")
FIELD_RE = re.compile(r"(\w+)=(\S+)")
NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?")
START_RE = re.compile(r"^Playback: (Local|Remote) console")
MAIN_GAP_RE = re.compile(r"^Controller: Stream health: longest main-thread gap (\d+) ms")
TEXT_FIELDS = {"smooth", "thermal", "route", "res", "codec", "granted", "smoothness", "mark", "setting",
               "source", "preset", "value", "next_stream", "battery", "depth_s", "present_iv",
               "present_split"}
TEST_PREFIX = "Playback: TEST "
MARK_WINDOW = 10
THERMAL_ORDER = ["nominal", "fair", "serious", "critical"]
STALL_MS = 100
LOW_FPS = 55


def parse_ts(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def parse_fields(text):
    out = {}
    for key, value in FIELD_RE.findall(text):
        if key in TEXT_FIELDS:
            out[key] = value
            continue
        m = NUM_RE.match(value)
        if m:
            num = float(m.group(0))
            out[key] = int(num) if num.is_integer() and "." not in m.group(0) else num
        else:
            out[key] = value
    return out


def log_files(path):
    if os.path.isfile(path):
        return [path]
    found = {}
    for root, _, names in os.walk(path):
        for name in names:
            if name in LOG_ORDER and name not in found:
                found[name] = os.path.join(root, name)
    return [found[n] for n in LOG_ORDER if n in found]


def read_lines(dirs):
    seen = set()
    lines = []
    for d in dirs:
        for f in log_files(d):
            with open(f, encoding="utf-8", errors="replace") as fh:
                for raw in fh:
                    raw = raw.rstrip("\n")
                    if raw in seen:
                        continue
                    m = LINE_RE.match(raw)
                    if not m:
                        continue
                    seen.add(raw)
                    lines.append((parse_ts(m.group(1)), m.group(2), m.group(3)))
    lines.sort(key=lambda x: x[0])  # stable: same-ms lines keep file order
    return lines


class Session:
    def __init__(self, start):
        self.start = start
        self.rows = []
        self.summary = None
        self.main_gaps = []
        self.decoder_events = 0
        self.thermal_notes = []
        self.switches = []  # TEST smoothness lines, in order
        self.marks = []  # TEST mark lines, in order
        self.events = []  # TEST preset, bitrate and setting lines, in order


def test_kind(f):
    if "smoothness" in f:
        return "switches"
    if "mark" in f:
        return "marks"
    if "preset" in f or "bitrate" in f or ("setting" in f and "value" in f):
        return "events"
    return None


def parse_test(msg, ts):
    f = parse_fields(msg[len(TEST_PREFIX):])
    f["_ts"] = ts
    t = f.get("t")
    if isinstance(t, str):
        m = NUM_RE.match(t)
        f["t"] = float(m.group(0)) if m else None
    return f


def split_sessions(lines):
    sessions = []
    cur = None
    pending = []  # TEST lines seen before their session's first health row

    def new_session(start):
        nonlocal pending
        s = Session(start)
        for f in pending:
            getattr(s, test_kind(f)).append(f)
        pending = []
        return s

    for ts, level, msg in lines:
        if msg.startswith(TEST_PREFIX):
            f = parse_test(msg, ts)
            if test_kind(f) is None:
                continue
            last_t = cur.rows[-1].get("t") if cur is not None and cur.rows else None
            stale = (cur is None or cur.summary is not None
                     or (isinstance(last_t, (int, float)) and isinstance(f.get("t"), (int, float))
                         and f["t"] < last_t - 10))
            if stale:
                pending.append(f)
            else:
                getattr(cur, test_kind(f)).append(f)
            continue
        if START_RE.match(msg) or msg.startswith("App: File descriptor limit raised"):
            cur = new_session(ts) if START_RE.match(msg) else None
            if cur:
                sessions.append(cur)
            continue
        if msg.startswith("Playback: health "):
            f = parse_fields(msg[len("Playback: health "):])
            f["_ts"] = ts
            if cur is None or (cur.rows and f.get("t", 0) < cur.rows[-1].get("t", 0)) or cur.summary:
                start = ts
                if isinstance(f.get("t"), (int, float)):
                    start = datetime.fromtimestamp(ts.timestamp() - f["t"], timezone.utc)
                cur = new_session(start)
                sessions.append(cur)
            cur.rows.append(f)
        elif msg.startswith("Playback: summary ") and cur is not None and not cur.summary:
            cur.summary = parse_fields(msg[len("Playback: summary "):])
        elif cur is not None and not cur.summary:
            m = MAIN_GAP_RE.match(msg)
            if m:
                cur.main_gaps.append(int(m.group(1)))
            elif msg.startswith("Playback: Decoder recover"):
                cur.decoder_events += 1
            elif msg.startswith("Playback: Thermal state"):
                cur.thermal_notes.append(msg.split(":", 2)[1].strip())
    sessions = [s for s in sessions if s.rows]
    for s in sessions:
        tag_settings(s)
    return sessions


def tag_settings(session):
    """Sets each health row's `setting` to the smoothness setting in effect over its window, `mixed` when a
    switch fell inside it, or leaves it out when the session logged no TEST smoothness line."""
    switches = [w for w in session.switches if isinstance(w.get("t"), (int, float))]
    if not switches:
        return
    for row, secs in zip(session.rows, interval_seconds(session.rows)):
        t = row.get("t")
        if not isinstance(t, (int, float)):
            continue
        start = t - secs
        before = [w for w in switches if w["t"] <= start]
        values = {w["smoothness"] for w in switches if start < w["t"] <= t}
        current = before[-1]["smoothness"] if before else None
        if current is None:
            # the stream's first window: the start line falls inside it
            if len(values) == 1:
                row["setting"] = values.pop()
            elif values:
                row["setting"] = "mixed"
        else:
            row["setting"] = "mixed" if values - {current} else current


def setting_at(session, t):
    """The smoothness setting in effect at stream second `t`, or None."""
    current = None
    for w in session.switches:
        if isinstance(w.get("t"), (int, float)) and w["t"] <= t:
            current = w["smoothness"]
    return current


def pct(values, p):
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def col(rows, key):
    return [r[key] for r in rows if isinstance(r.get(key), (int, float))]


def total(rows, key):
    vals = col(rows, key)
    return sum(vals) if vals else None


def fmt(v, nd=1):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.{nd}f}".rstrip("0").rstrip(".") if nd else str(round(v))
    return str(v)


def interval_seconds(rows):
    """Seconds each row covers: the t delta to the previous row (5 s by design)."""
    out = []
    prev = None
    for r in rows:
        t = r.get("t")
        d = 5.0 if prev is None or t is None else max(t - prev, 0)
        out.append(min(d, 60.0))
        prev = t
    return out


def mode_of(rows, key):
    vals = [r[key] for r in rows if key in r]
    return max(set(vals), key=vals.count) if vals else None


def playing(rows):
    """Rows where video arrived at all; fps_in=0 means the app was backgrounded or the stream paused."""
    return [r for r in rows if r.get("fps_in", 1) != 0]


def stats_block(rows, session):
    live = playing(rows)
    fin, fsh = col(live, "fps_in"), col(live, "fps_shown")
    gm = col(rows, "gap_max")
    loss = col(rows, "loss")
    rtt = col(rows, "rtt")
    secs = interval_seconds(rows)
    thermal = {}
    for r, s in zip(rows, secs):
        thermal[r.get("thermal", "?")] = thermal.get(r.get("thermal", "?"), 0) + s
    therm_txt = " ".join(
        f"{k[:3]}:{v / 60:.1f}m" for k, v in sorted(thermal.items(),
                                                      key=lambda kv: THERMAL_ORDER.index(kv[0])
                                                      if kv[0] in THERMAL_ORDER else 9))
    t_first, t_last = rows[0].get("t"), rows[-1].get("t")
    dur = (t_last - t_first + secs[0]) if isinstance(t_first, (int, float)) else len(rows) * 5
    low = [v for v in fsh if v < LOW_FPS]
    return {
        "intervals": len(rows),
        "duration": f"{int(dur // 60)}m{int(dur % 60):02d}s",
        "res/codec": f"{mode_of(rows, 'res') or '-'} {mode_of(rows, 'codec') or '-'}",
        "granted": mode_of(rows, "granted") or "-",
        "route": mode_of(rows, "route") or "-",
        "paused (fps_in=0)": fmt(len(rows) - len(live)),
        "smooth": "/".join(sorted({r["smooth"] for r in rows if "smooth" in r})) or "-",
        "setting (TEST)": "/".join(sorted({r["setting"] for r in rows if "setting" in r})) or "-",
        "marks choppy/good": marks_txt(session, rows),
        "fps_in med/p5/min": f"{fmt(pct(fin, 50))}/{fmt(pct(fin, 5))}/{fmt(min(fin) if fin else None)}",
        "fps_shown med/p5/min": f"{fmt(pct(fsh, 50))}/{fmt(pct(fsh, 5))}/{fmt(min(fsh) if fsh else None)}",
        f"% fps_shown<{LOW_FPS}": fmt(100 * len(low) / len(fsh), 1) + "%" if fsh else "-",
        "replaced": fmt(total(rows, "replaced")),
        "late (old builds)": fmt(total(rows, "late")),
        "dropped": fmt(total(rows, "dropped")),
        "lost": fmt(total(rows, "lost")),
        "gaps": fmt(total(rows, "gaps")),
        "gap_max max/p95 ms": f"{fmt(max(gm) if gm else None)}/{fmt(pct(gm, 95), 0)}",
        f"stalls>{STALL_MS}ms (intervals)": fmt(len([g for g in gm if g > STALL_MS])) if gm else "-",
        "loss avg/max %": f"{fmt(statistics.mean(loss) if loss else None, 2)}/{fmt(max(loss) if loss else None)}",
        "pkt_gap avg %": fmt(statistics.mean(col(rows, "pkt_gap")) if col(rows, "pkt_gap") else None, 2),
        "rtt med/max ms": f"{fmt(pct(rtt, 50), 0)}/{fmt(max(col(rows, 'rtt_max') or rtt) if rtt else None)}",
        "arrival_p95 med ms": fmt(pct(col(rows, "arrival_p95"), 50)),
        "queue med": fmt(pct(col(rows, "queue"), 50), 2),
        "audio_under": fmt(total(rows, "audio_under")),
        "audio_target ms": fmt(mode_of(rows, "audio_target")),
        "kf_req / fec_fixed": f"{fmt(total(rows, 'kf_req'))}/{fmt(total(rows, 'fec_fixed'))}",
        "dec_err / recover": f"{fmt(total(rows, 'dec_err'))}/{fmt(total(rows, 'decode_recover'))}",
        "thermal": therm_txt or "-",
        "rumble / haptic_fr / fail": f"{fmt(total(rows, 'rumble'))}/{fmt(total(rows, 'haptic_frames'))}"
                                     f"/{fmt(total(rows, 'haptic_fail'))}",
        "gpu med/max ms": f"{fmt(pct(col(rows, 'gpu'), 50))}/{fmt(max(col(rows, 'gpu')) if col(rows, 'gpu') else None)}",
        "mbps med": fmt(pct(col(rows, "mbps"), 50)),
        "preset (TEST)": "/".join(dict.fromkeys(e["preset"] for e in session.events if "preset" in e)) or "-",
        "depth 0/1/2 s": depth_txt(rows),
        "vsync_miss / link_hz": f"{fmt(total(rows, 'vsync_miss'))}/{fmt(mode_of(rows, 'link_hz'))}",
        "present p50/p95 med ms": f"{fmt(pct(col(rows, 'present_p50'), 50))}/{fmt(pct(col(rows, 'present_p95'), 50))}",
        "present wait/render/show med ms": split_txt(rows),
        "present slip med ms / latched / missed": f"{fmt(pct(col(rows, 'present_slip'), 50))}"
                                                  f"/{fmt(total(rows, 'latched'))}/{fmt(total(rows, 'latch_missed'))}",
        "decode_p95 med ms": fmt(pct(col(rows, "decode_p95"), 50)),
        "battery": "/".join(sorted({r["battery"] for r in rows if "battery" in r})) or "-",
    }


def split_txt(rows):
    """Medians of each part of present_split (wait/render/show ms), or '-' without any."""
    parts = [[], [], []]
    for r in rows:
        values = str(r.get("present_split", "")).removesuffix("ms").split("/")
        if len(values) != 3:
            continue
        try:
            numbers = [float(v) for v in values]
        except ValueError:
            continue
        for index, number in enumerate(numbers):
            parts[index].append(number)
    if not parts[0]:
        return "-"
    return "/".join(fmt(pct(p, 50)) for p in parts)


def depth_txt(rows):
    sums = [0.0, 0.0, 0.0]
    seen = False
    for r in rows:
        parts = str(r.get("depth_s", "")).split("/")
        if len(parts) != 3:
            continue
        try:
            values = [float(p) for p in parts]
        except ValueError:
            continue
        seen = True
        sums = [a + b for a, b in zip(sums, values)]
    return "/".join(f"{v:.0f}" for v in sums) if seen else "-"


def marks_txt(session, rows):
    if not session.marks:
        return "-"
    ts = [r.get("t") for r in rows if isinstance(r.get("t"), (int, float))]
    if not ts:
        return "-"
    secs = interval_seconds(session.rows)
    lo = min(ts) - (secs[0] if secs else 5)
    hi = max(ts)
    inside = [m for m in session.marks if isinstance(m.get("t"), (int, float)) and lo < m["t"] <= hi]
    if rows is not session.rows:
        # a per-setting column: count only marks made while that setting ran
        settings = {r.get("setting") for r in rows}
        inside = [m for m in inside if setting_at(session, m["t"]) in settings]
    choppy = sum(1 for m in inside if m.get("mark") == "choppy")
    good = sum(1 for m in inside if m.get("mark") == "good")
    return f"{choppy}/{good}"


def row_brief(r):
    keys = ["fps_in", "fps_shown", "replaced", "gap_max", "loss", "rtt", "thermal", "smooth", "setting"]
    units = {"gap_max": "ms", "loss": "%", "rtt": "ms"}
    return " ".join(f"{k}={fmt(r[k])}{units.get(k, '') if isinstance(r[k], (int, float)) else ''}"
                    for k in keys if k in r)


def print_timeline(label, session):
    if not session.switches:
        return
    end_t = session.rows[-1].get("t") if session.rows else None
    parts = []
    for i, w in enumerate(session.switches):
        t = w.get("t")
        nxt = session.switches[i + 1].get("t") if i + 1 < len(session.switches) else end_t
        dur = ""
        if isinstance(t, (int, float)) and isinstance(nxt, (int, float)) and nxt >= t:
            dur = f" for {int((nxt - t) // 60)}m{int((nxt - t) % 60):02d}s"
        parts.append(f"t={fmt(t)}s {w.get('smoothness')} ({w.get('source', '?')}){dur}")
    print(f"  {label}: " + " -> ".join(parts))


def print_marks(label, session):
    print(f"  {label}: " + ("no marks" if not session.marks else ""))
    if not session.marks:
        return
    tally = {}
    for m in session.marks:
        setting = m.get("setting") or setting_at(session, m.get("t") or 0) or "?"
        c = tally.setdefault(setting, {"choppy": 0, "good": 0})
        c[m.get("mark")] = c.get(m.get("mark"), 0) + 1
    print("    per setting: " + ", ".join(f"{k} choppy {v['choppy']} good {v['good']}"
                                         for k, v in sorted(tally.items())))
    secs = interval_seconds(session.rows)
    for m in session.marks:
        t = m.get("t")
        snap = row_brief(m)
        print(f"    t={fmt(t)}s {m.get('mark', '?').upper()} #{fmt(m.get('n'))} setting={m.get('setting', '-')}"
              + (f"  [{snap}]" if snap else ""))
        if not isinstance(t, (int, float)):
            continue
        for r, s in zip(session.rows, secs):
            rt = r.get("t")
            if not isinstance(rt, (int, float)) or abs(rt - t) > MARK_WINDOW:
                continue
            here = "*" if rt - s < t <= rt else " "
            print(f"     {here} health t={fmt(rt)}s {row_brief(r)}")


def flags_for(label, session, rows):
    out = []
    gm = col(rows, "gap_max")
    stalls = [g for g in gm if g > STALL_MS]
    if stalls:
        out.append(f"{len(stalls)} interval(s) with a frame-arrival stall >{STALL_MS} ms (worst {max(stalls)} ms)")
    elif not gm:
        out.append("no gap_max in this build's health lines (stall count unavailable)")
    hot = [r for r in rows if r.get("thermal") in ("serious", "critical")]
    if hot:
        first = hot[0]
        out.append(f"thermal {'critical' if any(r.get('thermal') == 'critical' for r in hot) else 'serious'} "
                   f"for {len(hot) * 5 / 60:.1f} min (from t={first.get('t')}s)")
    live = playing(rows)
    if len(live) < len(rows):
        out.append(f"{len(rows) - len(live)} interval(s) with fps_in=0 (backgrounded/paused; left out of fps stats)")
    fsh = col(live, "fps_shown")
    dips = [r for r in live if isinstance(r.get("fps_shown"), (int, float)) and r["fps_shown"] < 45]
    if dips:
        worst = min(dips, key=lambda r: r["fps_shown"])
        out.append(f"{len(dips)} interval(s) with fps_shown < 45 (worst {worst['fps_shown']} at t={worst.get('t')}s)")
    if fsh and pct(fsh, 50) is not None and pct(fsh, 50) < LOW_FPS:
        out.append(f"median fps_shown {fmt(pct(fsh, 50))} is below {LOW_FPS}")
    fin = col(live, "fps_in")
    if fin and min(fin) < 50:
        out.append(f"fps_in fell to {min(fin)} (network/console side)")
    loss = col(rows, "loss")
    if loss and max(loss) >= 2:
        out.append(f"frame loss peaked at {fmt(max(loss))}%")
    au = total(rows, "audio_under")
    if au:
        out.append(f"{au} audio underrun(s)")
    hf = total(rows, "haptic_fail")
    if hf:
        out.append(f"{hf} haptic buffer failure(s)")
    big_main = [g for g in session.main_gaps if g > STALL_MS]
    if big_main:
        out.append(f"{len(big_main)} controller sample(s) with a main-thread gap >{STALL_MS} ms (worst {max(big_main)} ms)")
    if session.summary is None:
        out.append("no summary line (still running at pull time, or the app was killed)")
    elif session.summary.get("end") not in ("finished", "left", "stopped"):
        out.append(f"ended: {session.summary.get('end')}")
    return out


def print_table(columns):
    keys = list(columns[0][1].keys())
    w0 = max(len(k) for k in keys + ["session"])
    widths = [max(len(label), *(len(str(c[k])) for k in keys)) for label, c in columns]
    print("session".ljust(w0) + "  " + "  ".join(label.rjust(w) for (label, _), w in zip(columns, widths)))
    print("-" * (w0 + sum(widths) + 2 * len(widths)))
    for k in keys:
        cells = [str(c[k]) for _, c in columns]
        if all(x in ("-", "-/-", "-/-/-") for x in cells):
            continue
        print(k.ljust(w0) + "  " + "  ".join(x.rjust(w) for x, w in zip(cells, widths)))


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    default_root = os.path.join(os.path.dirname(here), ".build", "device-logs")
    ap = argparse.ArgumentParser(description="Per-session stream health report from pulled chiaki logs.")
    ap.add_argument("dirs", nargs="*", help="pulled log dirs or log files (default: newest pull)")
    ap.add_argument("--all", action="store_true", help="use every pull under .build/device-logs/")
    ap.add_argument("--root", default=default_root, help="where pulls live (default: %(default)s)")
    ap.add_argument("--last", type=int, metavar="N", help="only the last N sessions")
    ap.add_argument("--csv", metavar="OUT", help="write per-5s health rows to this CSV")
    args = ap.parse_args()

    dirs = args.dirs
    if not dirs:
        pulls = sorted(os.path.join(args.root, d) for d in os.listdir(args.root)
                       if os.path.isdir(os.path.join(args.root, d))) if os.path.isdir(args.root) else []
        if not pulls:
            sys.exit(f"no pulls under {args.root}")
        dirs = pulls if args.all else pulls[-1:]

    sessions = split_sessions(read_lines(dirs))
    if args.last:
        sessions = sessions[-args.last:]
    if not sessions:
        sys.exit("no health lines found in: " + ", ".join(dirs))

    print("pulls: " + ", ".join(os.path.basename(os.path.normpath(d)) for d in dirs))
    columns, flagged = [], []
    for i, s in enumerate(sessions, 1):
        local = s.start.astimezone()
        label = f"#{i} {local:%m-%d %H:%M}"
        block = {"start": f"{local:%Y-%m-%d %H:%M:%S}", **stats_block(s.rows, s)}
        if s.summary:
            block["end"] = s.summary.get("end", "-")
        else:
            block["end"] = "(no summary)"
        columns.append((label, block))
        modes = []
        for r in s.rows:
            if "smooth" in r and r["smooth"] not in modes:
                modes.append(r["smooth"])
        settings = []
        for r in s.rows:
            if r.get("setting") not in (None, "mixed") and r["setting"] not in settings:
                settings.append(r["setting"])
        if len(settings) > 1:
            for m in settings:
                sub = [r for r in s.rows if r.get("setting") == m]
                b = {"start": "", **stats_block(sub, s), "end": ""}
                columns.append((f"#{i} set={m}", b))
        if len(modes) > 1:
            for m in modes:
                sub = [r for r in s.rows if r.get("smooth") == m]
                b = {"start": "", **stats_block(sub, s), "end": ""}
                columns.append((f"#{i} {m}", b))
        flagged.append((label, flags_for(label, s, s.rows)))

    # keep "end" next to "start"
    for _, c in columns:
        c_end = c.pop("end")
        items = list(c.items())
        c.clear()
        c.update([items[0], ("end", c_end)] + items[1:])
    print_table(columns)

    labelled = list(zip([label for label, _ in flagged], sessions))
    if any(s.switches for s in sessions):
        print("\nsmoothness timeline (TEST):")
        for label, s in labelled:
            print_timeline(label, s)
    if any(s.events for s in sessions):
        print("\nsettings timeline (TEST):")
        for label, s in labelled:
            for e in s.events:
                t = e.get("t")
                when = f"t={t:.1f}s" if isinstance(t, (int, float)) else "t=?"
                if "preset" in e:
                    what = f"preset {e['preset']}"
                elif "bitrate" in e:
                    what = f"bitrate {e['bitrate']} Mbps"
                else:
                    what = f"{e['setting']} -> {e['value']}"
                nxt = " (next stream)" if e.get("next_stream") == "yes" else ""
                print(f"  {label}: {when} {what}{nxt} [{e.get('source', '?')}]")
    if any(s.marks for s in sessions):
        print(f"\nmarks (TEST; health rows within +-{MARK_WINDOW} s, * = the row the mark fell in):")
        for label, s in labelled:
            print_marks(label, s)

    print("\nflags:")
    for label, fl in flagged:
        print(f"  {label}: " + ("nothing notable" if not fl else ""))
        for f in fl:
            print(f"    - {f}")

    if args.csv:
        keys = []
        for s in sessions:
            for r in s.rows:
                for k in r:
                    if not k.startswith("_") and k not in keys:
                        keys.append(k)
        with open(args.csv, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["session", "timestamp"] + keys)
            for i, s in enumerate(sessions, 1):
                for r in s.rows:
                    w.writerow([i, r["_ts"].astimezone().isoformat(timespec="seconds")]
                               + [r.get(k, "") for k in keys])
        print(f"\nwrote {sum(len(s.rows) for s in sessions)} rows to {args.csv}")


if __name__ == "__main__":
    main()
