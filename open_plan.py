"""خطة الافتتاح: تنبيهات NVDA وZEC وQNT على شموع 15 دقيقة مكتملة (شراء فقط، بدون تنفيذ).
أساسي: اختراق أول شمعة، ثم CRT. ثانوي: سحب قاع أمس، واختراق قمة أمس، والراية، والنموذجان المحفوظان
(سحب السيولة + FVG، وأول كسر فخ). الباقي أدوات تأكيد تُكتب مع التنبيه. ومع كل تنبيه رسم.
كل شرط يتكرر: إذا انتهت فرصته (وقف أو هدف) وتحقق من جديد، يُرسل مرة ثانية. العملات تُراقب 24 ساعة."""
import datetime as dt, json, time, urllib.request
from zoneinfo import ZoneInfo

NY, UTC, RIYADH = ZoneInfo("America/New_York"), dt.timezone.utc, ZoneInfo("Asia/Riyadh")
STOCK, COINS, MARKET = "NVDA", {"ZEC": "ZEC-USD", "QNT": "QNT-USD"}, "SPUS"
Q = 900                  # 15 دقيقة
SETTLE = 10              # ثوانٍ ننتظرها بعد إقفال الشمعة
MAX_AGE = 60 * 60        # لا نرسل شرطًا أقدم من ساعة
DAY_LIMIT = 2.0          # حد خسارة اليوم %
NAMES = {"orb": "اختراق أول شمعة (أساسي)", "crt": "CRT (أساسي)", "fvg": "سحب السيولة + FVG (نموذجك الثاني)",
         "trap": "أول كسر فخ (نموذجك الأول)", "flag": "اختراق راية (ثانوي)",
         "sweep": "سحب قاع أمس (ثانوي)", "pdh": "اختراق قمة أمس (ثانوي)"}

# الشمعة: (وقت البداية، فتح، أعلى، أدنى، إغلاق، حجم)

def at(now, h, m):
    return dt.datetime.fromtimestamp(now, NY).replace(hour=h, minute=m, second=0, microsecond=0).timestamp()

def regular(t):
    x = dt.datetime.fromtimestamp(t, NY)
    return 570 <= x.hour * 60 + x.minute < 960

def ended(bars, i, stop):
    """رقم الشمعة التي أنهت فرصة دخلت عند إقفال الشمعة i (وقف أو هدف)، أو None إذا ما زالت قائمة"""
    target = bars[i][4] + 2 * (bars[i][4] - stop)
    return next((j for j in range(i + 1, len(bars)) if bars[j][3] <= stop or bars[j][2] >= target), None)

def back_inside(bars, low, high=None):
    """نزل تحت القاع ثم أقفل فوقه، والوقف عند أدنى ذيل. يتكرر بعد انتهاء الفرصة السابقة"""
    out, i, wick, swept = [], 0, float("inf"), False
    while i < len(bars):
        b = bars[i]
        wick, swept = min(wick, b[3]), swept or b[3] < low
        if swept and b[4] > low:
            if not high or b[4] <= high:
                out.append((b, wick))
                i = ended(bars, i, wick)
                if i is None:
                    break
                wick, swept = float("inf"), False
                if bars[i][4] > low:             # أقفل فوق القاع: ننتظر سحبًا جديدًا
                    i += 1
                continue
            wick, swept = float("inf"), False
        i += 1
    return out

def breaks(bars, level, before, first_stop=None):
    """إقفال فوق المستوى بعد إقفال تحته. يتكرر بعد انتهاء الفرصة السابقة ورجوع السعر تحت المستوى"""
    out, i, prev, wick = [], 0, before, before[3]
    while i < len(bars):
        b = bars[i]
        if b[4] > level and prev[4] <= level:
            stop = first_stop if first_stop is not None and not out else min(wick, b[3])
            out.append((b, stop))
            i = ended(bars, i, stop)
            if i is None:
                break
            prev, wick = bars[i], bars[i][3]
        else:
            # الوقف للتكرار: أدنى سعر منذ رجوع السعر تحت المستوى
            wick = b[3] if b[4] > level or prev[4] > level or not out else min(wick, b[3])
            prev = b
        i += 1
    return out

