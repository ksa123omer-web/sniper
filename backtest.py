"""اختبار طرق الدخول على 3 أشهر. لا يرسل شيئًا ولا يتداول."""
import os, bisect, itertools, collections, datetime as dt, time
os.environ.setdefault("TELEGRAM_TOKEN", "x"); os.environ.setdefault("CHAT_ID", "x")
import bot
NY, UTC = bot.NY, bot.UTC
SLIP = 0.002                      # انزلاق وفرق سعر لكل طرف
START, SPLIT = dt.date(2026, 10, 1), dt.date(2026, 12, 1)
syms = bot.symbols() + ["QQQ"]
def fetch(c, tf, start, out):
    tok = None
    while True:
        q = dict(symbols=",".join(c), timeframe=tf, feed="iex", start=start, end=END, limit=10000, adjustment="split")
        if tok: q["page_token"] = tok
        d = bot.api("v2/stocks/bars", **q)
        if d.get("error") == 429: time.sleep(20); continue
        if "error" in d:
            if d["error"] in (400, 422) and len(c) > 1 and not tok:
                fetch(c[:len(c)//2], tf, start, out); fetch(c[len(c)//2:], tf, start, out)
            else: print("LOST", c, d["error"])
            return
        for s, b in (d.get("bars") or {}).items(): out[s] += b
        tok = d.get("next_page_token")
        if not tok: return
END = (dt.datetime.now(UTC) - dt.timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
daily = collections.defaultdict(list)
for i in range(0, len(syms), 100): fetch(syms[i:i+100], "1Day", "2026-07-01T00:00:00Z", daily)
R = collections.defaultdict(list); nb = 0; qq = {}; STAT = collections.Counter()
VAR = [(1.0, .015), (1.0, .03)]
def trade(b, k, px, side, fill_low):
    t = {"entry": px, "stop": side["stop"], "targets": side["targets"], "hit": 0}
    for n in range(k, len(b)):
        m, o, h, l, c, v = b[n]
        if m >= bot.FLAT: return o*(1-SLIP), t["hit"]
        first = n == k
        if (l if fill_low or not first else c) <= t["stop"]: return min(o if not first else 9e9, t["stop"])*(1-SLIP), t["hit"]
        if first: continue            # لا نحسب هدفًا في نفس دقيقة الدخول
        ev = bot.step_trade(t, h)
        if ev == "done": return t["targets"][-1], t["hit"]
    return b[-1][4]*(1-SLIP), t["hit"]
def run(sym, day, prev, b, hist):
    g = "train" if day < SPLIT else "test"
    todo = set(range(len(VAR)))
    for i in range(5, len(b)-1):
        m, c = b[i][0], b[i][4]
        if m >= bot.LAST_PLAN or not todo: break
        mv = (c/prev-1)*100
        if not (1 <= c <= 10 and 2 <= mv <= 40): continue
        sig = bot.triggered(b[max(0, i-40):i+1], m, mv)
        if not sig: continue
        for vi in list(todo):
            bot.STOP_ATR, bot.MIN_RISK = VAR[vi]
            pl = bot.make_plan(b[:i+1], hist, c)
            if not pl: continue
            todo.discard(vi); STAT[(vi, "plans")] += 1; up = 0; A, C = pl["pull"], pl["break"]
            meta = dict(fvg=bool(pl["fvg"]), bos=pl["bos"], trend=pl["trend"], n=sum(bool(x[0]) for x in bot.checks(pl, sig)), sweep=bool(pl["sweep"]), vwap=pl["vwap"], liq=sig["ratio"] >= 5 or not sig["ratio"], rth=m >= 570, late=m >= 600)
            for k in range(i+1, len(b)):
                t, o, h, l, cl, v = b[k]
                if t > min(m+bot.VALID_MIN, bot.FLAT-1): break
                if l <= A["entry"]:
                    px = min(o, A["entry"]); x, hit = trade(b, k, px, A, True); way = "pull"
                elif cl > C["entry"]:
                    up += 1
                    if h > C["entry"]+pl["atr"]*1.5 and up < 2: break
                    if up < 2: continue
                    px = cl*(1+SLIP); x, hit = trade(b, k, px, C, False); way = "break"
                else: up = 0; continue
                R[vi].append((g, day, sym, hit, (x/px-1)*100, way, meta)); break
def load(c):
    global nb
    out = collections.defaultdict(list); fetch(c, "1Min", f"{START}T08:00:00Z", out)
    for s, bars in out.items():
        cl = sorted((bot.when(x["t"]).astimezone(NY).date(), x["c"]) for x in daily.get(s, []))
        hs = sorted((bot.when(x["t"]).astimezone(NY).date(), (x["o"], x["h"], x["l"], x["c"], x["v"])) for x in daily.get(s, [])); D = collections.defaultdict(list)
        for x in bars:
            z = bot.when(x["t"]).astimezone(NY); m = z.hour*60+z.minute
            if 240 <= m < 960: D[z.date()].append((m, x["o"], x["h"], x["l"], x["c"], x["v"]))
        nb += len(bars)
        for day, b in D.items():
            p = [q for q in cl if q[0] < day]
            if not p: continue
            if s == "QQQ":
                last = None; mp = {x[0]: x[4] for x in b}
                for m in range(240, 960): last = mp.get(m, last); qq[(day, m)] = (last/p[-1][1]-1)*100 if last else None
            else: run(s, day, p[-1][1], b, [q for d0, q in hs if d0 < day][-62:])
load(["QQQ"])
S = [s for s in syms if s != "QQQ"]
for i in range(0, len(S), 20): load(S[i:i+20])
print("BARS", nb, "DAYS", len({k[0] for k in qq}))
def st(v):
    n = len(v)
    if not n: return "n=0"
    p = [x[4] for x in v]; up = sum(x for x in p if x > 0); dn = -sum(x for x in p if x < 0)
    return f"n={n} T1={100*sum(x[3]>0 for x in v)/n:.0f}% green={100*sum(x>0 for x in p)/n:.0f}% avg={sum(p)/n:+.2f}% PF={up/dn if dn else 0:.2f}"
M = lambda *k: (lambda x: all(x[6][q] for q in k))
F = {"all": lambda x: 1, "pull": lambda x: x[5] == "pull", "break": lambda x: x[5] == "break", "sweep": M("sweep"), "fvg": M("fvg"),
     "fvg+pull": lambda x: x[6]["fvg"] and x[5] == "pull", "bos": M("bos"), "trend": M("trend"), "sweep+bos": M("sweep", "bos"), "sweep+fvg": M("sweep", "fvg"), "fvg+bos+trend": M("fvg", "bos", "trend")}
for q in range(1, 7): F[f"conf=={q}"] = lambda x, q=q: x[6]["n"] == q
F["conf>=4"] = lambda x: x[6]["n"] >= 4; F["conf>=5"] = lambda x: x[6]["n"] >= 5; F["conf>=5 after10"] = lambda x: x[6]["n"] >= 5 and x[6]["late"]
for vi, v in R.items():
    print("RES == stop_atr,min_risk", VAR[vi], "plans", STAT[(vi, "plans")], "activated", len(v))
    for n, f in F.items():
        w = [x for x in v if f(x)]
        print(f"RES  {n:22} OCT-NOV {st([x for x in w if x[0]=='train'])} | DEC {st([x for x in w if x[0]=='test'])}")
