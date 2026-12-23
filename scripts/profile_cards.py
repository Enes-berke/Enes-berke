#!/usr/bin/env python3
"""Profil kartları: repo görüntülenmeleri, ısı haritası, seriler, aktivite ve dönemler.

Kullanım:
  GITHUB_TOKEN=... TRAFFIC_TOKEN=... python scripts/profile_cards.py --user Enes-berke
  python scripts/profile_cards.py --demo --out /tmp/onizleme     # örnek veri

GitHub görüntülenme verisini yalnızca 14 gün saklar. Her çalıştırmada günlük
sayılar data/traffic.json ile birleştirilir, böylece sayaç büyümeye devam eder.
TRAFFIC_TOKEN yoksa diğer kartlar yine üretilir, sayaç olduğu yerde kalır.
"""
import argparse
import datetime as dt
import json
import os
import random
import urllib.error
import urllib.parse
import urllib.request

from dashboard import (DAYS_TR, FONT, MONTHS_TR, THEMES, compute, demo_days, fetch_all_days,
                       fmt, fmt_day, fmt_span, gql, nice_max, period_charts, smooth_path,
                       top_streaks)

REPOS_QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    repositories(ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false, first: 100, after: $after) {
      nodes { name }
      pageInfo { hasNextPage endCursor }
    }
  }
}"""


# ---------------------------------------------------------------- veri
def fetch_repos(user, token):
    """Fork olmayan herkese açık repo adları."""
    names, after = [], None
    while True:
        page = gql(token, REPOS_QUERY, {"login": user, "after": after})["user"]["repositories"]
        names += [r["name"] for r in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            return names
        after = page["pageInfo"]["endCursor"]


def load_traffic(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {"since": None, "tracked": 0, "repos": {}}


def update_traffic(store, user, repos, token, today):
    """Son 14 günün sayılarını depoya işler; okunamayan reponun geçmişi korunur."""
    ok = 0
    for name in repos:
        url = f"https://api.github.com/repos/{user}/{urllib.parse.quote(name)}/traffic/views"
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "User-Agent": "profile-dashboard"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                views = json.load(r)["views"]
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"::warning::{name} görüntülenmeleri okunamadı: {e}")
            continue
        ok += 1
        for v in views:
            if v["count"]:
                store["repos"].setdefault(name, {})[v["timestamp"][:10]] = [v["count"], v["uniques"]]
    if ok:
        store["tracked"] = ok
        store["since"] = store["since"] or (today - dt.timedelta(days=13)).isoformat()


def save_traffic(store, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")


def traffic_summary(store, today):
    """Kart için özet; henüz hiç veri toplanmadıysa None."""
    if not store["since"]:
        return None
    daily, uniques = {}, 0
    for days in store["repos"].values():
        for d, (count, uniq) in days.items():
            day = dt.date.fromisoformat(d)
            daily[day] = daily.get(day, 0) + count
            uniques += uniq
    since = dt.date.fromisoformat(store["since"])
    # Sayacın başlamadığı günleri sıfır gibi çizmemek için seri "since"ten başlar.
    start = max(since, today - dt.timedelta(days=29))
    series = [daily.get(start + dt.timedelta(days=i), 0) for i in range((today - start).days + 1)]
    return {
        "total": sum(daily.values()),
        "uniques": uniques,
        "since": since,
        "last14": sum(daily.get(today - dt.timedelta(days=i), 0) for i in range(14)),
        "best": max(daily.values(), default=0),
        "tracked": store["tracked"],
        "series": series,
    }


# ---------------------------------------------------------------- çizim
W, M = 1000, 16          # diğer kartlarla aynı genişlik ve kenar boşluğu
IW = W - 2 * M
R = 18
PALETTE = {
    "dark": dict(top="#1C2333", bottom="#141923", amber="#FBBF24", green="#34D399",
                 pink="#F472B6", blue="#60A5FA", glow=0.30,
                 heat=["#1F2635", "#164E63", "#0E7490", "#22A6C7", "#67E8F9"]),
    "light": dict(top="#FFFFFF", bottom="#F6F8FA", amber="#B45309", green="#047857",
                  pink="#BE185D", blue="#1D4ED8", glow=0.16,
                  heat=["#E6E9ED", "#A5E3F0", "#4CC3DB", "#0891B2", "#155E75"]),
}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "capriola.json"), encoding="utf-8") as _f:
    CAPRIOLA = json.load(_f)
ICONS = {
    "pulse": '<path d="M2.5 12.5h4l3-8 5 15 3-7h4"/>',
    "eye": '<path d="M2 12c2.4-4.3 5.8-6.5 10-6.5S19.6 7.7 22 12c-2.4 4.3-5.8 6.5-10 6.5S4.4 16.3 2 12z"/><circle cx="12" cy="12" r="3.1"/>',
    "flame": '<path d="M12 2.8c.6 3.6 5.8 5.6 5.8 11a5.8 5.8 0 0 1-11.6 0c0-2.3 1.1-3.9 2.4-5.2.3 1.500 1 2.3 1.9 2.7C10.2 8 10.7 5 12 2.8z"/>',
    "day": '<circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3L7 7M17 17l1.7 1.7M18.7 5.3L17 7M7 17l-1.7 1.7"/>',
    "week": '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 2.8V6.5M16 2.8V6.5"/>',
    "clock": '<circle cx="12" cy="12" r="8.8"/><path d="M12 6.8V12l3.6 2.2"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="3"/><path d="M3.5 10h17M8 2.8v3.7M16 2.8v3.7M7.5 15.2h9"/>',
    "trend": '<path d="M3 17.5l6-6.5 4 4 8-8.5M15.5 6.5H21V12"/>',
    "bars": '<path d="M4 20.5V13M9.3 20.5V8.5M14.7 20.5V11M20 20.5V3.5"/>',
    "year": '<path d="M7.5 3.5h9V10a4.5 4.5 0 0 1-9 0zM7.5 5.5H4V7a3.5 3.5 0 0 0 3.5 3.5M16.5 5.5H20V7a3.5 3.5 0 0 1-3.5 3.5M12 14.5V20M8.5 20.5h7"/>',
}
# Son hâl varsayılan görünümdür: animasyon çalışmazsa da kart eksiksiz görünür.
CSS = """
.in{animation:in .7s cubic-bezier(.2,.8,.2,1) backwards}
.cell{animation:fade .5s ease-out backwards}
.grow{transform-box:fill-box;transform-origin:bottom;animation:grow .9s cubic-bezier(.2,.8,.2,1) backwards}
.draw{stroke-dasharray:1;animation:draw 1.6s ease-out .4s backwards}
.halo circle:not(.ring){stroke:none}.halo text{stroke-width:3px}
.ring{transform-box:fill-box;transform-origin:center;animation:ring 2.4s ease-out infinite}
@keyframes in{from{opacity:0;transform:translateY(12px)}}
@keyframes fade{from{opacity:0}}
@keyframes grow{from{transform:scaleY(0)}}
@keyframes draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
@keyframes ring{from{opacity:.8;transform:scale(.6)}to{opacity:0;transform:scale(1.8)}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}.ring{opacity:.4}}
"""


def colors(theme):
    return {**THEMES[theme], **PALETTE[theme]}


def document(h, label, body, c, defs=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
            f'font-family="{FONT}" role="img" aria-label="{label}"><style>{CSS}</style><defs>'
            f'<linearGradient id="card" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["top"]}"/>'
            f'<stop offset="1" stop-color="{c["bottom"]}"/></linearGradient>'
            f'<linearGradient id="ln" x1="0" x2="1"><stop offset="0" stop-color="{c["a1"]}"/>'
            f'<stop offset="1" stop-color="{c["a2"]}"/></linearGradient>'
            f'<filter id="blur" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="24"/></filter>'
            f'{defs}</defs>\n{body}\n</svg>\n')


def text(x, y, s, size, fill, weight=400, anchor="start"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
            f'text-anchor="{anchor}">{s}</text>')


def capriola(x, y, s, size, fill):
    """Metni Capriola harf çizimleriyle yazar: (svg, genişlik).

    README görselleri dışarıdan font yükleyemediği için harfler çizim olarak gömülür."""
    scale, pen, out = size / CAPRIOLA["unitsPerEm"], 0, []
    for ch in s:
        advance, path = CAPRIOLA["glyphs"][ch]
        if path:
            out.append(f'<path transform="translate({pen} 0)" d="{path}"/>')
        pen += advance
    return (f'<g transform="translate({x:.1f} {y:.1f}) scale({scale:.5f} {-scale:.5f})" fill="{fill}">{"".join(out)}</g>',
            pen * scale)


def panel(x, y, w, h, c, clip, glows=()):
    """Köşelerinde renkli ışıma olan kart. glows: (cx, cy, r, renk), karta göre."""
    lights = "".join(f'<circle cx="{x+gx:.1f}" cy="{y+gy:.1f}" r="{r}" fill="{col}" opacity="{c["glow"]}" filter="url(#blur)"/>'
                     for gx, gy, r, col in glows)
    box = f'x="{x:.1f}" y="{y}" width="{w:.1f}" height="{h}" rx="{R}"'
    return (f'<clipPath id="{clip}"><rect {box}/></clipPath><rect {box} fill="url(#card)"/>'
            f'<g clip-path="url(#{clip})">{lights}</g><rect {box} fill="none" stroke="{c["border"]}"/>')


def badge(cx, cy, name, col):
    return (f'<circle cx="{cx:.1f}" cy="{cy}" r="17" fill="{col}" fill-opacity=".15"/>'
            f'<g transform="translate({cx-9.6:.1f} {cy-9.6:.1f}) scale(.8)" fill="none" stroke="{col}" '
            f'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>')


def area_gradient(c):
    return (f'<linearGradient id="area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["a1"]}" stop-opacity=".3"/>'
            f'<stop offset="1" stop-color="{c["a1"]}" stop-opacity="0"/></linearGradient>')


def render_views(v, today, theme):
    c = colors(theme)
    h = 190
    body = [panel(M, 8, IW, h, c, "p", [(90, 10, 80, c["blue"]), (IW - 90, h - 10, 85, c["a2"])]),
            badge(M + 41, 49, "eye", c["blue"]),
            text(M + 68, 54, "Repo görüntülenmeleri", 14, c["text"], 600)]
    if v is None:
        body.append(text(M + 24, 118, "Veri toplanıyor", 28, c["text"], 700))
        body.append(text(M + 24, 146, "İlk ölçümden sonra burada görünecek", 12, c["muted"]))
        return document(h + 16, "Repo görüntülenmeleri", "\n".join(body), c)

    body.append(text(M + 24, 124, fmt(v["total"]), 54, c["text"], 750))
    body.append(text(M + 26, 158, f'{fmt_day(v["since"])} tarihinden beri · {fmt(v["uniques"])} günlük tekil', 12, c["muted"]))
    for i, (label, value, col) in enumerate([("Son 14 gün", v["last14"], c["green"]),
                                             ("En iyi gün", v["best"], c["amber"]),
                                             ("İzlenen repo", v["tracked"], c["pink"])]):
        y = 48 + i * 50
        body.append(f'<circle cx="386" cy="{y-4}" r="3.5" fill="{col}"/>'
                    + text(399, y, label, 12, c["muted"]) + text(399, y + 22, fmt(value), 19, c["text"], 700))

    x0, x1, y0, y1 = 560, W - M - 36, 72, 164
    s = v["series"]
    title = "Son 30 gün" if len(s) == 30 else f"Son {len(s)} gün"
    body.append(text(x0, 44, title, 12, c["muted"]))
    body.append(text(W - M - 20, 44, f"güncellendi: {today.isoformat()}", 10, c["muted"], anchor="end"))
    top = max(s + [1])
    pts = [(x0 + (x1 - x0) * i / max(len(s) - 1, 1), y1 - (y1 - y0) * n / top) for i, n in enumerate(s)]
    line = smooth_path(pts, y1)
    body.append(f'<path d="{line} L{x1},{y1} L{x0},{y1} Z" fill="url(#area)" class="in"/>')
    body.append(f'<path d="{line}" class="draw" pathLength="1" fill="none" stroke="url(#ln)" stroke-width="2.6" stroke-linecap="round"/>')
    ex, ey = pts[-1]
    body.append(f'<circle class="ring" cx="{ex:.1f}" cy="{ey:.1f}" r="8" fill="none" stroke="{c["a2"]}" stroke-width="1.5"/>'
                f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="4.5" fill="{c["a2"]}"/>')
    return document(h + 16, "Repo görüntülenmeleri", "\n".join(body), c, area_gradient(c))


def render_heatmap(days, today, theme):
    """Pazartesi başlangıçlı ısı haritası; tonlar aktif günlerin çeyrekliklerine göre."""
    c = colors(theme)
    h, pitch, cell, gx, gy = 208, 17.3, 14, M + 24, 78
    active = sorted(n for n in days.values() if n)
    cuts = [active[int(len(active) * q)] for q in (.25, .5, .75)] if active else []
    start = min(days)
    monday = start - dt.timedelta(days=start.weekday())
    body = [panel(M, 8, IW, h, c, "p", [(IW - 60, 0, 70, c["a1"])]),
            text(gx, 43, f'Katkı takvimi<tspan dx="8" font-size="11.5" font-weight="400" fill="{c["muted"]}">Son 12 ayda {fmt(sum(days.values()))} katkı</tspan>', 15, c["text"], 600)]
    lx = W - M - 24
    body.append(text(lx, 42, "Çok", 11, c["muted"], anchor="end"))
    for i, shade in enumerate(c["heat"]):
        body.append(f'<rect x="{lx-116+i*17}" y="31" width="13" height="13" rx="4" fill="{shade}"/>')
    body.append(text(lx - 123, 42, "Az", 11, c["muted"], anchor="end"))

    last_label = -3
    for d in sorted(days):
        n = days[d]
        col, row = (d - monday).days // 7, d.weekday()
        x, y = gx + col * pitch, gy + row * pitch
        if (d.day == 1 or d == start) and col - last_label >= 3 and col < 52:
            # Ayın sonunda başlayan ilk sütun, sıradaki ayın etiketine yer bıraksın.
            if d != start or d.day <= 15:
                body.append(text(x, 68, MONTHS_TR[d.month - 1], 11, c["muted"]))
                last_label = col
        rect = f'x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="4"'
        if n:
            shade = c["heat"][1 + sum(n > q for q in cuts)]
            body.append(f'<rect class="cell" style="animation-delay:{col*.02+row*.015:.2f}s" {rect} fill="{shade}"/>')
        else:
            body.append(f'<rect {rect} fill="{c["heat"][0]}"/>')
        if d == today:
            body.append(f'<rect class="ring" {rect} fill="none" stroke="{c["a2"]}" stroke-width="1.5"/>')
    return document(h + 16, "Katkı ısı haritası", "\n".join(body), c)


def render_streak(s, days, today, theme):
    """Toplam (birikimli eğri), güncel seri (rekora ilerleme halkası), en uzun seri (ilk 5)."""
    c = colors(theme)
    h, gap = 176, 12
    w = (IW - 2 * gap) / 3
    out = []

    def card(i, icon, col, label, value, unit, note, extra):
        x = M + i * (w + gap)
        suffix = f'<tspan dx="6" font-size="15" font-weight="500" fill="{c["muted"]}">{unit}</tspan>' if unit else ""
        out.append(f'<g class="in" style="animation-delay:{i*.12:.2f}s">'
                   + panel(x, 8, w, h, c, f"s{i}", [(20, 4, 62, col)]) + extra(x, f"s{i}")
                   + badge(x + 35, 43, icon, col) + text(x + 62, 48, label, 13.5, c["text"], 600)
                   + text(x + 18, 112, fmt(value) + suffix, 46, c["text"], 750)
                   + text(x + 19, 136, note, 11.5, c["muted"]) + "</g>")

    def growth(x, clip):
        """Hesabın başından bugüne birikimli katkı, kartın tabanına yaslı."""
        first = s["first"] or today
        span, n, total = max((today - first).days, 1), 36, max(s["all_total"], 1)
        ordered, k, acc, pts = sorted(days.items()), 0, 0, []
        for i in range(n + 1):
            limit = first + dt.timedelta(days=round(span * i / n))
            while k < len(ordered) and ordered[k][0] <= limit:
                acc += ordered[k][1]
                k += 1
            pts.append((x + w * i / n, 178 - 78 * acc / total))
        line = "M" + " L".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        return (f'<g clip-path="url(#{clip})"><path d="{line} L{x+w:.1f},184 L{x:.1f},184 Z" fill="url(#area)"/>'
                f'<path d="{line}" class="draw" pathLength="1" fill="none" stroke="url(#ln)" stroke-width="2.4" stroke-linejoin="round"/></g>')

    def progress(x, _):
        cx, cy, r = x + w - 58, 84, 34
        share = s["current"] / s["longest"] if s["longest"] else 0
        ring = f'cx="{cx:.1f}" cy="{cy}" r="{r}" fill="none" stroke-width="8"'
        o = f'<circle {ring} stroke="{c["heat"][0]}"/>'
        if share:
            o += (f'<circle {ring} stroke="url(#warm)" stroke-linecap="round" pathLength="100" '
                  f'stroke-dasharray="{share*100:.1f} 100" transform="rotate(-90 {cx:.1f} {cy})"/>')
        o += text(cx, cy + 2, f"%{share*100:.0f}", 15, c["text"], 700, "middle")
        o += text(cx, cy + 15, "rekorun", 9, c["muted"], anchor="middle")
        step = (w - 36) / 14          # son 14 gün, sağdaki bugün
        for i in range(14):
            d = today - dt.timedelta(days=13 - i)
            fill = "url(#warm)" if days.get(d, 0) else c["heat"][0]
            o += f'<rect x="{x+18+i*step:.1f}" y="156" width="{step-5:.1f}" height="9" rx="4.5" fill="{fill}"/>'
        return o

    def ranking(x, _):
        runs = top_streaks(days)
        x0, full = x + w - 122, 78
        o = text(x0, 48, "İlk 5 seri", 11, c["muted"])
        for i, n in enumerate(runs):
            y = 64 + i * 21
            col = "url(#bar)" if i == 0 else c["a2"]
            o += (f'<rect x="{x0:.1f}" y="{y}" width="{full}" height="9" rx="4.5" fill="{c["heat"][0]}"/>'
                  f'<rect x="{x0:.1f}" y="{y}" width="{max(full*n/runs[0], 9):.1f}" height="9" rx="4.5" fill="{col}" opacity="{1 if i == 0 else .55}"/>'
                  + text(x + w - 20, y + 8.5, n, 11, c["text"] if i == 0 else c["muted"], 700 if i == 0 else 500, "end"))
        return o

    card(0, "pulse", c["a1"], "Toplam katkı", s["all_total"], "",
         f'{fmt_day(s["first"])} – bugün' if s["first"] else "—", growth)
    card(1, "flame", c["amber"], "Güncel seri", s["current"], "gün",
         fmt_span(s["current_start"], s["current_end"]) if s["current"] else "aktif seri yok", progress)
    card(2, "year", c["a2"], "En uzun seri", s["longest"], "gün",
         fmt_span(s["longest_start"], s["longest_end"]), ranking)
    warm = (f'<linearGradient id="warm" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c["amber"]}"/>'
            f'<stop offset="1" stop-color="{c["pink"]}"/></linearGradient>'
            f'<linearGradient id="bar" x1="0" x2="1"><stop offset="0" stop-color="{c["a2"]}"/><stop offset="1" stop-color="{c["a1"]}"/></linearGradient>')
    return document(h + 16, "Toplam katkı ve seriler", "\n".join(out), c, area_gradient(c) + warm)


def render_activity(s, user, today, theme):
    """Solda 2x2 özet kutuları, sağda haftanın günleri."""
    c = colors(theme)
    body = []
    day, best = s["best_day"]

    def change(now, before):
        """(yüzde değişim, renk); önceki dönem boşsa oran hesaplanamaz."""
        if not before:
            return ("yeni", c["up"]) if now else ("—", c["muted"])
        pct = (now - before) / before * 100
        return (f'▲ %{pct:.0f}', c["up"]) if pct >= 0 else (f'▼ %{-pct:.0f}', c["down"])

    yearly, yearly_col = change(s["total"], s["prev_total"])
    monthly, monthly_col = change(s["this_month"], s["last_month"])
    y, h, gap = 8, 248, 12
    half = (IW - gap) / 2
    tw, th = (half - gap) / 2, (h - gap) / 2
    for i, (label, value, note, icon, col) in enumerate([
            ("Yıllık değişim", f'<tspan fill="{yearly_col}">{yearly}</tspan>', "önceki 12 aya göre", "pulse", c["green"]),
            ("Bu ay", fmt(s["this_month"]), f'<tspan fill="{monthly_col}" font-weight="700">{monthly}</tspan><tspan dx="5">geçen aya göre</tspan>', "week", c["a1"]),
            ("En iyi gün", fmt(best), fmt_day(day), "year", c["amber"]),
            ("Aktif gün", s["active"], f'365 günün %{s["active"]/365*100:.0f}', "day", c["pink"])]):
        x, ty = M + (i % 2) * (tw + gap), y + (i // 2) * (th + gap)
        body.append(f'<g class="in" style="animation-delay:{i*.1:.1f}s">'
                    + panel(x, ty, tw, th, c, f"k{i}", [(tw - 14, 6, 50, col)])
                    + badge(x + 33, ty + 32, icon, col) + text(x + 60, ty + 37, label, 13.5, c["text"], 600)
                    + text(x + 18, ty + 82, value, 32, c["text"], 700)
                    + text(x + 18, ty + 104, note, 11.5, c["muted"]) + "</g>")

    rx, rw, base = M + half + gap, half, y + h - 40
    body.append(panel(rx, y, rw, h, c, "d", [(rw - 30, 0, 75, c["a2"])]))
    body.append(text(rx + 24, y + 35, "Haftanın günleri", 15, c["text"], 600)
                + text(rx + 24, y + 54, "Hangi gün daha üretkenim?", 11.5, c["muted"]))
    wd, total = s["weekday"], sum(s["weekday"]) or 1
    lead, slot, track = max(range(7), key=lambda i: wd[i]), (rw - 32) / 7, 112
    for i, n in enumerate(wd):
        cx, on = rx + 16 + slot * (i + .5), i == lead and n
        fh = max(track * n / max(wd + [1]), 26) if n else 0
        body.append(f'<rect x="{cx-13:.1f}" y="{base-track}" width="26" height="{track}" rx="13" fill="{c["heat"][0]}"/>')
        if n:
            body.append(f'<rect class="grow" style="animation-delay:{.3+i*.06:.2f}s" x="{cx-13:.1f}" y="{base-fh:.1f}" width="26" height="{fh:.1f}" rx="13" fill="url(#col)" opacity="{1 if on else .5}"/>')
        body.append(text(cx, base - track - 10, f"%{n/total*100:.0f}", 11.5, c["a1"] if on else c["muted"], 700 if on else 500, "middle")
                    + text(cx, base + 22, DAYS_TR[i], 11, c["text"] if on else c["muted"], 600 if on else 400, "middle"))
    body.append(text(W - M - 4, y + h + 16, f"@{user} · güncellendi: {today.isoformat()}", 9.5, c["muted"], anchor="end"))
    col = (f'<linearGradient id="col" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["a2"]}"/>'
           f'<stop offset="1" stop-color="{c["a1"]}"/></linearGradient>')
    return document(y + h + 24, "GitHub aktivite özeti", "\n".join(body), c, col)


PERIODS = {   # dosya adı: (birim, simge, renk)
    "gunluk": ("gün", "clock", "a1"), "haftalik": ("hafta", "calendar", "green"),
    "aylik": ("ay", "trend", "pink"), "yillik": ("yıl", "bars", "amber"),
}


HEADINGS = {"gunluk": ("Günlük", "son 30 gün"), "haftalik": ("Haftalık", "son 26 hafta"),
            "aylik": ("Aylık", "son 12 ay"), "yillik": ("Yıllık", "tüm yıllar")}


def render_heading(name, theme):
    """README'deki açılır bölümün başlığı: kartıyla aynı renkte simge ve Capriola metin."""
    c = colors(theme)
    _, icon, key = PERIODS[name]
    mark = (f'<rect x=".75" y=".75" width="28.5" height="28.5" rx="9" fill="{c[key]}" fill-opacity=".14" stroke="{c[key]}" stroke-opacity=".38" stroke-width="1.2"/>'
            f'<g transform="translate(6.6 6.6) scale(.7)" fill="none" stroke="{c[key]}" stroke-width="2.2" '
            f'stroke-linecap="round" stroke-linejoin="round">{ICONS[icon]}</g>')
    title, note = HEADINGS[name]
    main_svg, w1 = capriola(41, 21, title, 17, c["text"])
    note_svg, w2 = capriola(41 + w1 + 8, 21, f"· {note}", 14, c["muted"])
    w = round(41 + w1 + 8 + w2 + 2)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="30" viewBox="0 0 {w} 30" '
            f'role="img" aria-label="{title} · {note}">{mark}{main_svg}{note_svg}</svg>\n')