def fvg_returns(bars):
    """النموذج الثاني: هبوط بقمم أدنى، سحب قاع سابق، إقفال فوق آخر قمة صغيرة يترك FVG، ثم أول رجوع للفجوة.
    الوقف تحت ذيل السحب"""
    n, out, used = len(bars), [], set()
    tops = [i for i in range(2, n - 2) if bars[i][2] == max(x[2] for x in bars[i-2:i+3])]
    lows = [i for i in range(2, n - 2) if bars[i][3] == min(x[3] for x in bars[i-2:i+3])]
    for s in range(5, n):
        t, l = [i for i in tops if i + 2 < s][-2:], [i for i in lows if i + 2 < s][-1:]
        if len(t) < 2 or not l or s - t[0] > 48 or bars[t[1]][2] >= bars[t[0]][2]:
            continue
        low, wick = bars[l[0]][3], bars[s][3]
        if not (wick < low < bars[s][4]):
            continue
        k = next((i for i in range(s, min(n, s + 13)) if bars[i][3] < wick or bars[i][4] > bars[t[1]][2]), None)
        if k is None or bars[k][3] < wick or k in used:
            continue
        # الفجوة بين قمة الشمعة g-2 وقاع الشمعة g
        g = next((i for i in range(min(n - 1, k + 1), s + 1, -1) 
                  if bars[i][3] - bars[i-2][2] >= .1 * atr_at(bars, i)), None)
        if g is None:
            continue
        bottom, top = bars[g-2][2], bars[g][3]
        for i in range(max(g, k) + 1, min(n, k + 25)):
            if bars[i][3] <= wick or bars[i][4] <= bottom:
                break
            if bars[i][3] <= top:
                out.append((bars[i], wick, None, [
                    ("zone", bars[g-2][0], bottom, top, "فجوة FVG"), ("dot", bars[s][0], wick, "سحب السيولة"),
                    ("line", bars[t[1]][0], bars[t[1]][2], bars[k][0], bars[t[1]][2], "كسر القمة")]))
                used.add(k)
                break
    return out

def atr_at(bars, i, n=20):
    r = [max(b[2], a[4]) - min(b[3], a[4]) for a, b in zip(bars[max(0, i-n):i], bars[max(0, i-n)+1:i+1])]
    return sum(r) / len(r) if r else 0

def flags(bars):
    """الراية: صعود قوي (8 شموع)، ثم 4 شموع ضيقة، ثم إقفال فوق حدها العلوي. الوقف تحت قاعها"""
    out = []
    for i in range(24, len(bars)):
        box, pole = bars[i-4:i], bars[i-12:i-4]
        top, low, atr = max(b[2] for b in box), min(b[3] for b in box), atr_at(bars, i - 5)
        start = min(range(8), key=lambda k: pole[k][3])
        rise = max(b[2] for b in pole[start:]) - pole[start][3]
        if bars[i][4] > top and rise >= 3 * atr > 0 and top - low <= min(1.5 * atr, rise * .5) \
                and low >= pole[start][3] + rise * .5:
            out.append((bars[i], low, None, [("zone", box[0][0], low, top, "الراية"),
                        ("line", pole[start][0], pole[start][3], box[0][0], top, "الصعود")]))
    return out

