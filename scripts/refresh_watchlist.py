#!/usr/bin/env python3
"""Regenerate watchlist.html from fresh Yahoo Finance chart-API data.

Runs in GitHub Actions (see .github/workflows/refresh-watchlist.yml) and can
also be run by hand:  python3 scripts/refresh_watchlist.py [output_path]

Fail-safe contract: every asset is fetched and validated BEFORE anything is
written. If any fetch or parse fails, the script exits non-zero and the
existing watchlist.html (the last good snapshot) is left untouched -- stale
data is never re-stamped as fresh.

Insight honesty rules (same as the hand-built page):
  * every figure is computed from the fetched data;
  * context lines come only from the desk's approved record (see CONTEXT);
  * watch lines are data levels only -- no calls, no targets, no catalysts;
  * no average-volume claims (Yahoo's quote endpoint was unavailable).
Stdlib only (urllib / json / zoneinfo). No pip installs.
"""

import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (compatible; trade-desk-watchlist-refresh/1.0)"}
HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")

# --------------------------------------------------------------------------
# Asset registry: display identity + Yahoo symbol + approved context line.
# --------------------------------------------------------------------------
ASSETS = [
    {
        "key": "MNQ", "group": "futures", "yahoo": "MNQ=F", "dollar": False,
        "sym": '/MNQ<span class="suf">H27</span>', "name": "Micro Nasdaq-100",
        "context": "The flagship&rsquo;s market &mdash; NAS100 Setup A+ trades "
                   "this index in the 9:30&ndash;10:30 ET window only. It is in "
                   "shadow phase; live trading is blocked at the gates.",
    },
    {
        "key": "MCL", "group": "futures", "yahoo": "CL=F", "dollar": False,
        "sym": '/MCL<span class="suf">G27</span>', "name": "Micro Crude Oil",
        "context": "Oil sits under the desk&rsquo;s Venezuela thesis watch "
                   "&mdash; CVX, SLB and NU are tracked daily. The desk&rsquo;s "
                   "oil-shock gate flips to news-day handling if WTI moves "
                   "&plusmn;15% over 20 days.",
    },
    {
        "key": "MGC", "group": "futures", "yahoo": "GC=F", "dollar": False,
        "sym": '/MGC<span class="suf">G27</span>', "name": "Micro Gold",
        "context": "Gold is a desk market (XAU/USD) with no admitted stream "
                   "&mdash; this is exposure context, not a signal.",
    },
    {
        "key": "MES", "group": "futures", "yahoo": "ES=F", "dollar": False,
        "sym": '/MES<span class="suf">H27</span>', "name": "Micro S&amp;P 500",
        "context": "Broad US equity tape &mdash; the desk reads it as "
                   "risk-sentiment context.",
    },
    {
        "key": "NDX", "group": "options", "yahoo": "^NDX", "dollar": False,
        "sym": "NDX", "name": "Nasdaq-100 Index",
        "context": "Broad US equity tape &mdash; the desk reads it as "
                   "risk-sentiment context.",
    },
    {
        "key": "USO", "group": "options", "yahoo": "USO", "dollar": True,
        "sym": "USO", "name": "United States Oil Fund",
        "context": "The oil fund &mdash; same Venezuela thesis watch as /MCL. "
                   "The desk&rsquo;s oil-shock gate keys off WTI&rsquo;s "
                   "20-day move (&plusmn;15%).",
    },
    {
        "key": "GLD", "group": "options", "yahoo": "GLD", "dollar": True,
        "sym": "GLD", "name": "SPDR Gold Trust",
        "context": "Gold in fund form &mdash; gold (XAU/USD) is a desk market "
                   "with no admitted stream.",
    },
    {
        "key": "QQQ", "group": "options", "yahoo": "QQQ", "dollar": True,
        "sym": "QQQ", "name": "Invesco QQQ",
        "context": "Broad US equity tape &mdash; the desk reads it as "
                   "risk-sentiment context.",
    },
    {
        "key": "SPY", "group": "options", "yahoo": "SPY", "dollar": True,
        "sym": "SPY", "name": "SPDR S&amp;P 500 ETF",
        "context": "Broad US equity tape &mdash; the desk reads it as "
                   "risk-sentiment context.",
    },
    {
        "key": "MARA", "group": "options", "yahoo": "MARA", "dollar": True,
        "sym": "MARA", "name": "MARA Holdings",
        "context": "Crypto-beta equity &mdash; it trades off BTC. BTC and ETH "
                   "are desk markets but shadow only; no crypto stream is "
                   "admitted.",
    },
]

