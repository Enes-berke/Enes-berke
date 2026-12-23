"""Katkı verisini çeker ve özetler; kartları profile_cards.py çizer."""
import datetime as dt
import json
import math
import random
import urllib.request
from collections import defaultdict

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}"""


YEARS_QUERY = """
query($login: String!) {
  user(login: $login) { contributionsCollection { contributionYears } }
}"""


def gql(token, query, variables):
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
        "Authorization": f"bearer {token}", "Content-Type": "application/json",
        "User-Agent": "profile-dashboard"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    if "errors" in data:
        raise SystemExit(data["errors"])
    return data["data"]


def fetch_years(user, token):
    d = gql(token, YEARS_QUERY, {"login": user})
    return sorted(d["user"]["contributionsCollection"]["contributionYears"])


def fetch_days(user, token, start, end):
    body = json.dumps({"query": QUERY, "variables": {
        "login": user,
        "from": start.isoformat() + "T00:00:00Z",
        "to": end.isoformat() + "T23:59:59Z"}}).encode()
    req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
        "Authorization": f"bearer {token}", "Content-Type": "application/json",
        "User-Agent": "profile-dashboard"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    if "errors" in data:
        raise SystemExit(data["errors"])
    weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    return {dt.date.fromisoformat(d["date"]): d["contributionCount"]
            for w in weeks for d in w["contributionDays"]}


def fetch_all_days(user, token, today):
    """(hesabın tüm günleri, katkı yılları)"""
    years = fetch_years(user, token)
    if today.year not in years:
        years.append(today.year)
    days = {}
    for yr in years:
        days.update(fetch_days(user, token, dt.date(yr, 1, 1), min(dt.date(yr, 12, 31), today)))
    return days, years


def demo_days(start, end):
    rnd = random.Random(7)
    out, d = {}, start
    while d <= end:
        season = 1.6 + 1.4 * math.sin((d.timetuple().tm_yday / 365) * 2 * math.pi - 1.2)
        weekday = 0.45 if d.weekday() >= 5 else 1.0
        out[d] = max(0, int(rnd.gauss(season * weekday, 1.6))) if rnd.random() > 0.3 else 0
        d += dt.timedelta(days=1)
    return out


# ---------------------------------------------------------------- istatistik
def compute(days, today):
    cur_start = today - dt.timedelta(days=364)
    prev_start = cur_start - dt.timedelta(days=365)
    cur = {d: c for d, c in days.items() if cur_start <= d <= today}
    prev = {d: c for d, c in days.items() if prev_start <= d < cur_start}

    month_start = today.replace(day=1)
    last_month_end = month_start - dt.timedelta(days=1)
    last_month_start = last_month_end.replace(day=1)
    this_month = sum(c for d, c in days.items() if month_start <= d <= today)
    same_span_end = last_month_start + dt.timedelta(days=(today - month_start).days)
    last_month = sum(c for d, c in days.items()
                     if last_month_start <= d <= min(same_span_end, last_month_end))

    best_day = max(cur.items(), key=lambda kv: (kv[1], kv[0])) if cur else (today, 0)
    active = sum(1 for c in cur.values() if c > 0)

    wd = [0] * 7
    for d, c in cur.items():
        wd[d.weekday()] += c

    streak = streak_stats(days, today)

    return {
        "total": sum(cur.values()),
        "prev_total": sum(prev.values()),
        **streak,
        "this_month": this_month,
        "last_month": last_month,
        "best_day": best_day,
        "active": active,
        "weekday": wd,
    }


def streak_stats(days, today):
    """Tüm zamanların toplamı, güncel seri ve en uzun seri."""
    active = sorted(d for d, c in days.items() if c > 0)
    out = {
        "all_total": sum(days.values()),
        "first": active[0] if active else None,
        "current": 0,
        "current_start": None,
        "current_end": None,
        "longest": 0,
        "longest_start": None,
        "longest_end": None,
    }
    if not active:
        return out

    best = cur = 1
    best_s = cur_s = active[0]
    best_e = active[0]
    for a, b in zip(active, active[1:]):
        if (b - a).days == 1:
            cur += 1
        else:
            cur = 1
            cur_s = b
        if cur > best:
            best, best_s, best_e = cur, cur_s, b
    out["longest"] = best
    out["longest_start"] = best_s
    out["longest_end"] = best_e

    # Bugün henüz boşsa seri dünden devam eder; dün de boşsa seri kırılmıştır.
    end = today if days.get(today, 0) > 0 else today - dt.timedelta(days=1)
    if days.get(end, 0) > 0:
        n = 0
        d = end
        while days.get(d, 0) > 0:
            n += 1
            d -= dt.timedelta(days=1)
        out["current"] = n
        out["current_end"] = end
        out["current_start"] = end - dt.timedelta(days=n - 1)
    return out


def top_streaks(days, n=5):
    """En uzun n serinin gün sayıları, uzundan kısaya."""
    runs, prev = [], None
    for d in sorted(d for d, c in days.items() if c > 0):
        if prev and (d - prev).days == 1:
            runs[-1] += 1
        else:
            runs.append(1)
        prev = d
    return sorted(runs, reverse=True)[:n]


# ---------------------------------------------------------------- çizim
THEMES = {
    "dark": dict(bg="#0D1117", panel="#161B22", border="#30363D", text="#E6EDF3",
                 muted="#8B949E", grid="#21262D", a1="#22D3EE", a2="#A855F7",
                 base="#6E7681", up="#3FB950", down="#F85149", pill_bg="#0F2A1C",
                 pill_down="#3D1214"),
    "light": dict(bg="#FFFFFF", panel="#F6F8FA", border="#D0D7DE", text="#1F2328",
                  muted="#57606A", grid="#E6E9ED", a1="#0891B2", a2="#7C3AED",
                  base="#8C959F", up="#1A7F37", down="#CF222E", pill_bg="#DAFBE1",
                  pill_down="#FFEBE9"),
}
FONT = "'Segoe UI', -apple-system, BlinkMacSystemFont, Helvetica, Arial, sans-serif"
MONTHS_TR = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
DAYS_TR = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]


def smooth_path(pts, floor=None):
    if len(pts) < 2:
        return ""
    p = [f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        if floor is not None:  # eğri sıfırın altına sarkmasın
            c1, c2 = (c1[0], min(c1[1], floor)), (c2[0], min(c2[1], floor))
        p.append(f"C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}")
    return " ".join(p)


def nice_max(v):
    step = max(v / 4, 1)
    mag = 10 ** int(math.floor(math.log10(step)))
    for m in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if step <= m * mag:
            return round(m * mag * 4, 6)
    return int(40 * mag)


def fmt(n):
    return f"{n:,}".replace(",", ".")


def fmt_day(d):
    return f"{d.day} {MONTHS_TR[d.month - 1]} {d.year}"


def fmt_span(a, b):
    if a is None or b is None:
        return "—"
    if a == b:
        return fmt_day(a)
    if a.year == b.year and a.month == b.month:
        return f"{a.day}–{b.day} {MONTHS_TR[a.month - 1]} {a.year}"
    if a.year == b.year:
        return f"{a.day} {MONTHS_TR[a.month - 1]} – {b.day} {MONTHS_TR[b.month - 1]} {a.year}"
    return f"{fmt_day(a)} – {fmt_day(b)}"


def period_charts(days, today, years):
    out = {}
    # günlük: son 30 gün
    ds = [today - dt.timedelta(days=29 - i) for i in range(30)]
    out["gunluk"] = ("Günlük katkılar", "Son 30 gün",
                     [days.get(d, 0) for d in ds],
                     [f"{d.day} {MONTHS_TR[d.month-1]}" for d in ds],
                     {i for i in range(30) if (29 - i) % 5 == 0})
    # haftalık: son 26 hafta (pazartesi başlangıçlı)
    monday = today - dt.timedelta(days=today.weekday())
    ws = [monday - dt.timedelta(weeks=25 - i) for i in range(26)]
    wv = [sum(days.get(w + dt.timedelta(days=k), 0) for k in range(7)) for w in ws]
    out["haftalik"] = ("Haftalık katkılar", "Son 26 hafta",
                       wv, [f"{w.day} {MONTHS_TR[w.month-1]}" for w in ws],
                       {i for i in range(26) if (25 - i) % 3 == 0})
    # aylık: son 12 ay
    keys = []
    y, m = today.year, today.month
    for _ in range(12):
        keys.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    keys.reverse()
    per_month = defaultdict(int)
    for d, c in days.items():
        per_month[(d.year, d.month)] += c
    out["aylik"] = ("Aylık katkılar", "Son 12 ay",
                    [per_month[k] for k in keys],
                    [f"{MONTHS_TR[m-1]} {str(y)[2:]}" for y, m in keys], set(range(12)))
    # yıllık: hesabın açıldığı yıldan bu yana
    yv = [sum(c for d, c in days.items() if d.year == yr) for yr in years]
    out["yillik"] = ("Yıllık katkılar", f"{years[0]}'den bugüne",
                     yv, [str(yr) for yr in years], set(range(len(years))))
    return out