def traps(bars):
    """النموذج الأول: كسر هيكل، أوردر بلوك كبير، كسر أول (فخ)، إقفال تحت قاعه، كسر ثانٍ، ثم رجوع للأوردر بلوك الجديد.
    الوقف تحت الأوردر بلوك الكبير، والهدف القمة بعد كسر الهيكل، ولا ندخل إذا كان أقل من ضعفي الوقف"""
    n, out, seen = len(bars), [], set()
    pivot = lambda i, k: bars[i][2] == max(x[2] for x in bars[i-k:i+k+1])
    major = [i for i in range(5, n - 5) if pivot(i, 5)]
    minor = [i for i in range(2, n - 2) if pivot(i, 2)]
    red = lambda a, b: next((i for i in range(b, a - 1, -1) if bars[i][4] < bars[i][1]), None)
    for m in major:
        a = next((i for i in range(m + 6, min(n, m + 60)) if bars[i][4] > bars[m][2]), None)
        if a is None:
            continue
        base = min(range(m, a), key=lambda i: bars[i][3])
        ob = red(max(0, base - 3), base)
        if ob is None:
            continue
        big = (min(bars[ob][3], bars[base][3]), bars[ob][2])
        e = next((i for i in range(a + 1, min(n, a + 80)) if bars[i][3] <= big[1]), None)     # دخل الأوردر بلوك الكبير
        if e is None:
            continue
        peak = max(range(a, e + 1), key=lambda i: bars[i][2])
        # الفخ: إقفال فوق آخر قمة صغيرة أثناء الهبوط
        t = top = None
        for i in range(e + 1, min(n, e + 40)):
            if bars[i][4] < big[0]:
                break
            h = [j for j in minor if peak < j and j + 2 < i]
            if h and bars[i][4] > bars[h[-1]][2]:
                t, top = i, h[-1]
                break
        if t is None:
            continue
        floor = min(b[3] for b in bars[e:t+1])
        s = next((i for i in range(t + 1, min(n, t + 40)) if bars[i][4] < floor), None)        # إقفال تحت قاع الكسر الأول
        if s is None or any(b[4] < big[0] for b in bars[t:s+1]):
            continue
        c = ref = None
        for i in range(s + 1, min(n, s + 40)):
            if bars[i][4] < big[0]:
                break
            h = [j for j in minor if t <= j and j + 2 < i]
            ref = bars[h[-1]][2] if h else max(b[2] for b in bars[s-2:s+1])
            if bars[i][4] > ref:
                c = i
                break
        if c is None:
            continue
        nb = red(s, c - 1)
        if nb is None:
            continue
        for i in range(c + 1, min(n, c + 25)):
            b = bars[i]
            if b[3] <= big[0] or b[4] <= bars[nb][3]:
                break
            if b[3] <= bars[nb][2]:
                goal = bars[peak][2]
                if goal - b[4] >= 2 * (b[4] - big[0]) and b[0] not in seen:
                    seen.add(b[0])
                    out.append((b, big[0], goal, [
                        ("old", bars[ob][0], *big, "أوردر بلوك كبير"), ("zone", bars[nb][0], bars[nb][3], bars[nb][2], "أوردر بلوك جديد"),
                        ("line", bars[peak][0], bars[peak][2], bars[top][0], bars[top][2], "خط السيولة"),
                        ("dot", bars[t][0], floor, "الفخ")]))
                break
    return out

def tools(bars, s):
    """أدوات التأكيد الموجودة مع الصفقة. تُكتب فقط، ولا ندخل بسببها وحدها"""
    bars = [b for b in bars if b[0] + Q <= s["time"]][-60:]
    if len(bars) < 25:
        return []
    last, atr, out = bars[-1], atr_at(bars, len(bars) - 1), []
    lo = min(range(len(bars) - 24, len(bars)), key=lambda i: bars[i][3])
    hi = max(range(lo, len(bars)), key=lambda i: bars[i][2])
    size = bars[hi][2] - bars[lo][3]
    back = min((b[3] for b in bars[hi+1:]), default=None)
    ob = next((i for i in range(lo, max(0, lo - 4), -1) if bars[i][4] < bars[i][1]), None)
    if ob is not None and hi > lo and back is not None and bars[ob][3] <= back <= bars[ob][2]:
        out.append("أوردر بلوك")
    if s.get("level") and any(a[4] > s["level"] for a in bars[-9:-2]) \
            and any(abs(b[3] - s["level"]) <= .25 * atr for b in bars[-3:]):
        out.append("إعادة اختبار")
    if back is not None and size >= 2 * atr and .5 <= (bars[hi][2] - back) / size <= .618:
        out.append("فيبوناتشي 50–61.8%")
    small = [i for i in range(len(bars) - 14, len(bars) - 3) if bars[i][3] == min(x[3] for x in bars[i-2:i+3])]
    if small and min(b[3] for b in bars[-3:]) < bars[small[-1]][3] < last[4]:
        out.append("استدراج IDM")
    vol = [b[5] or 0 for b in bars[-21:-1]]
    if sum(vol) and (last[5] or 0) >= 1.5 * sum(vol) / len(vol):
        out.append("حجم أعلى من المعتاد")
    return out