TEMPLATE = '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n<meta name="theme-color" content="#05070f">\n<title>Watchlist — Trade Desk</title>\n<style>\n:root{\n  --bg:#05070f; --bg2:#070b18; --panel:#0a0f22; --panel2:#0d1330;\n  --line:rgba(148,170,255,.10); --line2:rgba(148,170,255,.16);\n  --txt:#eef1ff; --mut:#8b94b8; --mut2:#5d6690;\n  --gold:#f5b301; --grn:#3ddc74; --red:#ff5a5a;\n  --grn-bg:rgba(61,220,116,.13); --red-bg:rgba(255,90,90,.13);\n}\n*{margin:0;padding:0;box-sizing:border-box;-webkit-tap-highlight-color:transparent}\nhtml{scrollbar-color:#26305a var(--bg)}\nbody{\n  background:\n    radial-gradient(1100px 500px at 50% -180px, rgba(70,83,158,.28), transparent 60%),\n    linear-gradient(180deg, var(--bg2), var(--bg) 340px);\n  color:var(--txt);\n  font-family:-apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, Helvetica, Arial, sans-serif;\n  font-variant-numeric:tabular-nums;\n  min-height:100vh;\n}\n.wrap{max-width:720px;margin:0 auto;padding:0 16px 40px}\nheader{padding:30px 2px 0}\n.kicker{font-size:11px;letter-spacing:.22em;text-transform:uppercase;color:var(--gold);font-weight:700}\nh1{font-size:34px;font-weight:800;letter-spacing:-.02em;margin-top:6px}\n.stamp{color:var(--mut);font-size:13px;margin-top:7px}\n.stamp b{color:#c6cdf0;font-weight:600}\n.tabs{\n  display:flex;gap:4px;margin:20px 0 18px;padding:4px;\n  background:rgba(148,170,255,.06);border:1px solid var(--line);border-radius:13px;\n  position:sticky;top:10px;z-index:5;backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);\n}\n.tab{\n  flex:1;appearance:none;border:0;background:transparent;color:var(--mut);\n  font:inherit;font-size:14px;font-weight:600;padding:9px 0;border-radius:9px;cursor:pointer;\n  transition:background .25s ease,color .25s ease;\n}\n.tab.on{background:var(--panel2);color:var(--txt);box-shadow:0 1px 8px rgba(0,0,0,.45), inset 0 0 0 1px var(--line2)}\n.ghead{\n  display:flex;align-items:baseline;gap:10px;margin:22px 2px 10px;\n}\n.ghead h2{font-size:13px;font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:#c6cdf0}\n.ghead span{font-size:12px;color:var(--mut)}\n.panel{\n  background:linear-gradient(180deg, var(--panel2), var(--panel));\n  border:1px solid var(--line);border-radius:18px;overflow:hidden;\n  box-shadow:0 14px 34px rgba(0,0,0,.38);\n}\n.row{padding:13px 16px 11px;cursor:pointer;transition:background .2s ease;outline:none}\n.row + .row{border-top:1px solid var(--line)}\n.row:hover,.row:focus-visible{background:rgba(148,170,255,.05)}\n.row:active{background:rgba(148,170,255,.09)}\n.r-main{display:flex;align-items:center;gap:14px}\n.sym{min-width:118px}\n.sym-t{font-size:17px;font-weight:700;letter-spacing:.01em}\n.sym-t .suf{color:var(--mut);font-weight:500;font-size:13px;margin-left:5px}\n.sym-n{color:var(--mut);font-size:12.5px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:150px}\n.sparkw{flex:1;display:flex;justify-content:center;min-width:64px}\n.spark{width:104px;height:36px;max-width:100%}\n.px{text-align:right;min-width:118px}\n.px-p{font-size:16.5px;font-weight:700}\n.px-s{display:flex;gap:8px;align-items:center;justify-content:flex-end;margin-top:4px}\n.pill{font-size:12px;font-weight:700;padding:2.5px 7px;border-radius:6px}\n.pill.up{color:var(--grn);background:var(--grn-bg)}\n.pill.dn{color:var(--red);background:var(--red-bg)}\n.vol{font-size:12px;color:var(--mut)}\n.read{display:flex;gap:8px;align-items:baseline;margin-top:9px;font-size:12.5px;line-height:1.4;color:#a7b0d4}\n.read .tick{flex:none;width:6px;height:6px;border-radius:2px;position:relative;top:-1px}\n.read .tick.up{background:var(--grn)}\n.read .tick.dn{background:var(--red)}\n.range{display:flex;align-items:center;gap:9px;margin-top:9px}\n.r-lab{font-size:10.5px;color:var(--mut2);min-width:52px}\n.r-lab.r-hi{text-align:right}\n.r-track{position:relative;flex:1;height:3px;border-radius:2px;background:rgba(148,170,255,.15)}\n.r-dot{position:absolute;top:50%;width:7px;height:7px;border-radius:50%;background:#dfe6ff;box-shadow:0 0 0 2px rgba(223,230,255,.18);transform:translate(-50%,-50%)}\n.detail{display:grid;grid-template-rows:0fr;transition:grid-template-rows .32s ease}\n.detail > .d-in{overflow:hidden}\n.row.open .detail{grid-template-rows:1fr}\n.d-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;padding:0}\n.detail .d-grid > div{padding-top:11px}\n.d-grid span{display:block;font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--mut2)}\n.d-grid b{font-size:13.5px;font-weight:600;color:#dbe1fa}\n.d-grid b.up{color:var(--grn)}\n.d-grid b.dn{color:var(--red)}\n.insight{\n  margin-top:12px;padding:11px 13px 10px;border-radius:10px;\n  background:rgba(245,179,1,.05);border:1px solid var(--line);border-left:3px solid var(--gold);\n}\n.ins-lab{font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--gold);font-weight:700;margin-bottom:6px}\n.insight p{font-size:13px;line-height:1.55;color:#c9d1f2;margin-top:6px}\n.insight p:first-of-type{margin-top:0}\n.insight p b{color:#eef1ff;font-weight:600}\n.insight .ik{font-size:10.5px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--mut);margin-right:7px}\n.ins-note{font-size:11px;color:var(--mut2);font-style:italic;margin-top:9px}\n.hidden{display:none !important}\nfooter{margin-top:26px;color:var(--mut2);font-size:12px;line-height:1.65;padding:0 2px}\nfooter a{color:var(--gold);text-decoration:none;font-weight:600}\nfooter a:hover{text-decoration:underline}\n@media (max-width:520px){\n  .sym{min-width:96px}\n  .sym-n{max-width:104px}\n  .px{min-width:104px}\n  .px-p{font-size:15.5px}\n  .spark{width:76px;height:32px}\n  .d-grid{grid-template-columns:repeat(2,1fr)}\n  h1{font-size:29px}\n}\n@media (prefers-reduced-motion: reduce){\n  .tab,.row,.detail{transition:none}\n}\n</style>\n</head>\n<body>\n<div class="wrap">\n  <header>\n    <div class="kicker">Trade Desk</div>\n    <h1>Watchlist</h1>\n    <div class="stamp"><b>Quotes as of @@STAMP@@</b> · Snapshot — not live</div>\n    <nav class="tabs" role="tablist" aria-label="Watchlist groups">\n      <button class="tab" data-tab="futures" role="tab">Futures</button>\n      <button class="tab" data-tab="options" role="tab">Options</button>\n      <button class="tab on" data-tab="all" role="tab" aria-selected="true">All</button>\n    </nav>\n  </header>\n\n  <section data-section="futures">\n    <div class="ghead"><h2>Futures</h2><span>Micro contracts</span></div>\n    <div class="panel">\n@@FUTURES_ROWS@@\n    </div>\n  </section>\n\n  <section data-section="options">\n    <div class="ghead"><h2>Options</h2><span>Watch names</span></div>\n    <div class="panel">\n@@OPTIONS_ROWS@@\n    </div>\n  </section>\n\n  <footer>\n    Source: Yahoo Finance — MNQ=F · CL=F · GC=F · ES=F · ^NDX · USO · GLD · QQQ · SPY · MARA. Prices are a one-time snapshot from the time above; tap a row for the day&rsquo;s numbers and the desk&rsquo;s read on each name. Reads are computed from the snapshot above — context only, not trade signals.<br>\n    /MCL shows the G27 (Feb 2027) front contract — the F27 contract expires Dec 18 and its quote had gone stale.<br>\n    <a href="index.html">&larr; Back to the Trade Desk</a>\n  </footer>\n</div>\n<script>\n(function(){\n  var tabs = document.querySelectorAll(".tab");\n  var sections = document.querySelectorAll("[data-section]");\n  function setTab(name){\n    tabs.forEach(function(t){\n      var on = t.getAttribute("data-tab") === name;\n      t.classList.toggle("on", on);\n      t.setAttribute("aria-selected", on ? "true" : "false");\n    });\n    sections.forEach(function(s){\n      s.classList.toggle("hidden", name !== "all" && s.getAttribute("data-section") !== name);\n    });\n  }\n  tabs.forEach(function(t){\n    t.addEventListener("click", function(){ setTab(t.getAttribute("data-tab")); });\n  });\n  document.querySelectorAll(".row").forEach(function(r){\n    function toggle(){\n      var open = r.classList.toggle("open");\n      r.setAttribute("aria-expanded", open ? "true" : "false");\n    }\n    r.addEventListener("click", toggle);\n    r.addEventListener("keydown", function(e){\n      if(e.key === "Enter" || e.key === " "){ e.preventDefault(); toggle(); }\n    });\n  });\n})();\n</script>\n</body>\n</html>\n'

