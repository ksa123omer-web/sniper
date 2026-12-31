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

def headline(sym):
    start = dt.datetime.now(UTC) - dt.timedelta(hours=24)
    d = api("v1beta1/news", symbols=sym, limit=1,
            start=start.strftime("%Y-%m-%dT%H:%M:%SZ"))
    n = d.get("news") or []
    return f"{n[0]['headline']}\n{n[0].get('url','')}" if n else "لا يوجد خبر، زخم وسيولة فقط"

def scan(sym, p, move, state, today):
    b = bars(sym)
    cut = dt.datetime.now(UTC) - dt.timedelta(minutes=5)
    new = [x for x in b if when(x["t"]) >= cut]
    old = [x for x in b if when(x["t"]) < cut]
    if not new:
        return
    money = sum(x["v"] * x["c"] for x in new)
    base = sum(x["v"] * x["c"] for x in old) / 6
    jump = (p / new[0]["o"] - 1) * 100
    if money < MIN_DOLLAR or money < VOL_X * base or jump < MIN_JUMP:
        return
    low = min(x["l"] for x in b)
    stop = round(min(max(low, p * 0.92), p * 0.97), 4)
    targets = [round(p * (1 + t / 100), 4) for t in TARGETS]
    ratio = f"{money / base:.1f} ضعف" if base else "دخول جديد"
    msg = (f"🇺🇸 ${sym} | دخول سيولة\n\n"
           f"📰 {headline(sym)}\n\n"
           f"🚀 اليوم: +{move:.1f}% | آخر 5 دقائق: +{jump:.1f}%\n"
           f"💰 السيولة: {money:,.0f}$ ({ratio})\n"
           f"✅ السعر: {fmt(p)}$\n"
           f"🎯 الأهداف: " + " – ".join(f"{fmt(t)}$" for t in targets) + "\n"
           f"🛑 الوقف: {fmt(stop)}$\n\n"
           f"⚠️ لا تطارد فوق {fmt(p * 1.03)}$")
    if send(msg):
        state["open"][sym] = {"entry": p, "stop": stop, "targets": targets, "hit": 0}
        state["sent"][sym] = today
        save(state)

def follow(sym, p, state):
    t = state["open"][sym]
    if p <= t["stop"]:
        change = (t["stop"] / t["entry"] - 1) * 100
        if send(f"🛑 ${sym} وصل الوقف {fmt(t['stop'])}$ (السعر {fmt(p)}$)\n"
                f"النتيجة عند الوقف: {change:+.1f}%"):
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
        if now.weekday() >= 5 or now.hour >= 16 or str(now.date()) in HOLIDAYS:
            break
        if now.hour < 4:
            time.sleep(60)
            continue
        today = str(now.date())
        announce(state, today, len(syms))
        allsyms = list(dict.fromkeys(syms + list(state["open"])))
        for i in range(0, len(allsyms), 100):
            for sym, snap in snapshots(allsyms[i:i + 100]).items():
                q = quote(snap)
                if not q:
                    continue
                p, move = q
                if sym in state["open"]:
                    follow(sym, p, state)
                elif (state["sent"].get(sym) != today
                      and MIN_PRICE <= p <= MAX_PRICE
                      and MIN_DAY <= move <= MAX_DAY):
                    scan(sym, p, move, state, today)
        time.sleep(30)

if __name__ == "__main__":
    main()