def signals(bars, now, crypto):
    """كل الشروط المتحققة اليوم من الشموع المكتملة فقط"""
    bars = [b for b in bars if b[0] + Q <= now and (crypto or regular(b[0]))]
    if not bars:
        return []
    start, out = at(now, 9, 30), []

    def add(kind, hits, marks=(), level=None):
        for n, (b, stop, *more) in enumerate(hits, 1):
            goal = more[0] if more and more[0] else b[4] + 2 * (b[4] - stop)
            if b[4] > stop:
                out.append({"kind": kind, "key": f"{kind}-{int(b[0] + Q)}", "n": n, "time": b[0] + Q, "entry": b[4],
                            "stop": stop, "target": goal, "level": level,
                            "marks": list(more[1] if more else marks)})

    day = [b for b in bars if b[0] >= start]
    if day and day[0][0] == start:
        add("orb", breaks(day[1:], day[0][2], day[0], day[0][3]),
            [("zone", day[0][0], day[0][3], day[0][2], "أول شمعة")], day[0][2])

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
            cur, prev = [b for b in day if b[0] >= half], [b for b in day if b[0] < half]
        else:
            cur, prev = day, yday[-10:]
    if prev and cur:
        low, high = min(b[3] for b in prev), max(b[2] for b in prev)
        add("crt", back_inside(cur, low, high), [("old", prev[0][0], low, high, "نطاق الفترة السابقة")], low)
    add("fvg", [h for h in fvg_returns(bars[-120:]) if crypto or h[0][0] >= start])
    add("trap", [h for h in traps(bars[-250:]) if crypto or h[0][0] >= start])
    if yday and today:
        low, high = min(b[3] for b in yday), max(b[2] for b in yday)
        add("sweep", back_inside(today, low), [("line", today[0][0], low, None, low, "قاع أمس")], low)
        add("pdh", breaks(today, high, yday[-1]), [("line", today[0][0], high, None, high, "قمة أمس")], high)
    add("flag", [h for h in flags(bars[-120:]) if crypto or h[0][0] >= start])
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

def alert_text(sym, s, also, price, falling, extra, lost, at_risk=0, full=False):
    risk = s["entry"] - s["stop"]
    part = 0.5 if sym in COINS else 1.0
    qty = min(1000 * part / 100 / risk, 1000 / s["entry"])
    head = "⛔ تحقق الشرط، لكن لا تدخل: SPUS يكسر لأسفل" if falling else \
        "🔥 دخول مكتمل: أكثر من استراتيجية ومعها أدوات تأكيد" if full else "🚨 تحقق الشرط (استراتيجية واحدة أو تأكيد ناقص)"
    lines = [head, "", label(sym), f"🧠 الأداة: {NAMES[s['kind']]}"]
    if s.get("n", 1) > 1:
        lines.append(f"🔁 فرصة رقم {s['n']} لنفس الشرط، بعد انتهاء السابقة")
    if also:
        lines.append("➕ تحقق معه: " + "، ".join(NAMES[k] for k in also))
    lines += ["", f"✅ الدخول: {num(s['entry'])}$", f"🛑 الوقف: {num(s['stop'])}$ ({-risk / s['entry'] * 100:.2f}%)",
              f"🎯 الهدف: {num(s['target'])}$ ({(s['target'] - s['entry']) / risk:.1f} ضعف الوقف)", f"💵 السعر الآن: {num(price)}$",
              f"❌ تُلغى إذا وصل {num(s['stop'])}$ أو تجاوز {num(s['entry'] + risk)}$ قبل دخولك", "",
              f"📦 الكمية لكل 1,000$ من رأس مالك: {qty:.4g} (مخاطرة {part:g}%)",
              f"🕒 أقفلت الشمعة {clock(s['time'])} (الرياض)"]
    if extra:
        lines.append("🔎 أدوات التأكيد: " + "، ".join(extra))
    if falling is None and sym == STOCK:
        lines.append("⚠️ اتجاه SPUS غير متوفر الآن، راجعه بنفسك")
    if risk / s["entry"] < 0.002:
        lines.append("⚠️ الوقف قريب جدًا، والعمولة قد تأكل الصفقة")
    if lost >= DAY_LIMIT:
        lines.append(f"⛔ خسارة اليوم وصلت {lost:g}%، والخطة تقول نتوقف")
    if at_risk + part > DAY_LIMIT:
        lines.append(f"⚠️ مع الصفقات المفتوحة تصير المخاطرة {at_risk + part:g}%، وحد خطتك {DAY_LIMIT:g}%")
    return "\n".join(lines + ["", "🧪 تجريبي: فحص لشروطك وليس توصية. تأكد من السعر على منصتك"])

