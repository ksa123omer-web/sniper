import os, json, time, traceback, datetime as dt, urllib.request, urllib.parse
from zoneinfo import ZoneInfo
import open_plan

TOKEN = os.environ["TELEGRAM_TOKEN"].strip()
CHAT = os.environ["CHAT_ID"].strip()
HEAD = {"APCA-API-KEY-ID": os.environ["ALPACA_KEY"].strip(),
        "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET"].strip()}

# متى يهتم البوت بالسهم
MIN_PRICE, MAX_PRICE = 1.0, 10.0
MIN_DAY, MAX_DAY = 2, 40      # ارتفاع اليوم %
MIN_JUMP = 1                  # ارتفاع آخر 5 دقائق %
MIN_DOLLAR = 5000             # سيولة آخر 5 دقائق (IEX فقط) بالدولار
VOL_X = 2                     # كم ضعف عن معدل السهم نفسه
MAX_PLANS = 8                 # أقصى عدد خطط في اليوم
VALID_MIN = 180               # صلاحية الخطة بالدقائق
MAX_RUN = 330 * 60
STOP_ATR, MIN_RISK = 1.0, 0.015    # بعد الوقف عن الدعم، وأقل مسافة للوقف
LAST_PLAN, FLAT = 15 * 60, 15 * 60 + 55   # بتوقيت نيويورك
PAPER = "🧪 تجريبي: الاستراتيجية ما أثبتت ربحها"

NY = ZoneInfo("America/New_York")
UTC = dt.timezone.utc
RIYADH = ZoneInfo("Asia/Riyadh")
# أيام إجازة السوق الأمريكي 2027
HOLIDAYS = {"2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
            "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"}

def fmt(x):
    return f"{x:.4f}" if x < 1 else f"{x:.2f}"

def api(path, **q):
    url = f"https://data.alpaca.markets/{path}?{urllib.parse.urlencode(q)}"
    time.sleep(0.4)
    try:
        req = urllib.request.Request(url, headers=HEAD)
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except Exception as e:
        code = getattr(e, "code", type(e).__name__)
        print("خطأ بيانات:", path, code)
        return {"error": code}

def send(text, reply=None):
    """يرجع رقم الرسالة، أو None إذا فشل الإرسال"""
    q = {"chat_id": CHAT, "text": text, "disable_web_page_preview": "true"}
    if reply:
        q.update(reply_to_message_id=reply, allow_sending_without_reply="true")
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                                    urllib.parse.urlencode(q).encode(), timeout=20) as r:
            return json.load(r)["result"]["message_id"]
    except Exception as e:
        print("خطأ تيليجرام:", getattr(e, "code", type(e).__name__))
        return None

