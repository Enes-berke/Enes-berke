#!/usr/bin/env python3
"""GitHub katkılarından dashboard tarzı SVG üretir (koyu + açık tema).

Kullanım:
  GITHUB_TOKEN=... python scripts/dashboard.py --user Enes-berke --out assets
  python scripts/dashboard.py --demo --out assets      # örnek veriyle önizleme
"""
import argparse
import datetime as dt
import json
import math
import os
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

    def month_keys(end):
        y, m = end.year, end.month
        keys = []
        for _ in range(12):
            keys.append((y, m))
            m -= 1
            if m == 0:
                y, m = y - 1, 12
        return keys[::-1]

    keys = month_keys(today)
    per_month = defaultdict(int)
    for d, c in days.items():
        per_month[(d.year, d.month)] += c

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
        "monthly": [per_month[k] for k in keys],
        "monthly_prev": [per_month[(y - 1, m)] for y, m in keys],
        "month_keys": keys,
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


def render(s, user, today, theme):
    t = THEMES[theme]
    W, H = 1000, 556
    o = []
    add = o.append
    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="{FONT}">')
    add(f'''<defs>
  <linearGradient id="ln" x1="0" x2="1"><stop offset="0" stop-color="{t['a1']}"/><stop offset="1" stop-color="{t['a2']}"/></linearGradient>
  <linearGradient id="ar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t['a1']}" stop-opacity="0.35"/><stop offset="1" stop-color="{t['a1']}" stop-opacity="0"/></linearGradient>
  <linearGradient id="br" x1="0" x2="1"><stop offset="0" stop-color="{t['a2']}"/><stop offset="1" stop-color="{t['a1']}"/></linearGradient>
  <filter id="gl" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3"/></filter>
</defs>''')
    add(f'<rect width="{W}" height="{H}" rx="14" fill="{t["bg"]}"/>')

    # --- başlık
    add(f'<rect x="16" y="16" width="{W-32}" height="52" rx="14" fill="{t["panel"]}" stroke="{t["border"]}"/>')
    add(f'<rect x="16" y="16" width="3" height="52" rx="1.5" fill="url(#ln)"/>')
    add(f'<rect x="30" y="25" width="34" height="34" rx="11" fill="url(#ln)" opacity="0.13"/>')
    add(f'<rect x="30" y="25" width="34" height="34" rx="11" fill="none" stroke="url(#ln)" stroke-width="1.5"/>')
    add(f'<path d="M38 47 l6 -8 l5 4.5 l8 -12" fill="none" stroke="url(#ln)" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round"/>')
    add(f'<text x="78" y="40" fill="{t["text"]}" font-size="15" font-weight="700">GitHub aktivite</text>')
    add(f'<text x="78" y="55" fill="{t["muted"]}" font-size="10.5">Son 12 ayın katkı özeti</text>')
    add(f'<rect x="{W-174}" y="29" width="138" height="26" rx="13" fill="{t["grid"]}"/>')
    add(f'<circle cx="{W-158}" cy="42" r="3" fill="{t["up"]}"/>')
    add(f'<text x="{W-148}" y="46" fill="{t["muted"]}" font-size="10.5">@{user}</text>')

    kpis = [
        ("SON 12 AY", fmt(s["total"]), s["total"], s["prev_total"], "geçen yıla göre"),
        ("BU AY", fmt(s["this_month"]), s["this_month"], s["last_month"], "geçen aya göre"),
        ("EN İYİ GÜN", fmt(s["best_day"][1]),
         None, None, f'{s["best_day"][0].day} {MONTHS_TR[s["best_day"][0].month-1]} {s["best_day"][0].year}'),
        ("AKTİF GÜN", f'{s["active"]}', None, None, f'365 günün %{round(s["active"]/365*100)}'),
    ]
    gap, cw, kh = 12, 233, 92
    ky = 80

    def chip(x, baseline, text, positive):
        tw = len(text) * 6.6 + 16
        bg = t["pill_bg"] if positive else t["pill_down"]
        col = t["up"] if positive else t["down"]
        add(f'<rect x="{x:.1f}" y="{baseline-13:.1f}" width="{tw:.1f}" height="18" rx="9" fill="{bg}"/>')
        add(f'<text x="{x+8:.1f}" y="{baseline}" fill="{col}" font-size="11" font-weight="600">{text}</text>')
        return tw

    for i, (label, val, now, before, sub) in enumerate(kpis):
        x = 16 + i * (cw + gap)
        add(f'<rect x="{x}" y="{ky}" width="{cw}" height="{kh}" rx="14" fill="{t["panel"]}" stroke="{t["border"]}"/>')
        add(f'<rect x="{x+1}" y="{ky+14}" width="3" height="64" rx="1.5" fill="url(#ln)" opacity="0.9"/>')
        add(f'<text x="{x+20}" y="{ky+23}" fill="{t["muted"]}" font-size="10" font-weight="600" letter-spacing="1.25">{label}</text>')
        add(f'<text x="{x+20}" y="{ky+57}" fill="{t["text"]}" font-size="30" font-weight="700">{val}</text>')
        base = ky + 78
        if now is not None:
            if before:
                pct = (now - before) / before * 100
                positive = pct >= 0
                mark = f'{"▲" if positive else "▼"} %{abs(pct):.0f}'
            else:
                positive, mark = True, "yeni"
            tw = chip(x + 18, base, mark, positive)
            add(f'<text x="{x+18+tw+8:.1f}" y="{base}" fill="{t["muted"]}" font-size="11">{sub}</text>')
        else:
            add(f'<text x="{x+18}" y="{base}" fill="{t["muted"]}" font-size="12">{sub}</text>')

    # --- ana grafik paneli
    px, py, pw, ph = 16, 186, 640, 350
    add(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="10" fill="{t["panel"]}" stroke="{t["border"]}"/>')
    add(f'<text x="{px+20}" y="{py+30}" fill="{t["text"]}" font-size="13" font-weight="700" letter-spacing="1">AYLIK KATKILAR</text>')
    add(f'<text x="{px+20}" y="{py+48}" fill="{t["muted"]}" font-size="10.5">Son 12 ay, bir önceki yılın aynı aylarıyla</text>')
    lx = px + pw - 210
    add(f'<circle cx="{lx}" cy="{py+27}" r="4" fill="{t["a1"]}"/>'
        f'<text x="{lx+10}" y="{py+31}" fill="{t["text"]}" font-size="10.5">Son 12 ay</text>')
    add(f'<line x1="{lx+86}" y1="{py+27}" x2="{lx+100}" y2="{py+27}" stroke="{t["base"]}" stroke-width="2" stroke-dasharray="3 3"/>'
        f'<text x="{lx+106}" y="{py+31}" fill="{t["muted"]}" font-size="10.5">Önceki 12 ay</text>')

    cx0, cy0, cw, ch = px + 52, py + 78, pw - 76, ph - 122
    cur, prev = s["monthly"], s["monthly_prev"]
    ymax = nice_max(max(cur + prev + [1]) * 1.15)
    for i in range(5):
        v = ymax * i / 4
        y = cy0 + ch - ch * i / 4
        add(f'<line x1="{cx0}" y1="{y:.1f}" x2="{cx0+cw}" y2="{y:.1f}" stroke="{t["grid"]}"/>')
        add(f'<text x="{cx0-10}" y="{y+3.5:.1f}" fill="{t["muted"]}" font-size="10" text-anchor="end">{v:g}</text>')

    def pts(series):
        n = len(series)
        return [(cx0 + cw * i / (n - 1), cy0 + ch - ch * v / ymax) for i, v in enumerate(series)]

    pc, pp = pts(cur), pts(prev)
    add(f'<path d="{smooth_path(pp, cy0 + ch)}" fill="none" stroke="{t["base"]}" stroke-width="1.6" stroke-dasharray="4 4" opacity="0.8"/>')
    line = smooth_path(pc, cy0 + ch)
    add(f'<path d="{line} L{pc[-1][0]:.1f},{cy0+ch} L{pc[0][0]:.1f},{cy0+ch} Z" fill="url(#ar)"/>')
    add(f'<path d="{line}" fill="none" stroke="url(#ln)" stroke-width="5" opacity="0.35" filter="url(#gl)"/>')
    add(f'<path d="{line}" fill="none" stroke="url(#ln)" stroke-width="2.6" stroke-linecap="round"/>')

    # ay etiketleri
    pi = max(range(len(cur)), key=lambda i: cur[i])
    for i, (y_, m_) in enumerate(s["month_keys"]):
        x = cx0 + cw * i / 11
        add(f'<text x="{x:.1f}" y="{cy0+ch+20}" fill="{t["muted"]}" font-size="10" text-anchor="middle">{MONTHS_TR[m_-1]}</text>')
        add(f'<circle cx="{x:.1f}" cy="{pc[i][1]:.1f}" r="2.6" fill="{t["a1"]}" opacity="0.9"/>')
        if i != pi and cur[i] > 0:
            add(f'<text x="{x:.1f}" y="{pc[i][1]-9:.1f}" fill="{t["text"]}" font-size="10" font-weight="600" text-anchor="middle">{cur[i]}</text>')

    # zirve işareti
    pi = max(range(len(cur)), key=lambda i: cur[i])
    if cur[pi] > 0:
        x, y = pc[pi]
        label = f"ZİRVE: {cur[pi]}"  # en yoğun ay
        bw = 18 + len(label) * 6.6
        bx = min(max(x - bw / 2, cx0), cx0 + cw - bw)
        add(f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{x:.1f}" y2="{cy0+ch}" stroke="{t["a1"]}" stroke-opacity="0.35" stroke-dasharray="2 3"/>')
        add(f'<rect x="{bx:.1f}" y="{y-36:.1f}" width="{bw:.1f}" height="22" rx="5" fill="{t["bg"]}" stroke="{t["a1"]}"/>')
        add(f'<text x="{bx+bw/2:.1f}" y="{y-21:.1f}" fill="{t["a1"]}" font-size="10.5" font-weight="700" text-anchor="middle" letter-spacing="0.8">{label}</text>')
        add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{t["a1"]}" opacity="0.25"/>')
        add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{t["bg"]}" stroke="{t["a1"]}" stroke-width="2.4"/>')
    lx_, ly_ = pc[-1]
    add(f'<circle cx="{lx_:.1f}" cy="{ly_:.1f}" r="4" fill="{t["a2"]}"/>')

    # --- sağ panel: gün dağılımı
    rx, ry, rw, rh = 670, 186, 314, 350
    add(f'<rect x="{rx}" y="{ry}" width="{rw}" height="{rh}" rx="10" fill="{t["panel"]}" stroke="{t["border"]}"/>')
    add(f'<text x="{rx+20}" y="{ry+30}" fill="{t["text"]}" font-size="13" font-weight="700" letter-spacing="1">GÜNLERE GÖRE</text>')
    add(f'<text x="{rx+20}" y="{ry+48}" fill="{t["muted"]}" font-size="10.5">Haftanın hangi günü daha üretkenim?</text>')
    wd = s["weekday"]
    wmax = max(wd + [1])
    tot = sum(wd) or 1
    top = max(range(7), key=lambda i: wd[i])
    bx0, bw_ = rx + 62, rw - 136
    for i in range(7):
        y = ry + 80 + i * 36
        add(f'<text x="{rx+20}" y="{y+12}" fill="{t["text"] if i == top else t["muted"]}" font-size="11.5" font-weight="{700 if i == top else 400}">{DAYS_TR[i]}</text>')
        add(f'<rect x="{bx0}" y="{y}" width="{bw_}" height="16" rx="4" fill="{t["grid"]}"/>')
        w = max(4, bw_ * wd[i] / wmax) if wd[i] else 0
        if w:
            add(f'<rect x="{bx0}" y="{y}" width="{w:.1f}" height="16" rx="4" fill="url(#br)" opacity="{1 if i == top else 0.75}"/>')
        add(f'<text x="{rx+rw-20}" y="{y+12}" fill="{t["a1"] if i == top else t["text"]}" font-size="11" font-weight="600" text-anchor="end">%{wd[i]/tot*100:.0f}</text>')

    add(f'<text x="{W-20}" y="{H-4}" fill="{t["muted"]}" font-size="8.5" text-anchor="end" opacity="0.7">güncellendi: {today.isoformat()}</text>')
    add("</svg>")
    return "\n".join(o)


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


def render_streak(s, theme):
    """Toplam katkı ve seriler. Dashboard ile aynı takvimden üretilir."""
    t = THEMES[theme]
    W, H = 1000, 132
    cards = [
        (fmt(s["all_total"]), "TOPLAM KATKI",
         f"{fmt_day(s['first'])} – bugün" if s["first"] else "—", False),
        (str(s["current"]), "GÜNCEL SERİ",
         fmt_span(s["current_start"], s["current_end"]) if s["current"] else "bugün katkı yok", True),
        (str(s["longest"]), "EN UZUN SERİ",
         fmt_span(s["longest_start"], s["longest_end"]), False),
    ]
    o = []
    add = o.append
    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="{FONT}">')
    add(f'<defs><linearGradient id="ln" x1="0" x2="1"><stop offset="0" stop-color="{t["a1"]}"/><stop offset="1" stop-color="{t["a2"]}"/></linearGradient></defs>')
    add(f'<rect width="{W}" height="{H}" rx="14" fill="{t["bg"]}"/>')
    gap, cw, ch = 14, 313, 100
    x = 16
    for val, label, sub, accent in cards:
        add(f'<rect x="{x}" y="16" width="{cw}" height="{ch}" rx="14" fill="{t["panel"]}" stroke="{t["border"]}"/>')
        add(f'<rect x="{x+1}" y="30" width="3" height="68" rx="1.5" fill="url(#ln)" opacity="{1 if accent else .55}"/>')
        add(f'<text x="{x+24}" y="43" fill="{t["muted"]}" font-size="10" font-weight="600" letter-spacing="1.3">{label}</text>')
        col = t["a1"] if accent else t["text"]
        add(f'<text x="{x+24}" y="78" fill="{col}" font-size="34" font-weight="700">{val}</text>')
        add(f'<text x="{x+24}" y="101" fill="{t["muted"]}" font-size="10.5">{sub}</text>')
        x += cw + gap
    add("</svg>")
    return "\n".join(o)


def render_chart(title, subtitle, values, labels, theme, label_idx, show_values=True):
    """Tek panelli çizgi grafik: her noktanın üstünde değeri yazar."""
    t = THEMES[theme]
    W, H = 1000, 340
    o = []
    add = o.append
    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">')
    add(f'''<defs>
  <linearGradient id="ln" x1="0" x2="1"><stop offset="0" stop-color="{t['a1']}"/><stop offset="1" stop-color="{t['a2']}"/></linearGradient>
  <linearGradient id="ar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t['a1']}" stop-opacity="0.35"/><stop offset="1" stop-color="{t['a1']}" stop-opacity="0"/></linearGradient>
  <filter id="gl" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3"/></filter>
</defs>''')
    add(f'<rect width="{W}" height="{H}" rx="14" fill="{t["bg"]}"/>')
    add(f'<rect x="16" y="16" width="{W-32}" height="{H-32}" rx="10" fill="{t["panel"]}" stroke="{t["border"]}"/>')
    add(f'<text x="36" y="46" fill="{t["text"]}" font-size="13" font-weight="700" letter-spacing="1">{title}</text>')
    add(f'<text x="36" y="64" fill="{t["muted"]}" font-size="10.5">{subtitle}</text>')
    total = sum(values)
    add(f'<text x="{W-36}" y="46" fill="{t["text"]}" font-size="20" font-weight="700" text-anchor="end">{fmt(total)}</text>')
    add(f'<text x="{W-36}" y="64" fill="{t["muted"]}" font-size="10.5" text-anchor="end">toplam katkı</text>')

    cx0, cy0, cw, ch = 70, 100, W - 120, H - 160
    n = len(values)
    ymax = nice_max(max(values + [1]) * 1.2)
    for i in range(5):
        v = ymax * i / 4
        y = cy0 + ch - ch * i / 4
        add(f'<line x1="{cx0}" y1="{y:.1f}" x2="{cx0+cw}" y2="{y:.1f}" stroke="{t["grid"]}"/>')
        add(f'<text x="{cx0-10}" y="{y+3.5:.1f}" fill="{t["muted"]}" font-size="10" text-anchor="end">{v:g}</text>')
    step = cw / (n - 1) if n > 1 else 0
    x_of = (lambda i: cx0 + step * i) if n > 1 else (lambda i: cx0 + cw / 2)
    pts = [(x_of(i), cy0 + ch - ch * v / ymax) for i, v in enumerate(values)]
    if n > 1:
        line = smooth_path(pts, cy0 + ch)
        add(f'<path d="{line} L{pts[-1][0]:.1f},{cy0+ch} L{pts[0][0]:.1f},{cy0+ch} Z" fill="url(#ar)"/>')
        add(f'<path d="{line}" fill="none" stroke="url(#ln)" stroke-width="5" opacity="0.35" filter="url(#gl)"/>')
        add(f'<path d="{line}" fill="none" stroke="url(#ln)" stroke-width="2.6" stroke-linecap="round"/>')
    pi = max(range(n), key=lambda i: values[i])
    small = n > 20
    for i, (x, y) in enumerate(pts):
        if i in label_idx:
            add(f'<text x="{x:.1f}" y="{cy0+ch+20}" fill="{t["muted"]}" font-size="10" text-anchor="middle">{labels[i]}</text>')
        if i == pi and values[i] > 0:
            add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{t["a1"]}" opacity="0.25"/>')
            add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{t["bg"]}" stroke="{t["a1"]}" stroke-width="2.4"/>')
            add(f'<text x="{x:.1f}" y="{y-12:.1f}" fill="{t["a1"]}" font-size="11" font-weight="700" text-anchor="middle">{values[i]}</text>')
            continue
        add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{2 if small else 2.8}" fill="{t["a1"]}"/>')
        if show_values and values[i] > 0:
            add(f'<text x="{x:.1f}" y="{y-8:.1f}" fill="{t["text"]}" font-size="{8.5 if small else 10}" font-weight="600" text-anchor="middle">{values[i]}</text>')
    add("</svg>")
    return "\n".join(o)


def period_charts(days, today, years):
    out = {}
    # günlük: son 30 gün
    ds = [today - dt.timedelta(days=29 - i) for i in range(30)]
    out["gunluk"] = ("GÜNLÜK KATKILAR", "Son 30 gün",
                     [days.get(d, 0) for d in ds],
                     [f"{d.day} {MONTHS_TR[d.month-1]}" for d in ds],
                     {i for i in range(30) if (29 - i) % 5 == 0})
    # haftalık: son 26 hafta (pazartesi başlangıçlı)
    monday = today - dt.timedelta(days=today.weekday())
    ws = [monday - dt.timedelta(weeks=25 - i) for i in range(26)]
    wv = [sum(days.get(w + dt.timedelta(days=k), 0) for k in range(7)) for w in ws]
    out["haftalik"] = ("HAFTALIK KATKILAR", "Son 26 hafta",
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
    out["aylik"] = ("AYLIK KATKILAR", "Son 12 ay",
                    [per_month[k] for k in keys],
                    [f"{MONTHS_TR[m-1]} {str(y)[2:]}" for y, m in keys], set(range(12)))
    # yıllık: hesabın açıldığı yıldan bu yana
    yv = [sum(c for d, c in days.items() if d.year == yr) for yr in years]
    out["yillik"] = ("YILLIK KATKILAR", f"{years[0]}'den bugüne",
                     yv, [str(yr) for yr in years], set(range(len(years))))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="Enes-berke")
    ap.add_argument("--out", default="assets")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()

    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
    cur_start = today - dt.timedelta(days=364)
    prev_start = cur_start - dt.timedelta(days=365)
    if a.demo:
        years = list(range(2022, today.year + 1))
        days = demo_days(dt.date(years[0], 1, 1), today)
    else:
        token = os.environ["GITHUB_TOKEN"]
        years = fetch_years(a.user, token)
        if today.year not in years:
            years.append(today.year)
        days = {}
        for yr in years:
            days.update(fetch_days(a.user, token, dt.date(yr, 1, 1), min(dt.date(yr, 12, 31), today)))
        # geçen yılla karşılaştırma için önceki 12 ayın tamamı da gerekli
        days.update(fetch_days(a.user, token, prev_start, cur_start - dt.timedelta(days=1)))
    s = compute(days, today)
    charts = period_charts(days, today, years)
    os.makedirs(a.out, exist_ok=True)
    for theme in THEMES:
        with open(os.path.join(a.out, f"dashboard-{theme}.svg"), "w", encoding="utf-8") as f:
            f.write(render(s, a.user, today, theme))
        with open(os.path.join(a.out, f"streak-{theme}.svg"), "w", encoding="utf-8") as f:
            f.write(render_streak(s, theme))
        for name, (title, sub, vals, labels, idx) in charts.items():
            with open(os.path.join(a.out, f"{name}-{theme}.svg"), "w", encoding="utf-8") as f:
                f.write(render_chart(title, sub, vals, labels, theme, idx))
    print("tüm zamanlar:", s["all_total"], "| son 12 ay:", s["total"],
          "| seri:", s["current"], "| bu ay:", s["this_month"])


if __name__ == "__main__":
    main()
