import os, json, time, datetime as dt, urllib.request, urllib.parse
from zoneinfo import ZoneInfo

TOKEN = os.environ["TELEGRAM_TOKEN"].strip()
CHAT = os.environ["CHAT_ID"].strip()
HEAD = {"APCA-API-KEY-ID": os.environ["ALPACA_KEY"].strip(),
        "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET"].strip()}

# الشروط (عدّلها كما تحب)
MIN_PRICE, MAX_PRICE = 1.0, 10.0
MIN_DAY, MAX_DAY = 4, 40      # ارتفاع اليوم %
MIN_JUMP = 2                  # ارتفاع آخر 5 دقائق %
MIN_DOLLAR = 10000            # سيولة آخر 5 دقائق (IEX فقط) بالدولار
VOL_X = 3                     # كم ضعف عن المعدل
TARGETS = [5, 10, 15, 22]
MAX_RUN = 330 * 60
# تنبيه "راقب" المبكر، بشروط أخف
W_DAY, W_JUMP, W_DOLLAR, W_VOL_X = 2, 1, 5000, 2
MAX_WATCH = 8                 # أقصى عدد تنبيهات "راقب" في اليوم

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

def send(text):
    data = urllib.parse.urlencode({"chat_id": CHAT, "text": text}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data, timeout=20)
        return True
    except Exception as e:
        print("خطأ تيليجرام:", getattr(e, "code", type(e).__name__))
        return False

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

def bars(sym):
    start = dt.datetime.now(UTC) - dt.timedelta(minutes=35)
    d = api("v2/stocks/bars", symbols=sym, timeframe="1Min", feed="iex",
            start=start.strftime("%Y-%m-%dT%H:%M:%SZ"), limit=100)
    return (d.get("bars") or {}).get(sym, [])

PAPER = "🧪 للتجربة فقط، الاستراتيجية ما أثبتت ربحها"

def breakout(sym, p, state, today):
    """يتابع خطة راقب: يرسل عند الاختراق، ويلغيها إذا كسرت الوقف أو ابتعد السعر"""
    plan = state["plans"][sym]
    if plan["date"] != today or p <= plan["stop"] or p > plan["level"] * 1.03:
        del state["plans"][sym]
        save(state)
        return
    if p <= plan["level"]:
        return
    if send(f"🔓 ${sym} اخترق {fmt(plan['level'])}$\n\n"
            f"✅ السعر: {fmt(p)}$\n"
            f"🎯 الأهداف: " + " – ".join(f"{fmt(t)}$" for t in plan["targets"]) + "\n"
            f"🛑 الوقف: {fmt(plan['stop'])}$\n"
            f"⚠️ لا تطارد فوق {fmt(plan['level'] * 1.03)}$\n\n{PAPER}"):
        state["open"][sym] = {"entry": p, "stop": plan["stop"], "targets": plan["targets"], "hit": 0}
        state["sent"][sym] = today
        del state["plans"][sym]
        record(sym, state, last=p, kind="breakout")
        save(state)

def headline(sym):
    start = dt.datetime.now(UTC) - dt.timedelta(hours=24)
    d = api("v1beta1/news", symbols=sym, limit=1,
            start=start.strftime("%Y-%m-%dT%H:%M:%SZ"))
    n = d.get("news") or []
    return f"{n[0]['headline']}\n{n[0].get('url','')}" if n else None

def rate(money, base, jump, news, near_high, market):
    """تقييم من 10: السيولة 4، الحركة 3، الخبر 2، السوق 1"""
    x = money / base if base else 0
    score = (2 if money >= 50000 else 1 if money >= 20000 else 0)
    score += (2 if x >= 10 else 1 if x >= 5 else 0)
    score += (2 if jump >= 4 else 1 if jump >= 3 else 0)
    score += 1 if near_high else 0
    score += 2 if news else 0
    score += 1 if market is not None and market >= 0 else 0
    return score

def scan(sym, p, move, state, today, market):
    b = bars(sym)
    cut = dt.datetime.now(UTC) - dt.timedelta(minutes=5)
    new = [x for x in b if when(x["t"]) >= cut]
    old = [x for x in b if when(x["t"]) < cut]
    if not new:
        return
    money = sum(x["v"] * x["c"] for x in new)
    base = sum(x["v"] * x["c"] for x in old) / 6
    jump = (p / new[0]["o"] - 1) * 100
    full = (move >= MIN_DAY and money >= MIN_DOLLAR
            and money >= VOL_X * base and jump >= MIN_JUMP)
    if not full:
        watched = state.setdefault("watched", {})
        if (money >= W_DOLLAR and money >= W_VOL_X * base and jump >= W_JUMP
                and watched.get(sym) != today
                and sum(d == today for d in watched.values()) < MAX_WATCH):
            level = round(max(x["h"] for x in b), 4)
            stop = round(min(max(min(x["l"] for x in b), level * 0.92), level * 0.97), 4)
            targets = [round(level + (level - stop) * k, 4) for k in (1.5, 2.5)]
            if send(f"👀 راقب ${sym} | لا تدخل قبل الاختراق\n\n"
                    f"السعر الآن: {fmt(p)}$ (اليوم +{move:.1f}%)\n"
                    f"🔓 ندخل إذا اخترق: {fmt(level)}$\n"
                    f"🎯 الأهداف: " + " – ".join(f"{fmt(t)}$" for t in targets) + "\n"
                    f"🛑 الوقف: {fmt(stop)}$\n"
                    f"💰 السيولة: {money:,.0f}$\n\n{PAPER}"):
                state.setdefault("plans", {})[sym] = {
                    "date": today, "level": level, "stop": stop, "targets": targets}
                watched[sym] = today
                save(state)
        return
    news = headline(sym)
    score = rate(money, base, jump, news, p >= max(x["h"] for x in b) * 0.99, market)
    low = min(x["l"] for x in b)
    stop = round(min(max(low, p * 0.92), p * 0.97), 4)
    targets = [round(p * (1 + t / 100), 4) for t in TARGETS]
    ratio = f"{money / base:.1f} ضعف" if base else "دخول جديد"
    msg = (f"🇺🇸 ${sym} | دخول سيولة\n"
           f"⭐ قوة الإشارة: {score}/10\n\n"
           f"📰 {news or 'لا يوجد خبر، زخم وسيولة فقط'}\n\n"
           f"🚀 اليوم: +{move:.1f}% | آخر 5 دقائق: +{jump:.1f}%\n"
           f"💰 السيولة: {money:,.0f}$ ({ratio})\n"
           f"✅ السعر: {fmt(p)}$\n"
           f"🎯 الأهداف: " + " – ".join(f"{fmt(t)}$" for t in targets) + "\n"
           f"🛑 الوقف: {fmt(stop)}$\n\n"
           f"⚠️ لا تطارد فوق {fmt(p * 1.03)}$\n\n{PAPER}")
    if send(msg):
        state["open"][sym] = {"entry": p, "stop": stop, "targets": targets, "hit": 0}
        state["sent"][sym] = today
        state.get("plans", {}).pop(sym, None)
        record(sym, state, last=p, score=score)
        save(state)

