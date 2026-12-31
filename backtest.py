"""فحص الشروط على بيانات Alpaca السابقة. لا يرسل شيئًا ولا يتداول."""
import os, datetime as dt, collections
os.environ.setdefault("TELEGRAM_TOKEN", "x"); os.environ.setdefault("CHAT_ID", "x")
import bot
NY = bot.NY
syms = bot.symbols()
days = [dt.date(2026, 12, d) for d in (21, 22, 23, 24, 28, 29, 30, 31)]
def fetch(tf, start, end, chunk):
    out = collections.defaultdict(list)
    def go(c):
        tok = None
        while True:
            q = dict(symbols=",".join(c), timeframe=tf, feed="iex", start=start, end=end, limit=10000, adjustment="split")
            if tok: q["page_token"] = tok
            d = bot.api("v2/stocks/bars", **q)
            if "error" in d:
                if d["error"] in (400, 422) and len(c) > 1:
                    go(c[:len(c)//2]); go(c[len(c)//2:])
                return
            for s, b in (d.get("bars") or {}).items(): out[s] += b
            tok = d.get("next_page_token")
            if not tok: return
    for i in range(0, len(syms), chunk): go(syms[i:i+chunk])
    return out
daily = fetch("1Day", "2026-12-15T00:00:00Z", "2026-12-31T23:59:00Z", 100)
close = {s: {bot.when(b["t"]).astimezone(NY).date(): b["c"] for b in v} for s, v in daily.items()}
print("SYMS", len(syms), "WITH_DATA", len(daily))
SETS = {  # يوم, قفزة, سيولة, ضعف
 "now 4/2/10k/3x": (4, 2, 10000, 3), "4/1.5/10k/3x": (4, 1.5, 10000, 3), "4/2/5k/3x": (4, 2, 5000, 3),
 "4/1.5/5k/3x": (4, 1.5, 5000, 3), "3/1.5/5k/3x": (3, 1.5, 5000, 3), "4/2/2.5k/3x": (4, 2, 2500, 3),
 "4/3/10k/5x": (4, 3, 10000, 5), "4/2/25k/3x": (4, 2, 25000, 3)}
res = {k: [] for k in SETS}
fun = collections.Counter()
for day in days:
    a = dt.datetime.combine(day, dt.time(4), NY).astimezone(bot.UTC); z = dt.datetime.combine(day, dt.time(16), NY).astimezone(bot.UTC)
    if day == days[-1]: z = min(z, dt.datetime.now(bot.UTC) - dt.timedelta(minutes=1))
    f = "%Y-%m-%dT%H:%M:%SZ"
    mins = fetch("1Min", a.strftime(f), z.strftime(f), 50)
    for s, b in mins.items():
        ps = [d for d in close.get(s, {}) if d < day]
        if not ps: continue
        prev = close[s][max(ps)]; done = set(); T = [bot.when(x["t"]) for x in b]
        st = collections.Counter()
        for i, x in enumerate(b):
            p = x["c"]; mv = (p/prev-1)*100
            if not 1 <= p <= 10: continue
            st["price"] = 1
            if not 3 <= mv <= 40: continue
            if mv >= 4: st["day4"] = 1
            end = T[i] + dt.timedelta(minutes=1)
            w = [k for k in range(max(0, i-34), i+1) if (end-T[k]).total_seconds() <= 2100]
            new = [b[k] for k in w if (end-T[k]).total_seconds() <= 300]; old = [b[k] for k in w if (end-T[k]).total_seconds() > 300]
            money = sum(q["v"]*q["c"] for q in new); base = sum(q["v"]*q["c"] for q in old)/6; jump = (p/new[0]["o"]-1)*100
            if mv >= 4 and jump >= 2:
                st["jump2"] = 1
                if money >= 10000: st["money10k"] = 1
                if money >= 5000: st["money5k"] = 1
            low = min(q["l"] for q in new+old); stop = min(max(low, p*.92), p*.97)
            for k, (D, J, M, X) in SETS.items():
                if k in done or mv < D or jump < J or money < M or money < X*base: continue
                done.add(k); out = "open"; r = (b[-1]["c"]/p-1)*100
                for q in b[i+1:]:
                    if q["l"] <= stop: out, r = "stop", (stop/p-1)*100; break
                    if q["h"] >= p*1.05: out, r = "win", 5.0; break
                res[k].append((str(day), end.astimezone(NY).strftime("%H:%M"), s, round(p, 3), out, round(r, 1)))
        fun.update({(str(day), k): 1 for k in st})
print("FUNNEL (stocks per day)")
for d in days: print(d, {k: fun[(str(d), k)] for k in ("price", "day4", "jump2", "money5k", "money10k")})
for k, v in res.items():
    c = collections.Counter(x[4] for x in v); n = len(v)
    print(f"{k:16} n={n} perday={n/len(days):.1f} win={c['win']} stop={c['stop']} open={c['open']} avg={sum(x[5] for x in v)/n if n else 0:+.2f}%", dict(collections.Counter(x[0][5:] for x in v)))
    h = collections.Counter("pre" if x[1] < "09:30" else "open" if x[1] < "11:45" else "late" for x in v); print("    time", dict(h))
print("DETAIL now"); [print(*x) for x in res["now 4/2/10k/3x"]]
