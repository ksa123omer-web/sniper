import os, json, time, datetime as dt, urllib.request, urllib.parse
from zoneinfo import ZoneInfo

TOKEN = os.environ["TELEGRAM_TOKEN"].strip()
CHAT = os.environ["CHAT_ID"].strip()
KEY = os.environ["FINNHUB_KEY"].strip()

# الشروط (عدّلها كما تحب)
MIN_PRICE, MAX_PRICE = 0.05, 10.0
MIN_MOVE, MAX_MOVE = 8, 40          # نسبة الارتفاع % (فوق 40 = مطاردة)
TARGETS = [5, 10, 15, 22]           # الأهداف % من الدخول
MAX_RUN = 330 * 60                  # أقصى مدة للتشغيل بالثواني

NY = ZoneInfo("America/New_York")

def fmt(x):
    return f"{x:.4f}" if x < 1 else f"{x:.2f}"

def get(path, **q):
    q["token"] = KEY
    url = f"https://finnhub.io/api/v1/{path}?{urllib.parse.urlencode(q)}"
    time.sleep(1.1)                 # حد الخطة المجانية
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return json.load(r)
    except Exception as e:
        print("خطأ بيانات:", path, q.get("symbol"), getattr(e, "code", type(e).__name__))
        return None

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

def quote(sym):
    q = get("quote", symbol=sym)
    # نتجاهل السعر القديم (إجازة أو سهم متوقف)
    if not q or not q.get("c") or time.time() - q.get("t", 0) > 900:
        return None
    return q

def latest_news(sym):
    today = dt.datetime.now(NY).date()
    items = get("company-news", symbol=sym,
                **{"from": today - dt.timedelta(days=1), "to": today}) or []
    fresh = [n for n in items if time.time() - n.get("datetime", 0) < 86400]
    return max(fresh, key=lambda n: n["datetime"]) if fresh else None

def stop_for(price, q):
    # أقرب دعم (قاع اليوم / الافتتاح / إغلاق أمس) بمخاطرة بين 3% و8%
    levels = [x for x in (q["l"], q["o"], q["pc"]) if x and price*0.92 <= x <= price*0.97]
    return round(max(levels) if levels else price*0.94, 4)

def scan(sym, state, today):
    if sym in state["open"] or state["sent"].get(sym) == today:
        return
    q = quote(sym)
    if not q:
        return
    p, move = q["c"], q.get("dp") or 0
    if not (MIN_PRICE <= p <= MAX_PRICE and MIN_MOVE <= move <= MAX_MOVE):
        return
    if p <= q["o"] or p < q["h"]*0.97:   # لازم يكون ثابت فوق الافتتاح وقريب من القمة
        return
    news = latest_news(sym)
    if not news:
        return
    stop = stop_for(p, q)
    targets = [round(p*(1+t/100), 4) for t in TARGETS]
    msg = (f"🇺🇸 ${sym} | إشارة زخم\n\n"
           f"📰 الخبر: {news.get('headline','')}\n{news.get('url','')}\n\n"
           f"🚀 الارتفاع: +{move:.1f}%\n"
           f"✅ السعر وقت الإشارة: {fmt(p)}$\n"
           f"🎯 الأهداف: " + " – ".join(f"{fmt(t)}$" for t in targets) + "\n"
           f"🛑 وقف الخسارة: {fmt(stop)}$\n\n"
           f"⚠️ لا تطارد فوق {fmt(p*1.03)}$")
    if send(msg):
        state["open"][sym] = {"entry": p, "stop": stop, "targets": targets, "hit": 0}
        state["sent"][sym] = today
        save(state)

def follow(sym, state):
    q = quote(sym)
    if not q:
        return
    p, t = q["c"], state["open"][sym]
    if p <= t["stop"]:
        change = (t["stop"]/t["entry"] - 1)*100
        if send(f"🛑 ${sym} وصل الوقف {fmt(t['stop'])}$ (السعر {fmt(p)}$)\n"
                f"انتهت الإشارة، النتيجة عند الوقف: {change:+.1f}%"):
            del state["open"][sym]
            save(state)
        return
    hit = sum(p >= x for x in t["targets"])
    if hit > t["hit"]:
        new_stop = t["entry"] if hit == 1 else t["targets"][hit-2]
        text = f"🎯 ${sym} حقق الهدف {hit}: {fmt(t['targets'][hit-1])}$\nارفع الوقف إلى {fmt(new_stop)}$"
        if hit == len(t["targets"]):
            text = f"🏆 ${sym} حقق كل الأهداف، آخر سعر {fmt(p)}$"
        if send(text):
            t["hit"], t["stop"] = hit, new_stop
            if hit == len(t["targets"]):
                del state["open"][sym]
            save(state)

def main():
    syms = symbols()
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
        send(f"✅ البوت شغال، عدد الأسهم: {len(syms)}")
    start = time.time()
    state = load()
    save(state)
    while time.time() - start < MAX_RUN:
        now = dt.datetime.now(NY)
        if now.weekday() >= 5 or now.hour >= 16:
            break
        if now.time() < dt.time(9, 45):   # بعد الافتتاح بربع ساعة
            time.sleep(60)
            continue
        for sym in list(state["open"]):
            follow(sym, state)
        for i, sym in enumerate(syms):
            scan(sym, state, str(now.date()))
            if i % 20 == 19:              # نتابع المفتوحة أثناء المسح
                for s in list(state["open"]):
                    follow(s, state)
        time.sleep(60)

if __name__ == "__main__":
    main()