def render_period(name, title, subtitle, values, labels, label_idx, theme):
    """Dönem kartı: solda toplam, ortada özet, sağda her noktasında değeri yazan grafik."""
    c = colors(theme)
    unit, icon, key = PERIODS[name]
    col, h, n = c[key], 200, len(values)
    peak = max(range(n), key=lambda i: values[i])
    average = f"{sum(values) / n:.1f}".replace(".", ",")
    body = [panel(M, 8, IW, h, c, "p", [(80, 6, 78, col), (IW - 80, h - 4, 80, c["a2"])]),
            badge(M + 41, 49, icon, col),
            capriola(M + 68, 54, title, 14, c["text"])[0],
            text(M + 24, 128, fmt(sum(values)), 54, c["text"], 750),
            text(M + 26, 162, f"{subtitle} · toplam katkı", 12, c["muted"])]
    best = f"En iyi {unit} · {labels[peak]}" if values[peak] else f"En iyi {unit}"
    active = f'{sum(1 for v in values if v)}<tspan font-size="12" font-weight="400" fill="{c["muted"]}"> / {n}</tspan>'
    for i, (label, value, dot) in enumerate([(f"Ortalama / {unit}", average, c["green"]),
                                             (best, fmt(values[peak]), c["amber"]),
                                             (f"Aktif {unit}", active, c["pink"])]):
        y = 53 + i * 50
        body.append(f'<circle cx="268" cy="{y-4}" r="3.5" fill="{dot}"/>'
                    + text(281, y, label, 12, c["muted"]) + text(281, y + 22, value, 19, c["text"], 700))

    x0, x1, y0, y1 = 450, W - M - 32, 46, 164
    top = nice_max(max(values + [1]))
    for i in range(4):
        y = y1 - (y1 - y0) * i / 3
        body.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" stroke="{c["muted"]}" stroke-opacity=".14"/>')
    pts = [(x0 + (x1 - x0) * i / max(n - 1, 1), y1 - (y1 - y0) * v / top) for i, v in enumerate(values)]
    if n > 1:
        line = smooth_path(pts, y1)
        body.append(f'<path d="{line} L{x1},{y1} L{x0},{y1} Z" fill="url(#area)" class="in"/>'
                    f'<path d="{line}" class="draw" pathLength="1" fill="none" stroke="url(#ln)" stroke-width="2.6" stroke-linecap="round"/>')
    dense = n > 20
    # Sayıların arkasındaki kontur, dik yerlerde çizginin üstlerinden geçmesini önler.
    body.append(f'<g paint-order="stroke" stroke="{c["bottom"]}" stroke-linejoin="round" class="halo">')
    for i, (x, y) in enumerate(pts):
        if i in label_idx:
            body.append(text(x, y1 + 22, labels[i], 10, c["muted"], anchor="middle"))
        if i == peak and values[i]:
            body.append(f'<circle class="ring" cx="{x:.1f}" cy="{y:.1f}" r="8" fill="none" stroke="{c["a2"]}" stroke-width="1.5"/>'
                        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{c["a2"]}"/>'
                        + text(x, y - 11, fmt(values[i]), 12, c["a1"], 700, "middle"))
        elif values[i]:
            body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{2 if dense else 2.8}" fill="{c["a1"]}"/>'
                        + text(x, y - 8, fmt(values[i]), 9 if dense else 10.5, c["text"], 600, "middle"))
    body.append("</g>")
    return document(h + 16, title, "\n".join(body), c, area_gradient(c))


