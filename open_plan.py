"""خطة الافتتاح: تنبيهات NVDA وZEC وQNT على شموع 15 دقيقة مكتملة (شراء فقط، بدون تنفيذ).
أساسي: اختراق أول شمعة، ثم CRT. ثانوي: سحب قاع أمس، واختراق قمة أمس."""
import datetime as dt, json, time, urllib.request
from zoneinfo import ZoneInfo

NY, UTC, RIYADH = ZoneInfo("America/New_York"), dt.timezone.utc, ZoneInfo("Asia/Riyadh")
STOCK, COINS, MARKET = "NVDA", {"ZEC": "ZEC-USD", "QNT": "QNT-USD"}, "SPUS"
Q = 900                  # 15 دقيقة
SETTLE = 10              # ثوانٍ ننتظرها بعد إقفال الشمعة
MAX_AGE = 60 * 60        # لا نرسل شرطًا أقدم من ساعة
DAY_LIMIT = 2.0          # حد خسارة اليوم %
NAMES = {"orb": "اختراق أول شمعة (أساسي)", "crt": "CRT (أساسي)",
         "sweep": "سحب قاع أمس (ثانوي)", "pdh": "اختراق قمة أمس (ثانوي)"}

# الشمعة: (وقت البداية، فتح، أعلى، أدنى، إغلاق، حجم)

def at(now, h, m):
    return dt.datetime.fromtimestamp(now, NY).replace(hour=h, minute=m, second=0, microsecond=0).timestamp()

def regular(t):
    x = dt.datetime.fromtimestamp(t, NY)
    return 570 <= x.hour * 60 + x.minute < 960

def back_inside(bars, low, high=None):
    """نزل تحت القاع ثم أقفل فوقه. الوقف عند أدنى ذيل"""
    wick, swept = float("inf"), False
    for b in bars:
        wick = min(wick, b[3])
        swept = swept or b[3] < low
        if swept and b[4] > low:
            return None if high and b[4] > high else (b, wick)
    return None

def signals(bars, now, crypto):
    """كل الشروط المتحققة اليوم من الشموع المكتملة فقط"""
    bars = [b for b in bars if b[0] + Q <= now and (crypto or regular(b[0]))]
    if not bars:
        return []
    start, out = at(now, 9, 30), []

    def add(kind, b, stop, key=""):
        if b[4] > stop:
            out.append({"kind": kind, "key": kind + key, "time": b[0] + Q, "entry": b[4],
                        "stop": stop, "target": b[4] + 2 * (b[4] - stop)})

    day = [b for b in bars if b[0] >= start]
    if day and day[0][0] == start:
        hit = next((b for b in day[1:] if b[4] > day[0][2]), None)
        if hit:
            add("orb", hit, day[0][3])

    if crypto:
        block = bars[-1][0] // 14400 * 14400
        cur, prev = [b for b in bars if b[0] >= block], [b for b in bars if block - 14400 <= b[0] < block]
        midnight = now // 86400 * 86400
        today, yday = [b for b in bars if b[0] >= midnight], [b for b in bars if midnight - 86400 <= b[0] < midnight]
    else:
        today, old, half = day, [b for b in bars if b[0] < start], at(now, 13, 30)
        last = dt.datetime.fromtimestamp(old[-1][0], NY).date() if old else None
        yday = [b for b in old if dt.datetime.fromtimestamp(b[0], NY).date() == last]
        if day and day[-1][0] >= half:
            block, cur, prev = half, [b for b in day if b[0] >= half], [b for b in day if b[0] < half]
        else:
            block, cur, prev = start, day, yday[-10:]
    if prev and cur:
        hit = back_inside(cur, min(b[3] for b in prev), max(b[2] for b in prev))
        if hit:
            add("crt", *hit, f"-{int(block)}")
    if yday and today:
        hit = back_inside(today, min(b[3] for b in yday))
        if hit:
            add("sweep", *hit)
        top, before = max(b[2] for b in yday), yday[-1]
        for b in today:
            if b[4] > top:
                if before[4] <= top:
                    add("pdh", b, min(b[3], before[3]))
                break
            before = b
    return out