# ---------- التشغيل ----------

def step(state, api, send, save, extras, now=None, fetch=None, syms=None, photo=None):
    """يُستدعى في كل دورة من البوت. syms: العملات فقط خارج وقت الأسهم"""
    now = now or time.time()
    day = str(dt.datetime.fromtimestamp(now, NY).date())
    st = state.setdefault("plan15", {})
    if st.get("date") != day:
        keep = {k: t for k, t in st.get("open", {}).items() if t["sym"] in COINS}   # العملات تكمل لليوم التالي
        sent = st.get("sent", [])[-200:]
        st.clear()
        st.update(date=day, sent=sent, open=keep, lost=0, levels=False)
    fetch = fetch or (lambda s: coin_bars(COINS[s]) if s in COINS else stock_bars(api, s, now))
    data = {s: fetch(s) for s in (syms or (STOCK, *COINS))}

    def post(text, sym, t, title, reply=None):
        """تنبيه مع رسم. إذا فشل الرسم نرسل النص وحده"""
        if photo:
            try:
                bars = data[sym] or []
                mid = photo(text, reply, f"{sym}: {title}", bars, entry=t["entry"], stop=t["stop"], target=t["target"],
                            since=t["time"] - Q, marks=[tuple(m) for m in t.get("marks", [])])
                if mid:
                    return mid
            except Exception as e:
                print("خطأ رسم:", type(e).__name__, e)
        return send(text, reply)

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
        price, over = bars[-1][4], sym not in COINS and now >= end
        for key, t in list(st["open"].items()):
            if t["sym"] != sym:
                continue
            res = outcome(t, bars)
            if not res and over:
                res = "end"
            if not res:
                continue
            r = (price - t["entry"]) / (t["entry"] - t["stop"])
            text = {"stop": "🔴 ضرب الوقف (-1R)", "target": f"🏆 وصل الهدف (+{(t['target'] - t['entry']) / (t['entry'] - t['stop']):.1f}R)",
                    "end": f"⏰ انتهت متابعة اليوم، والنتيجة الآن {r:+.1f}R. لا يوجد تنبيه وقف أو هدف بعد الآن"}[res]
            title = {"stop": "ضرب الوقف", "target": "وصل الهدف", "end": "نهاية المتابعة"}[res]
            if post(f"{text}\n\n{label(sym)}\n🧠 {NAMES[t['kind']]}\nالدخول {num(t['entry'])}$ | الآن {num(price)}$", sym, t, title, t["msg"]):
                if res == "stop":
                    st["lost"] += 0.5 if sym in COINS else 1.0
                del st["open"][key]
                save(state)
        if over:
            continue

        every = signals(bars, done, sym in COINS)
        new = [s for s in every if f"{sym}-{s['key']}" not in st["sent"]]
        good = [s for s in new if now - s["time"] <= MAX_AGE and not outcome(s, bars)
                and s["stop"] < price <= s["entry"] + (s["entry"] - s["stop"])]
        if good:
            s = good[0]
            falling = market_falling(fetch(MARKET), done) if sym == STOCK else False
            closed = [b for b in bars if b[0] + Q <= done]
            found = tools(closed, s)
            extra = list(dict.fromkeys(found + extras(closed, price)))
            at_risk = sum(0.5 if t["sym"] in COINS else 1.0 for t in st["open"].values())
            # استراتيجيات أخرى تحققت خلال ساعتين وما ضربت وقفها
            also = list(dict.fromkeys(x["kind"] for x in every if x["kind"] != s["kind"]
                                      and now - x["time"] <= 7200 and outcome(x, bars) != "stop"))
            text = alert_text(sym, s, also, price, falling, extra, st["lost"], at_risk,
                              bool(also) and len(found) >= 2)
            mid = post(text, sym, s, NAMES[s["kind"]].split(" (")[0])
            if not mid:
                continue                            # فشل الإرسال: نحاول في الدورة التالية
            if not falling:
                st["open"][f"{sym}-{s['key']}"] = {**s, "sym": sym, "msg": mid}
        if new:
            st["sent"] += [f"{sym}-{s['key']}" for s in new]
            save(state)