# ---------------------------------------------------------------- çalıştırma
def demo(today):
    rnd = random.Random(7)
    store = {"since": (today - dt.timedelta(days=60)).isoformat(), "tracked": 3, "repos": {}}
    for name, scale in (("a", 40), ("b", 25), ("c", 12)):
        store["repos"][name] = {(today - dt.timedelta(days=i)).isoformat(): [n, n // 3 + 1]
                                for i in range(61) for n in [int(rnd.random() ** 2 * scale) + 1]}
    return store


def write_cards(out, user, days, years, traffic, today):
    os.makedirs(out, exist_ok=True)
    start = today - dt.timedelta(days=364)
    last_year = {d: n for d, n in days.items() if start <= d <= today}
    periods = period_charts(days, today, years)
    summary = compute(days, today)
    for theme in THEMES:
        cards = {"views": render_views(traffic, today, theme),
                 "heatmap": render_heatmap(last_year, today, theme),
                 "streak": render_streak(summary, days, today, theme),
                 "dashboard": render_activity(summary, user, today, theme)}
        for name, (title, subtitle, values, labels, label_idx) in periods.items():
            cards[name] = render_period(name, title, subtitle, values, labels, label_idx, theme)
            cards[f"baslik-{name}"] = render_heading(name, theme)
        for name, svg in cards.items():
            with open(os.path.join(out, f"{name}-{theme}.svg"), "w", encoding="utf-8") as f:
                f.write(svg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="Enes-berke")
    ap.add_argument("--out", default="assets")
    ap.add_argument("--data", default="data/traffic.json")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()

    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
    utc_today = dt.datetime.now(dt.timezone.utc).date()   # trafik günleri UTC
    if a.demo:
        store = demo(utc_today)
        years = list(range(2022, today.year + 1))
        days = demo_days(dt.date(years[0], 1, 1), today)
    else:
        token = os.environ["GITHUB_TOKEN"]
        days, years = fetch_all_days(a.user, token, today)
        store = load_traffic(a.data)
        if os.environ.get("TRAFFIC_TOKEN"):
            update_traffic(store, a.user, fetch_repos(a.user, token), os.environ["TRAFFIC_TOKEN"], utc_today)
        else:
            print("::warning::TRAFFIC_TOKEN tanımlı değil, görüntülenme sayacı güncellenmedi")
        save_traffic(store, a.data)
    write_cards(a.out, a.user, days, years, traffic_summary(store, utc_today), today)
    print("kartlar yazıldı:", a.out)


if __name__ == "__main__":
    main()