def outcome(t, bars):
    """stop أو target من الشموع التالية للدخول. إذا اجتمعا في شمعة نحسبه وقفًا"""
    for b in bars:
        if b[0] >= t["time"]:
            if b[3] <= t["stop"]:
                return "stop"
            if b[2] >= t["target"]:
                return "target"
    return None

def market_falling(bars, now):
    """آخر شمعة مكتملة في SPUS صنعت قاعًا جديدًا لليوم. None إذا لا توجد بيانات حديثة"""
    day = [b for b in bars if b[0] >= at(now, 9, 30) and b[0] + Q <= now and regular(b[0])]
    if len(day) < 2 or now - day[-1][0] > 3 * Q:
        return None
    return day[-1][3] < min(b[3] for b in day[:-1]) and day[-1][4] < day[-1][1]

# ---------- البيانات ----------

def stock_bars(api, sym, now):
    """كل البورصات لما مضى عليه 16 دقيقة، وIEX المباشر للأحدث"""
    iso = lambda x: dt.datetime.fromtimestamp(x, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    out, cut = {}, now - 16 * 60
    for feed, a, b in (("iex", now - 86400, now), ("sip", now - 6 * 86400, cut)):
        d = api("v2/stocks/bars", symbols=sym, timeframe="15Min", feed=feed, limit=1000,
                adjustment="split", start=iso(a), end=iso(b))
        for x in (d.get("bars") or {}).get(sym, []):
            t = dt.datetime.fromisoformat(x["t"].replace("Z", "+00:00")).timestamp()
            if feed == "iex" or t + Q <= cut:       # شمعة SIP الناقصة لا تُستخدم
                out[t] = (t, x["o"], x["h"], x["l"], x["c"], x["v"])
    return [out[t] for t in sorted(out)]

def coin_bars(pair):
    url = f"https://api.exchange.coinbase.com/products/{pair}/candles?granularity={Q}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "sniper-bot"}), timeout=20) as r:
            return sorted((float(t), o, h, l, c, v) for t, l, h, o, c, v in json.load(r))
    except Exception as e:
        print("خطأ بيانات:", pair, getattr(e, "code", type(e).__name__))
        return []

# ---------- الرسائل ----------

def num(x):
    return f"{x:,.2f}" if x >= 10 else f"{x:.4f}"

def clock(t):
    return dt.datetime.fromtimestamp(t, RIYADH).strftime("%H:%M")

def label(sym):
    return f"🪙 عملة رقمية: {sym}" if sym in COINS else f"📈 سهم: 🇺🇸 ${sym}"

def alert_text(sym, s, also, price, falling, extra, lost):
    risk = s["entry"] - s["stop"]
    part = 0.5 if sym in COINS else 1.0
    qty = min(1000 * part / 100 / risk, 1000 / s["entry"])
    head = "⛔ تحقق الشرط، لكن لا تدخل: SPUS يكسر لأسفل" if falling else "🚨 تحقق الشرط"
    lines = [head, "", label(sym), f"🧠 الأداة: {NAMES[s['kind']]}"]
    if also:
        lines.append("➕ تحقق معه: " + "، ".join(NAMES[k] for k in also))
    lines += ["", f"✅ الدخول: {num(s['entry'])}$", f"🛑 الوقف: {num(s['stop'])}$ ({-risk / s['entry'] * 100:.2f}%)",
              f"🎯 الهدف: {num(s['target'])}$ (ضعفا الوقف)", f"💵 السعر الآن: {num(price)}$",
              f"❌ تُلغى إذا وصل {num(s['stop'])}$ أو تجاوز {num(s['entry'] + risk)}$ قبل دخولك", "",
              f"📦 الكمية لكل 1,000$ من رأس مالك: {qty:.4g} (مخاطرة {part:g}%)",
              f"🕒 أقفلت الشمعة {clock(s['time'])} (الرياض)"]
    if extra:
        lines.append("📝 للتسجيل فقط: " + "، ".join(extra))
    if falling is None and sym == STOCK:
        lines.append("⚠️ اتجاه SPUS غير متوفر الآن، راجعه بنفسك")
    if risk / s["entry"] < 0.002:
        lines.append("⚠️ الوقف قريب جدًا، والعمولة قد تأكل الصفقة")
    if lost >= DAY_LIMIT:
        lines.append(f"⛔ خسارة اليوم وصلت {lost:g}%، والخطة تقول نتوقف")
    return "\n".join(lines + ["", "🧪 تجريبي: فحص لشروطك وليس توصية. تأكد من السعر على منصتك"])

# ---------- التشغيل ----------

def step(state, api, send, save, extras, now=None, fetch=None, syms=None):
    """يُستدعى في كل دورة من البوت. syms: العملات فقط إذا كان سوق الأسهم مغلقًا"""
    now = now or time.time()
    day = str(dt.datetime.fromtimestamp(now, NY).date())
    st = state.setdefault("plan15", {})
    if st.get("date") != day:
        st.clear()
        st.update(date=day, sent=[], open={}, lost=0, levels=False)
    fetch = fetch or (lambda s: coin_bars(COINS[s]) if s in COINS else stock_bars(api, s, now))
    data = {s: fetch(s) for s in (syms or (STOCK, *COINS))}
    done, start, end = now - SETTLE, at(now, 9, 30), at(now, 15, 55)

    if not st["levels"] and start + Q + SETTLE <= now < start + 4 * Q:
        first = {s: next((b for b in v if b[0] == start), None) for s, v in data.items()}
        if all(first.values()) or now > start + Q + 180:
            rows = [f"{label(s)}\nالقمة {num(b[2])}$ | القاع {num(b[3])}$" if b else f"{label(s)}\nبيانات أول شمعة غير متوفرة"
                    for s, b in first.items()]
            if send("👀 راقب: أقفلت أول شمعة 15 دقيقة\n\n" + "\n\n".join(rows) +
                    "\n\nالشرط: إقفال شمعة 15 دقيقة فوق القمة. أرسل لك إذا تحقق."):
                st["levels"] = True
                save(state)

    for sym, bars in data.items():
        if not bars:
            continue
        price = bars[-1][4]
        for key, t in list(st["open"].items()):
            if t["sym"] != sym:
                continue
            res = outcome(t, bars)
            if not res and now >= end:
                res = "end"
            if not res:
                continue
            r = (price - t["entry"]) / (t["entry"] - t["stop"])
            text = {"stop": "🔴 ضرب الوقف (-1R)", "target": "🏆 وصل الهدف (+2R)",
                    "end": f"⏰ انتهت متابعة اليوم، والنتيجة الآن {r:+.1f}R. لا يوجد تنبيه وقف أو هدف بعد الآن"}[res]
            if send(f"{text}\n\n{label(sym)}\n🧠 {NAMES[t['kind']]}\nالدخول {num(t['entry'])}$ | الآن {num(price)}$", t["msg"]):
                if res == "stop":
                    st["lost"] += 0.5 if sym in COINS else 1.0
                del st["open"][key]
                save(state)
        if now >= end:
            continue

        new = [s for s in signals(bars, done, sym in COINS) if f"{sym}-{s['key']}" not in st["sent"]]
        good = [s for s in new if now - s["time"] <= MAX_AGE and not outcome(s, bars)
                and s["stop"] < price <= s["entry"] + (s["entry"] - s["stop"])]
        if good:
            s = good[0]
            falling = market_falling(fetch(MARKET), done) if sym == STOCK else False
            text = alert_text(sym, s, [x["kind"] for x in good[1:]], price, falling,
                              extras([b for b in bars if b[0] + Q <= done], price), st["lost"])
            mid = send(text)
            if not mid:
                continue                            # فشل الإرسال: نحاول في الدورة التالية
            if not falling:
                st["open"][f"{sym}-{s['key']}"] = {**s, "sym": sym, "msg": mid}
        if new:
            st["sent"] += [f"{sym}-{s['key']}" for s in new]
            save(state)