# --------------------------------------------------------------------------
# Formatting helpers (match the hand-built page byte-for-byte in style).
# --------------------------------------------------------------------------
MINUS = "\u2212"


def fmt_price(v, dollar):
    s = f"{v:,.2f}"
    return ("$" + s) if dollar else s


def fmt_pct(v, digits=2):
    """Signed percent: +4.11% / -1.44% with a true minus sign."""
    s = f"{v * 100:+.{digits}f}%"
    return s.replace("-", MINUS)


def fmt_vol_short(v):
    if v is None:
        return None
    if v >= 1_000_000:
        return f"{v / 1_000_000:.1f}M"
    if v >= 1_000:
        return f"{v / 1_000:.1f}K"
    return str(int(v))


def fmt_vol_full(v):
    if v is None:
        return "&mdash;"
    return f"{int(v):,}"


# --------------------------------------------------------------------------
# Yahoo chart API.
# --------------------------------------------------------------------------
def fetch_chart(symbol, rng, interval):
    path = ("/v8/finance/chart/" + urllib.parse.quote(symbol, safe="")
            + f"?range={rng}&interval={interval}&includePrePost=false")
    last_err = None
    for host in HOSTS:
        try:
            req = urllib.request.Request("https://" + host + path, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = json.load(resp)
            result = payload["chart"]["result"]
            if not result:
                raise ValueError(f"empty chart result for {symbol}")
            return result[0]
        except Exception as exc:  # try the mirror host, then give up
            last_err = exc
    raise RuntimeError(f"chart fetch failed for {symbol}: {last_err}")


def fetch_asset(asset):
    intra = fetch_chart(asset["yahoo"], "1d", "5m")
    daily = fetch_chart(asset["yahoo"], "1mo", "1d")
    meta = intra["meta"]
    quote = intra["indicators"]["quote"][0]
    closes = [c for c in quote["close"] if c is not None]
    opens = [o for o in quote["open"] if o is not None]
    dquote = daily["indicators"]["quote"][0]
    dcloses = [c for c in dquote["close"] if c is not None]

    price = meta["regularMarketPrice"]
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    high = meta["regularMarketDayHigh"]
    low = meta["regularMarketDayLow"]
    volume = meta.get("regularMarketVolume")
    mtime = meta.get("regularMarketTime")

    if not (price and prev and high and low) or price <= 0 or prev <= 0:
        raise ValueError(f"{asset['key']}: bad meta values")
    if high < low:
        raise ValueError(f"{asset['key']}: high < low")
    if not opens:
        raise ValueError(f"{asset['key']}: no intraday opens")
    if len(closes) < 20:
        raise ValueError(f"{asset['key']}: too few intraday points")
    if len(dcloses) < 6:
        raise ValueError(f"{asset['key']}: too few daily candles")

    return {
        "price": float(price),
        "prev": float(prev),
        "open": float(opens[0]),
        "high": float(high),
        "low": float(low),
        "volume": volume,
        "mtime": mtime,
        "closes": closes,
        "day_pct": price / prev - 1.0,
        "five_pct": price / float(dcloses[-6]) - 1.0,
    }


# --------------------------------------------------------------------------
# Insight generation -- deterministic, figures only from the fetched data.
# --------------------------------------------------------------------------
def pos_phrase(pos):
    if pos >= 0.95:
        return "holding at the day high"
    if pos <= 0.05:
        return "holding at the day low"
    if pos >= 0.65:
        return "in the upper part of the range"
    if pos <= 0.25:
        return "in the lower quarter of the range"
    if pos < 0.50:
        return "in the lower half of the range"
    if pos > 0.50:
        return "in the upper half of the range"
    return "mid-range"


def today_text(a, d):
    dollar = a["dollar"]
    parts = []
    direction = "Up" if d["day_pct"] >= 0 else "Down"
    parts.append(f"{direction} <b>{fmt_pct(d['day_pct'])}</b> on the day, "
                 f"{pos_phrase(d['pos'])}.")
    if d["day_pct"] > 0 and d["pos"] < 0.50:
        parts.append(f"It faded from the {fmt_price(d['high'], dollar)} high.")
    elif d["day_pct"] < 0 and d["pos"] > 0.50:
        parts.append(f"It bounced off the {fmt_price(d['low'], dollar)} low.")
    gap = d["open"] / d["prev"] - 1.0
    if abs(gap) >= 0.002:
        where = "above" if gap > 0 else "below"
        parts.append(f"Opened {where} prev close "
                     f"({fmt_price(d['open'], dollar)} vs "
                     f"{fmt_price(d['prev'], dollar)}).")
    parts.append(f"Five sessions: <b>{fmt_pct(d['five_pct'])}</b>.")
    if d["day_pct"] * d["five_pct"] < 0 and abs(d["five_pct"]) >= 0.001:
        parts.append("Today runs against that trend.")
    return " ".join(parts)


def read_text(a, d, top_key):
    five1 = fmt_pct(d["five_pct"], digits=1)
    pos = d["pos"]
    if a["key"] == top_key and d["day_pct"] > 0 and pos < 0.40:
        return f"Top mover, faded hard; {five1} in 5 sessions."
    if a["key"] == top_key and d["day_pct"] < 0 and pos > 0.60:
        return f"Top mover, bounced hard; {five1} in 5 sessions."
    if pos >= 0.95:
        head = "Pinned at the day high"
    elif pos >= 0.70:
        head = "Near the day high"
    elif pos <= 0.05:
        head = "Pinned at the day low"
    elif pos <= 0.30:
        head = "Near the day low"
    elif d["day_pct"] > 0 and pos < 0.50:
        head = "Mid-range after the fade"
    elif d["day_pct"] < 0 and pos > 0.50:
        head = "Mid-range after the bounce"
    else:
        head = "Mid-range"
    return f"{head}; {five1} over 5 sessions."


def watch_text(a, d):
    dollar = a["dollar"]
    if d["day_pct"] > 0 and d["pos"] < 0.50:
        return (f"Watch whether it holds above prev close "
                f"{fmt_price(d['prev'], dollar)} &mdash; day high "
                f"{fmt_price(d['high'], dollar)} is the level overhead.")
    if d["day_pct"] < 0 and d["pos"] > 0.50:
        return (f"Watch whether it stays below prev close "
                f"{fmt_price(d['prev'], dollar)} &mdash; day low "
                f"{fmt_price(d['low'], dollar)} is the level underneath.")
    return (f"Day high {fmt_price(d['high'], dollar)} is the level overhead; "
            f"prev close {fmt_price(d['prev'], dollar)} is the line underneath.")


def spark_svg(closes, up):
    color = "#3ddc74" if up else "#ff5a5a"
    lo, hi = min(closes), max(closes)
    span = (hi - lo) or 1.0
    n = len(closes)
    pts = []
    for i, v in enumerate(closes):
        x = 3.0 + i * (98.0 / (n - 1))
        y = 3.0 + (hi - v) / span * 30.0
        pts.append(f"{x:.1f},{y:.1f}")
    joined = " ".join(pts)
    return (f'<svg class="spark" viewBox="0 0 104 36" '
            f'preserveAspectRatio="none" aria-hidden="true">'
            f'<polygon points="3,33 {joined} 101,33" fill="{color}" '
            f'opacity="0.13"/>'
            f'<polyline points="{joined}" fill="none" stroke="{color}" '
            f'stroke-width="1.6" stroke-linejoin="round" '
            f'stroke-linecap="round"/></svg>')


ROW = """<div class="row" data-group="{group}" tabindex="0" role="button" aria-expanded="false">
  <div class="r-main">
    <div class="sym"><div class="sym-t">{sym}</div><div class="sym-n">{name}</div></div>
    <div class="sparkw">{spark}</div>
    <div class="px">
      <div class="px-p">{price}</div>
      <div class="px-s"><span class="pill {cls}">{arrow} {day_abs}%</span><span class="vol">Vol {vol_short}</span></div>
    </div>
  </div>
  <div class="read"><span class="tick {cls}"></span><span>{read}</span></div>
  <div class="range"><span class="r-lab">{low}</span><span class="r-track"><span class="r-dot" style="left:{pos:.1f}%"></span></span><span class="r-lab r-hi">{high}</span></div>
  <div class="detail"><div class="d-in">
    <div class="d-grid">
      <div><span>Open</span><b>{open}</b></div>
      <div><span>Prev Close</span><b>{prev}</b></div>
      <div><span>Day Low</span><b>{low}</b></div>
      <div><span>Day High</span><b>{high}</b></div>
      <div><span>5-Day</span><b class="{cls5}">{five}</b></div>
      <div><span>Volume</span><b>{vol_full}</b></div>
    </div>
    <div class="insight">
      <div class="ins-lab">Insight</div>
      <p><span class="ik">Today</span>{today}</p>
      <p><span class="ik">Context</span>{context}</p>
      <p><span class="ik">Watch</span>{watch}</p>
      <div class="ins-note">Snapshot read &mdash; context only, not a trade signal.</div>
    </div>
  </div></div>
</div>"""


def render_row(a, d, top_key):
    dollar = a["dollar"]
    up = d["day_pct"] >= 0
    cls = "up" if up else "dn"
    cls5 = "up" if d["five_pct"] >= 0 else "dn"
    vol_short = fmt_vol_short(d["volume"])
    vol_html = vol_short if vol_short is not None else "&mdash;"
    return ROW.format(
        group=a["group"], sym=a["sym"], name=a["name"],
        spark=spark_svg(d["closes"], up),
        price=fmt_price(d["price"], dollar),
        cls=cls, arrow="\u25b2" if up else "\u25bc",
        day_abs=f"{abs(d['day_pct']) * 100:.2f}",
        vol_short=vol_html,
        read=read_text(a, d, top_key),
        low=fmt_price(d["low"], dollar), high=fmt_price(d["high"], dollar),
        pos=d["pos"] * 100.0,
        open=fmt_price(d["open"], dollar), prev=fmt_price(d["prev"], dollar),
        cls5=cls5, five=fmt_pct(d["five_pct"]),
        vol_full=fmt_vol_full(d["volume"]),
        today=today_text(a, d), context=a["context"],
        watch=watch_text(a, d),
    )


DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def make_stamp(mtimes):
    ts = max(t for t in mtimes if t)
    dt = datetime.fromtimestamp(ts, ET)
    hour = dt.hour % 12 or 12
    ampm = "AM" if dt.hour < 12 else "PM"
    return (f"{hour}:{dt.minute:02d} {ampm} ET \u00b7 "
            f"{DAYS[dt.weekday()]}, {MONTHS[dt.month - 1]} {dt.day}, {dt.year}")


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "watchlist.html")

    data = {}
    for asset in ASSETS:  # fetch everything before writing anything
        data[asset["key"]] = fetch_asset(asset)
        d = data[asset["key"]]
        rng = d["high"] - d["low"]
        d["pos"] = (d["price"] - d["low"]) / rng if rng > 0 else 0.5

    top_key = max(ASSETS, key=lambda a: abs(data[a["key"]]["day_pct"]))["key"]
    futures = [render_row(a, data[a["key"]], top_key)
               for a in ASSETS if a["group"] == "futures"]
    options = [render_row(a, data[a["key"]], top_key)
               for a in ASSETS if a["group"] == "options"]
    stamp = make_stamp([data[a["key"]]["mtime"] for a in ASSETS])

    html = (TEMPLATE
            .replace("@@STAMP@@", stamp)
            .replace("@@FUTURES_ROWS@@", "\n".join(futures))
            .replace("@@OPTIONS_ROWS@@", "\n".join(options)))

    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(html)
    os.replace(tmp, out_path)
    print(f"watchlist.html regenerated -- quotes as of {stamp}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"refresh FAILED, snapshot left untouched: {exc}",
              file=sys.stderr)
        sys.exit(1)