def record(sym, state, **new):
    """سجل نتائج الإشارات، يستخدمه ملخص نهاية اليوم"""
    log = state.setdefault("log", [])
    day = state["sent"].get(sym, "")
    row = next((x for x in log if x["sym"] == sym and x["date"] == day), None)
    if row is None:
        t = state["open"][sym]
        row = {"sym": sym, "date": day, "entry": t["entry"], "hit": t["hit"], "end": ""}
        log.append(row)
        del log[:-300]
    row.update(new)

def summary(state, today):
    """ملخص واحد بعد الإغلاق"""
    if state.get("started") != today or state.get("summary") == today:
        return
    log = state.get("log", [])
    lines = []
    for x in (x for x in log if x["date"] == today):
        if x["hit"]:
            res = f"🎯 وصل الهدف {x['hit']}"
        elif x["end"] == "stop":
            res = "🛑 ضرب الوقف"
        else:
            res = f"⏳ مفتوحة {(x['last'] / x['entry'] - 1) * 100:+.1f}%"
        lines.append(f"${x['sym']}: {res}")
    win = sum(x["hit"] > 0 for x in log)
    loss = sum(x["hit"] == 0 and x["end"] == "stop" for x in log)
    text = "📊 ملخص اليوم\n\n" + ("\n".join(lines) or "لا توجد إشارات اليوم")
    text += (f"\n\nمنذ بداية التسجيل:\nوصلت الهدف الأول أو أكثر: {win}"
             f"\nضربت الوقف قبل أي هدف: {loss}"
             f"\nمفتوحة: {len(log) - win - loss}")
    if send(text):
        state["summary"] = today
        save(state)

def follow(sym, p, state):
    t = state["open"][sym]
    record(sym, state, last=p)
    if p <= t["stop"]:
        change = (t["stop"] / t["entry"] - 1) * 100
        if send(f"🛑 ${sym} وصل الوقف {fmt(t['stop'])}$ (السعر {fmt(p)}$)\n"
                f"النتيجة عند الوقف: {change:+.1f}%"):
            record(sym, state, end="stop")
            del state["open"][sym]
            save(state)
        return
    hit = sum(p >= x for x in t["targets"])
    if hit > t["hit"]:
        new_stop = t["entry"] if hit == 1 else t["targets"][hit - 2]
        text = f"🎯 ${sym} حقق الهدف {hit}: {fmt(t['targets'][hit-1])}$\nارفع الوقف إلى {fmt(new_stop)}$"
        if hit == len(t["targets"]):
            text = f"🏆 ${sym} حقق كل الأهداف، آخر سعر {fmt(p)}$"
        if send(text):
            t["hit"], t["stop"] = hit, new_stop
            record(sym, state, hit=hit)
            if hit == len(t["targets"]):
                del state["open"][sym]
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

def main():
    syms = symbols()
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
        test = api("v2/stocks/snapshots", symbols="AAPL", feed="iex")
        ok = "متصل" if "error" not in test else f"خطأ {test['error']}"
        send(f"✅ البوت شغال، الأسهم: {len(syms)}\nAlpaca: {ok}")
    start = time.time()
    state = load()
    save(state)
    while time.time() - start < MAX_RUN:
        now = dt.datetime.now(NY)
        if now.weekday() >= 5 or str(now.date()) in HOLIDAYS:
            break
        if now.hour >= 16:
            summary(state, str(now.date()))
            break
        if now.hour < 4:
            time.sleep(60)
            continue
        today = str(now.date())
        announce(state, today, len(syms))
        q = quote(snapshots(["QQQ"]).get("QQQ"))
        market = q[1] if q else None
        allsyms = list(dict.fromkeys(syms + list(state["open"])))
        for i in range(0, len(allsyms), 100):
            for sym, snap in snapshots(allsyms[i:i + 100]).items():
                q = quote(snap)
                if not q:
                    continue
                p, move = q
                if sym in state["open"]:
                    follow(sym, p, state)
                    continue
                if sym in state.get("plans", {}):
                    breakout(sym, p, state, today)
                if sym in state["open"]:
                    continue
                if (state["sent"].get(sym) != today
                      and MIN_PRICE <= p <= MAX_PRICE
                      and W_DAY <= move <= MAX_DAY):
                    scan(sym, p, move, state, today, market)
        time.sleep(30)
    save(state)

if __name__ == "__main__":
    main()
