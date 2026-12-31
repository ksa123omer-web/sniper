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
for i in range(0, len(syms), 100): fetch(syms[i:i+100], "1Day", "2026-09-20T00:00:00Z", daily)
def ex(b, e, stop, tgt):
    """ينفذ على افتتاح الشمعة التالية، والوقف أولًا إذا اجتمعا"""
    px = b[e][1] * (1 + SLIP); r = None; kind = "eod"
    for k in range(e, len(b)):
        _, o, h, l, c, v = b[k]
        if l <= stop: r, kind = min(o, stop), "stop"; break
        if h >= tgt: r, kind = max(o, tgt) if k > e else tgt, "win"; break
    if r is None: r = b[-1][4]
    return kind, (r * (1 - SLIP) / px - 1) * 100
R = collections.defaultdict(list); nb = 0
qq = {}
def run(sym, day, prev, b):
    g = "train" if day < SPLIT else "test"; T = [x[0] for x in b]; done = set(); pv = vv = 0
    for i, (t, o, h, l, c, v) in enumerate(b):
        pv += v*(h+l+c)/3; vv += v
        mv = (c/prev-1)*100
        if not (1 <= c <= 10 and 4 <= mv <= 40) or i+1 >= len(b) or i < 4: continue
        # الطريقة الحالية
        if "A" not in done:
            a5 = bisect.bisect_left(T, t-4); a35 = bisect.bisect_left(T, t-34)
            m = sum(x[5]*x[4] for x in b[a5:i+1]); bs = sum(x[5]*x[4] for x in b[a35:a5])/6
            if m >= 10000 and m >= 3*bs and (c/b[a5][1]-1)*100 >= 2:
                done.add("A"); st = min(max(min(x[3] for x in b[a35:i+1]), c*.92), c*.97)
                R[("A current",)].append((g, day, sym, *ex(b, i+1, st, c*1.05)))
                R[("A tiny target +1% / stop -10%",)].append((g, day, sym, *ex(b, i+1, c*.9, c*1.01)))
        if t < 585 or t > 900: continue
        w = bisect.bisect_left(T, t-45); W = b[w:i]
        if len(W) < 6: continue
        j = max(range(len(W)), key=lambda k: W[k][2]); H = W[j][2]
        if j < 1 or j > len(W)-3: continue
        L0 = min(x[3] for x in W[:j+1]); 
        if H/L0-1 < .03: continue
        PL = min(x[3] for x in W[j+1:]+[b[i]]); rt = (H-PL)/(H-L0)
        if not .2 <= rt <= .65: continue
        m = sum(x[5]*x[4] for x in W[:j+1] if x[0] > W[j][0]-10)
        st = PL*.998; risk = c/st-1
        if m < 5000 or not .01 <= risk <= .08: continue
        vw = c > pv/vv; trig = []
        if c > H: trig.append("breakH")
        elif c > max(x[2] for x in W[-3:]): trig.append("bounce")
        qm = qq.get((day, t))
        for tr, t0, M, V, Q in itertools.product(trig, (585, 600, 630), (5000, 10000, 25000), (0, 1), (0, 1)):
            if t < t0 or m < M or (V and not vw) or (Q and (qm is None or qm < -.3)): continue
            k = ("B", tr, t0, M, "vwap" if V else "-", "mkt" if Q else "-")
            if k in done: continue
            done.add(k)
            for rr in (1, 1.5, 2, 3): R[k+(rr,)].append((g, day, sym, *ex(b, i+1, st, c+(c-st)*rr)))
def load(c):
    global nb
    out = collections.defaultdict(list); fetch(c, "1Min", f"{START}T08:00:00Z", out)
    for s, bars in out.items():
        cl = sorted((bot.when(x["t"]).astimezone(NY).date(), x["c"]) for x in daily.get(s, [])); D = collections.defaultdict(list)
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
            else: run(s, day, p[-1][1], b)
load(["QQQ"])
S = [s for s in syms if s != "QQQ"]
for i in range(0, len(S), 20): load(S[i:i+20])
print("BARS", nb, "DAYS", len({k[0] for k in qq}))
def st(v):
    n = len(v)
    if not n: return "n=0"
    p = [x[4] for x in v]; up = sum(x for x in p if x > 0); dn = -sum(x for x in p if x < 0)
    c = collections.Counter(x[3] for x in v)
    return f"n={n} target={c['win']} stop={c['stop']} eod={c['eod']} hit%={100*c['win']/n:.0f} green%={100*sum(x>0 for x in p)/n:.0f} avg={sum(p)/n:+.2f}% PF={up/dn if dn else 0:.2f}"
sp = lambda v: ([x for x in v if x[0] == "train"], [x for x in v if x[0] == "test"])
for k in R:
    if k[0] != "B": a, b = sp(R[k]); print("RES", k, "\nRES   OCT-NOV", st(a), "\nRES   DEC    ", st(b))
B = [(k, *sp(v)) for k, v in R.items() if k[0] == "B"]; av = lambda v: sum(x[4] for x in v)/len(v) if v else 0
ok = sorted([x for x in B if len(x[1]) >= 40], key=lambda x: -av(x[1]))
print("RES configs", len(B), "eligible", len(ok), "profitable train", sum(av(x[1]) > 0 for x in ok), "both", sum(av(x[1]) > 0 and av(x[2]) > 0 for x in ok))
for k, a, b in ok[:10]: print("RES", k, "\nRES   OCT-NOV", st(a), "\nRES   DEC    ", st(b))
print("RES max hit rate eligible:"); 
for k, a, b in sorted(ok, key=lambda x: -sum(y[3] == "win" for y in x[1])/len(x[1]))[:3]: print("RES", k, "\nRES   OCT-NOV", st(a), "\nRES   DEC    ", st(b))