def photo(text, reply, title, bars, **k):
    """يرسل الرسم والنص تحته. إذا النص أطول من حد تيليجرام يُرسل النص ثم الرسم ردًا عليه"""
    import chart
    png = chart.draw(title, bars, **k)
    short = len(text.encode("utf-16-le")) // 2 <= 1000
    mid = None if short else send(text, reply)
    if not short and not mid:
        return None
    q = {"chat_id": CHAT, "caption": text if short else title}
    if mid or reply:
        q.update(reply_to_message_id=mid or reply, allow_sending_without_reply="true")
    edge = "----sniper" + os.urandom(8).hex()
    body = b"".join(f'--{edge}\r\nContent-Disposition: form-data; name="{a}"\r\n\r\n{b}\r\n'.encode() for a, b in q.items())
    body += (f'--{edge}\r\nContent-Disposition: form-data; name="photo"; filename="chart.png"\r\n'
             "Content-Type: image/png\r\n\r\n").encode() + png + f"\r\n--{edge}--\r\n".encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendPhoto", body,
                                 {"Content-Type": f"multipart/form-data; boundary={edge}"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return mid or json.load(r)["result"]["message_id"]
    except Exception as e:
        print("خطأ تيليجرام صورة:", getattr(e, "code", type(e).__name__))
        return mid

def plan_photo(text, sym, b, pl):
    """رسم خطة السهم على شموع 5 دقائق: منطقة الدخول، والاختراق البديل، والوقف، والهدف الأول"""
    day = dt.datetime.now(NY).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    keys = sorted({x[0] // 5 for x in b})
    bars = [(day + k * 300, *f, 0) for k, f in zip(keys, five(b))]
    a, c, t0 = pl["pull"], pl["break"], bars[max(0, len(bars) - 20)][0]
    return photo(text, None, f"{sym}: خطة الدخول", bars, entry=a["entry"], stop=a["stop"], target=a["targets"][0],
                 since=bars[-1][0], q=300, marks=[("zone", t0, a["low"], a["entry"], "منطقة الدخول"),
                                                  ("line", t0, c["entry"], None, c["entry"], "اختراق بديل")])

def symbols():
    out = []
    for line in open("symbols.txt", encoding="utf-8"):
        line = line.split("#")[0]
        out += [s.strip().upper() for s in line.replace(",", " ").split()]
    return list(dict.fromkeys(out))

def load():
    try:
        return json.load(open("state.json"))
    except (FileNotFoundError, ValueError):
        return {"open": {}, "sent": {}}

def save(state):
    json.dump(state, open("state.json", "w"), indent=1)

def when(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))

def snapshots(syms):
    if not syms:
        return {}
    d = api("v2/stocks/snapshots", symbols=",".join(syms), feed="iex")
    if "error" in d:
        if d["error"] in (400, 422) and len(syms) > 1:   # رمز خاطئ
            h = len(syms) // 2
            return {**snapshots(syms[:h]), **snapshots(syms[h:])}
        return {}
    return d.get("snapshots", d)

def quote(snap):
    try:
        t = snap["latestTrade"]
        if (dt.datetime.now(UTC) - when(t["t"])).total_seconds() > 600:
            return None
        day = snap["dailyBar"]
        today = dt.datetime.now(NY).date()
        if when(day["t"]).astimezone(NY).date() < today:
            prev = day["c"]
        else:
            prev = snap["prevDailyBar"]["c"]
        return t["p"], (t["p"] / prev - 1) * 100
    except (KeyError, TypeError, ZeroDivisionError):
        return None

def headline(sym):
    start = dt.datetime.now(UTC) - dt.timedelta(hours=24)
    d = api("v1beta1/news", symbols=sym, limit=1,
            start=start.strftime("%Y-%m-%dT%H:%M:%SZ"))
    n = d.get("news") or []
    return f"{n[0]['headline']}\n{n[0].get('url','')}" if n else None

def intraday(sym):
    """شموع دقيقة من 4 صباحًا: (دقيقة اليوم، فتح، أعلى، أدنى، إغلاق، حجم)"""
    day = dt.datetime.now(NY).replace(hour=4, minute=0, second=0, microsecond=0)
    d = api("v2/stocks/bars", symbols=sym, timeframe="1Min", feed="iex", limit=1000,
            start=day.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    out = []
    for x in (d.get("bars") or {}).get(sym, []):
        t = when(x["t"]).astimezone(NY)
        out.append((t.hour * 60 + t.minute, x["o"], x["h"], x["l"], x["c"], x["v"]))
    return out

def history(sym):
    """شموع يومية سابقة (بدون اليوم): (فتح، أعلى، أدنى، إغلاق، حجم)"""
    now = dt.datetime.now(NY)
    d = api("v2/stocks/bars", symbols=sym, timeframe="1Day", feed="iex", limit=200,
            adjustment="split",
            start=(now - dt.timedelta(days=90)).strftime("%Y-%m-%dT00:00:00Z"))
    return [(x["o"], x["h"], x["l"], x["c"], x["v"])
            for x in (d.get("bars") or {}).get(sym, [])
            if when(x["t"]).astimezone(NY).date() < now.date()]

# ---------- الاستراتيجية (نفس الكود يستخدمه الاختبار) ----------

def triggered(b, now, move):
    """هل دخلت السهم سيولة وحركة أعلى من معدله؟"""
    new = [x for x in b if now - 5 <= x[0] <= now]
    old = [x for x in b if now - 35 <= x[0] < now - 5]
    if not new or not MIN_DAY <= move <= MAX_DAY:
        return None
    money = sum(x[5] * x[4] for x in new)
    base = sum(x[5] * x[4] for x in old) / 6
    jump = (new[-1][4] / new[0][1] - 1) * 100
    if money < MIN_DOLLAR or money < VOL_X * base or jump < MIN_JUMP:
        return None
    return {"money": money, "ratio": money / base if base else 0, "jump": jump}

def five(b):
    out = {}
    for t, o, h, l, c, v in b:
        k = t // 5
        if k in out:
            q = out[k]
            out[k] = (q[0], max(q[1], h), min(q[2], l), c)
        else:
            out[k] = (o, h, l, c)
    return [out[k] for k in sorted(out)]

def rsi(c, n=14):
    if len(c) <= n:
        return None
    d = [y - x for x, y in zip(c[-n-1:], c[-n:])]
    up, dn = sum(x for x in d if x > 0), -sum(x for x in d if x < 0)
    return 100.0 if not dn else 100 - 100 / (1 + up / dn)

def sweep(b, days, p):
    """سحب سيولة: نزل تحت قاع معروف خلال آخر 30 دقيقة ثم رجع فوقه"""
    end = b[-1][0]
    new, old = [x for x in b if x[0] > end - 30], [x for x in b if x[0] <= end - 30]
    if len(new) < 3 or len(old) < 3:
        return None
    low = min(x[3] for x in new)
    known = [(min(x[3] for x in old), "قاع اليوم السابق للحركة"), (days[-1][2], "قاع أمس")]
    known += [(days[i][2], "دعم سابق") for i in range(1, len(days) - 1)
              if days[i][2] < min(days[i-1][2], days[i+1][2])]
    hit = [x for x in known if low < x[0] * 0.998 and low > x[0] * 0.95
           and p > x[0] * 1.002 and old[-1][4] > x[0]]
    if not hit:
        return None
    level, name = max(hit)
    return {"level": level, "name": name, "low": low}

def fvg(f, atr, p):
    """فجوة سعرية FVG صاعدة على 5 دقائق، ما انملت: (أسفلها، أعلاها)"""
    for i in range(len(f) - 1, max(1, len(f) - 13), -1):
        lo, hi = f[i-2][1], f[i][2]
        if hi - lo >= 0.15 * atr and all(x[2] > lo for x in f[i:]) and p - 3 * atr <= lo and hi < p:
            return lo, hi
    return None

def bos(f, p):
    """كسر هيكل BOS: السعر فوق آخر قمة واضحة على 5 دقائق"""
    for i in range(len(f) - 3, 1, -1):
        if f[i][1] >= max(f[i-1][1], f[i-2][1], f[i+1][1], f[i+2][1]):
            return p > f[i][1]
    return False

def ema(c, n):
    e = c[0]
    for x in c[1:]:
        e += (x - e) * 2 / (n + 1)
    return e

def make_plan(b, days, p):
    """خطة على مقاس السهم: مستوياته هو، وتذبذبه هو (ATR)"""
    if len(days) < 5 or len(b) < 5:
        return None
    full = five(b)
    f = full[-15:]
    tr = [max(x[1], y[3]) - min(x[2], y[3]) for y, x in zip(f, f[1:])]
    atr = max(sum(tr) / len(tr) if tr else 0, p * 0.008)
    vol = sum(x[5] for x in b)
    vwap = sum(x[5] * (x[2] + x[3] + x[4]) / 3 for x in b) / vol if vol else p
    lv = [(max(x[2] for x in b), "قمة اليوم"), (min(x[3] for x in b), "قاع اليوم"),
          (days[-1][1], "قمة أمس"), (days[-1][3], "إغلاق أمس"), (vwap, "متوسط اليوم VWAP"),
          (max(x[1] for x in days[-20:]), "قمة 20 يوم")]
    for i in range(1, len(days) - 1):
        if days[i][1] > max(days[i-1][1], days[i+1][1]):
            lv.append((days[i][1], "مقاومة سابقة"))
        if days[i][2] < min(days[i-1][2], days[i+1][2]):
            lv.append((days[i][2], "دعم سابق"))
    step = 0.5 if p >= 2 else 0.25
    lv += [(round(step * k, 2), "رقم نفسي") for k in range(1, int(p * 2 / step) + 1)]

    up = sorted(x for x in lv if p + 0.3 * atr <= x[0] <= p + 3 * atr)
    level, lname = up[0] if up else (max(p, max(x[2] for x in b)) + 0.3 * atr, "قمة اليوم")
    dn = sorted(x for x in lv if p - 3 * atr <= x[0] <= p - 0.8 * atr)
    sup, sname = dn[-1] if dn else (p - 1.5 * atr, "تراجع طبيعي للسهم")

    def side(entry, stop):
        stop = min(stop, entry * (1 - MIN_RISK))
        r = entry - stop
        if stop <= 0 or r / entry > 0.10:
            return None
        t = []
        for x in sorted(x[0] for x in lv):
            if x >= entry + r and (not t or x >= t[-1] + 0.7 * r) and x <= entry + 6 * r:
                t.append(x)
        t = t[:3]
        while len(t) < 3:
            t.append((t[-1] if t else entry) + (1.0 if t else 1.5) * r)
        return {"entry": round(entry, 4), "stop": round(stop, 4), "targets": [round(x, 4) for x in t]}

    top = sup + 0.3 * atr
    gap = fvg(full, atr, p)
    if gap:                                # منطقة الدخول هي الفجوة نفسها
        sup, top, sname = gap[0], gap[1], "أسفل فجوة سعرية FVG"
    sw = sweep(b, days, p)
    stop = sup - STOP_ATR * atr                      # الوقف تحت الدعم
    if sw and sw["low"] < sup:
        stop = min(stop, sw["low"] - 0.2 * atr)   # وتحت قاع سحب السيولة
    a, c = side(top, stop), side(level, level - (STOP_ATR + 0.5) * atr)
    if not a or not c:
        return None
    a["low"] = round(sup, 4)
    c5 = [x[3] for x in full]
    return {"sweep": sw, "fvg": gap, "bos": bos(full, p), "vwap": p > vwap,
            "trend": len(c5) >= 9 and ema(c5, 9) > ema(c5, 20), "pull": a, "break": c, "sname": sname, "lname": lname, "atr": round(atr, 4),
            "rsi": rsi(c5),
            "day_vol": vol / (sum(x[4] for x in days[-20:]) / len(days[-20:]) or 1)}

def step_trade(t, p):
    """يحدّث الصفقة بسعر جديد. يرجع: stop أو hit أو done أو None"""
    if p <= t["stop"]:
        return "stop"
    hit = sum(p >= x for x in t["targets"])
    if hit <= t["hit"]:
        return None
    t["hit"] = hit
    if hit == len(t["targets"]):
        return "done"
    t["stop"] = t["entry"] if hit == 1 else t["targets"][hit - 2]
    return "hit"

# ---------- الرسائل ----------

def pct(a, b):
    return f"{(a / b - 1) * 100:+.1f}%"

def goals(t):
    return " ← ".join(f"{fmt(x)}$" for x in t)

def card(icon, sym, decision, *lines):
    return "\n".join([f"{icon} القناص", "", f"📈 السهم: 🇺🇸 ${sym}", f"🧠 القرار: {decision}", "", *lines])

def checks(pl, sig):
    sw, gap = pl["sweep"], pl["fvg"]
    return [(bool(sw), "سحب سيولة" + (f": نزل إلى {fmt(sw['low'])}$ تحت {sw['name']} ورجع فوقه" if sw else "")),
            (bool(gap), "فجوة سعرية FVG" + (f": {fmt(gap[0])}$ – {fmt(gap[1])}$" if gap else "")),
            (pl["bos"], "كسر هيكل BOS"),
            (pl["vwap"], "فوق متوسط اليوم VWAP"),
            (pl["trend"], "الاتجاه صاعد (EMA 9 فوق 20)"),
            (sig["ratio"] >= 5 or not sig["ratio"], "سيولة 5 أضعاف معدله أو أكثر")]

def plan_text(sym, p, move, sig, pl, news, until):
    a, c = pl["pull"], pl["break"]
    ratio = f"{sig['ratio']:.0f} أضعاف معدله" if sig["ratio"] else "دخول جديد"
    info = f"📊 السيولة: {sig['money']:,.0f}$ ({ratio}) | حجم اليوم: {pl['day_vol'] * 100:.0f}% من معدله"
    if pl["rsi"] is not None:
        info += f" | RSI: {pl['rsi']:.0f}"
    return card("🔵", sym, "انتظر · لا تشتري بالسعر الحالي ✋",
        f"💵 السعر الآن: {fmt(p)}$ (اليوم {move:+.1f}%)", "",
        f"🔷 منطقة الدخول: {fmt(a['low'])}$ – {fmt(a['entry'])}$",
        f"🎯 الأهداف: {goals(a['targets'])}",
        f"🛑 وقف الخسارة: {fmt(a['stop'])}$ ({pct(a['stop'], a['entry'])})", "",
        f"⚡ الدخول البديل: اختراق {fmt(c['entry'])}$ والثبات فوقه دقيقة",
        f"🎯 الأهداف: {goals(c['targets'])}",
        f"🛑 وقف الخسارة: {fmt(c['stop'])}$ ({pct(c['stop'], c['entry'])})", "",
        "📝 السبب:",
        f"دخلت سيولة ورفعته {sig['jump']:+.1f}% في 5 دقائق.",
        f"الدعم {fmt(a['low'])}$: {pl['sname']}. المقاومة {fmt(c['entry'])}$: {pl['lname']}.",
        "ما وصل لأي دخول = ما في صفقة وما في خسارة.", "",
        f"🔎 التأكيدات ({len([1 for x in checks(pl, sig) if x[0]])} من {len(checks(pl, sig))}):",
        *[f"{'✅' if ok else '❌'} {name}" for ok, name in checks(pl, sig)], "",
        info, f"📰 الخبر: {news or 'لا يوجد'}", "",
        f"⏳ الخطة صالحة لين {until} (الرياض)", PAPER)

# ---------- المتابعة ----------

def scan(sym, p, move, state, today):
    b = intraday(sym)
    now = dt.datetime.now(NY)
    m = now.hour * 60 + now.minute
    sig = triggered(b, m, move)
    pl = make_plan(b, history(sym), p) if sig else None
    if not pl:
        return
    end = min(now + dt.timedelta(minutes=VALID_MIN), now.replace(hour=FLAT // 60, minute=FLAT % 60))
    text = plan_text(sym, p, move, sig, pl, headline(sym), end.astimezone(RIYADH).strftime("%H:%M"))
    try:
        mid = plan_photo(text, sym, b, pl)
    except Exception as e:
        print("خطأ رسم:", type(e).__name__, e)
        mid = None
    mid = mid or send(text)
    if mid:
        state["plans"][sym] = {"date": today, "until": end.timestamp(), "msg": mid, "since": 0,
                               "atr": pl["atr"], "pull": pl["pull"], "break": pl["break"]}
        state["sent"][sym] = today
        save(state)

def cancel(sym, state, why):
    pl = state["plans"].pop(sym)
    send(card("⚪", sym, "إلغاء الخطة", "📝 السبب:", why, "ما في صفقة وما في خسارة."), pl["msg"])
    save(state)

def watch(sym, p, state, today):
    pl = state["plans"][sym]
    a, c, now = pl["pull"], pl["break"], time.time()
    if pl["date"] != today or now >= pl["until"]:
        return cancel(sym, state, "خلص وقت الخطة وما وصل لسعر الدخول.")
    if p <= a["stop"]:
        return cancel(sym, state, f"نزل بسرعة تحت {fmt(a['stop'])}$ وكسر الدعم.")
    if p > c["entry"] + pl["atr"]:
        return cancel(sym, state, f"طار إلى {fmt(p)}$ قبل التأكيد. ما نلحقه.")
    if p <= a["entry"]:
        side, why = a, f"رجع لمنطقة الدخول عند {fmt(p)}$."
    elif p > c["entry"]:
        pl["since"] = pl["since"] or now
        if now - pl["since"] < 60:
            return
        side, why = c, f"اخترق {fmt(c['entry'])}$ وثبت فوقه."
    else:
        pl["since"] = 0
        return
    mid = send(card("🟢", sym, "تفعّل الدخول",
        f"✅ سعر الدخول: {fmt(p)}$", f"🎯 الأهداف: {goals(side['targets'])}",
        f"🛑 وقف الخسارة: {fmt(side['stop'])}$ ({pct(side['stop'], p)})", "",
        "📝 السبب:", why, "", PAPER), pl["msg"])
    if mid:
        state["open"][sym] = {"entry": p, "stop": side["stop"], "targets": side["targets"],
                              "hit": 0, "msg": pl["msg"]}
        del state["plans"][sym]
        state.setdefault("log", []).append({"sym": sym, "date": today, "way": "break" if side is c else "pull",
                                            "hit": 0, "end": "", "pct": 0})
        del state["log"][:-300]
        save(state)

def close(sym, price, state, icon, decision, why):
    t = state["open"][sym]
    if not send(card(icon, sym, decision, f"📊 النتيجة: {pct(price, t['entry'])}", "", "📝 الحالة:", why), t.get("msg")):
        return
    for x in reversed(state.get("log", [])):
        if x["sym"] == sym and not x["end"]:
            x.update(hit=t["hit"], end="closed", pct=round((price / t["entry"] - 1) * 100, 2))
            break
    del state["open"][sym]
    save(state)

def follow(sym, p, state):
    old = state["open"][sym]
    t = {**old}
    ev = step_trade(t, p)
    if ev == "stop":
        why = "ضرب الوقف المرفوع." if t["hit"] else "ضرب وقف الخسارة. نطلع ونلتزم بالخطة."
        close(sym, p, state, "🔴", "خروج", why)
    elif ev == "done":
        state["open"][sym] = t
        close(sym, p, state, "🏆", "جني الأرباح", "حقق كل الأهداف.")
    elif ev == "hit":
        text = card("🟢", sym, "استمرار", f"🎯 حقق الهدف {t['hit']}: {fmt(t['targets'][t['hit'] - 1])}$",
                    f"📊 الأداء الحالي: {pct(p, t['entry'])}", "", "🛡️ تحديث الحماية:",
                    f"ارفع وقف الخسارة إلى {fmt(t['stop'])}$ ({pct(t['stop'], t['entry'])})")
        if send(text, t.get("msg")):
            state["open"][sym] = t
            save(state)

def summary(state, today):
    if state.get("started") != today or state.get("summary") == today:
        return
    log = state.get("log", [])
    now = [x for x in log if x["date"] == today and x["end"]]
    done = [x for x in log if x["end"]]
    lines = [f"{'✅' if x['pct'] > 0 else '🔴' if x['pct'] < 0 else '⚪'} ${x['sym']}: {x['pct']:+.1f}%" for x in now]
    text = "📊 ملخص القناص اليوم\n\n" + ("\n".join(lines) or "لا توجد صفقات مفعّلة اليوم")
    if done:
        win = sum(x["pct"] > 0 for x in done)
        text += (f"\n\nمنذ بداية التسجيل:\nالصفقات: {len(done)} | الرابحة: {win} ({win / len(done) * 100:.0f}%)"
                 f"\nمتوسط الصفقة: {sum(x['pct'] for x in done) / len(done):+.2f}%")
    if send(text):
        state["summary"] = today
        save(state)

def announce(state, today, count):
    """رسالة واحدة في اليوم عند أول تشغيل، مع التنبيه إذا تأخر"""
    if state.get("started") == today:
        return
    now = dt.datetime.now(NY)
    late = now.hour * 60 + now.minute > 9 * 60 + 30
    clock = now.astimezone(RIYADH).strftime("%H:%M")
    note = "\n⚠️ بدأ متأخر، بعد افتتاح السوق" if late else ""
    if send(f"🟢 البوت بدأ اليوم الساعة {clock} (الرياض)\nالأسهم: {count}{note}"):
        state["started"] = today
        save(state)

def extras(bars, p):
    """أدوات للتسجيل فقط في تنبيهات خطة الافتتاح (لا ندخل بسببها)"""
    f = [x[1:5] for x in bars[-60:]]
    tr = [max(x[1], y[3]) - min(x[2], y[3]) for y, x in zip(f[-15:], f[-14:])]
    atr = sum(tr) / len(tr) if tr else 0
    return [n for ok, n in ((atr and fvg(f, atr, p), "فجوة FVG"), (bos(f, p), "كسر هيكل BOS")) if ok]

def main():
    syms = symbols()
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and os.environ.get("QUIET") != "true":
        test = api("v2/stocks/snapshots", symbols="AAPL", feed="iex")
        ok = "متصل" if "error" not in test else f"خطأ {test['error']}"
        hello = f"✅ البوت شغال، الأسهم: {len(syms)}\nAlpaca: {ok}"
        mid = None
        try:                              # رسم حي للتأكد من أن الرسومات تصل
            bars = open_plan.coin_bars("ZEC-USD")
            mid = photo(hello + "\n🖼️ الرسومات تعمل. هذا شارت ZEC الآن", None, "ZEC: الشارت الآن", bars)
        except Exception as e:
            print("خطأ رسم:", type(e).__name__, e)
        if not mid:
            send(hello + "\n⚠️ الرسومات لا تعمل، والتنبيهات تصل نصًا")
    start = time.time()
    state = load()
    for k in ("open", "sent", "plans"):
        state.setdefault(k, {})
    state["log"] = [x for x in state.get("log", []) if "pct" in x]
    save(state)
    while time.time() - start < MAX_RUN:
        now = dt.datetime.now(NY)
        closed = now.weekday() >= 5 or str(now.date()) in HOLIDAYS
        today, m = str(now.date()), now.hour * 60 + now.minute
        if not closed and m >= 16 * 60:
            summary(state, today)
        if closed or not 4 * 60 <= m < 16 * 60:     # خارج وقت الأسهم: نراقب العملات فقط، 24 ساعة
            try:
                open_plan.step(state, api, send, save, extras, syms=tuple(open_plan.COINS), photo=photo)
            except Exception:
                traceback.print_exc()
            time.sleep(30)
            continue
        announce(state, today, len(syms))
        try:
            open_plan.step(state, api, send, save, extras, photo=photo)
        except Exception:                 # خطأ هنا لا يوقف تنبيهات الأسهم
            traceback.print_exc()
        for sym in [s for s, x in state["plans"].items() if x["date"] != today or time.time() >= x["until"]]:
            cancel(sym, state, "خلص وقت الخطة وما وصل لسعر الدخول.")
        allsyms = list(dict.fromkeys(syms + list(state["open"]) + list(state["plans"])))
        for i in range(0, len(allsyms), 100):
            for sym, snap in snapshots(allsyms[i:i + 100]).items():
                if sym in state["open"] and m >= FLAT:
                    p = (snap.get("latestTrade") or {}).get("p")
                    if p:
                        close(sym, p, state, "⏰", "خروج قبل الإغلاق", "انتهى اليوم، ما نبيّت الصفقة.")
                    continue
                q = quote(snap)
                if not q:
                    continue
                p, move = q
                if sym in state["open"]:
                    follow(sym, p, state)
                elif sym in state["plans"]:
                    watch(sym, p, state, today)
                elif (m < LAST_PLAN and state["sent"].get(sym) != today
                      and MIN_PRICE <= p <= MAX_PRICE and MIN_DAY <= move <= MAX_DAY
                      and sum(d == today for d in state["sent"].values()) < MAX_PLANS):
                    scan(sym, p, move, state, today)
        time.sleep(30)
    open("again", "w").close()            # خلص وقت هذا التشغيل: يبدأ تشغيل جديد مباشرة
    save(state)

if __name__ == "__main__":
    main()
