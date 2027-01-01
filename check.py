import time, datetime as dt, collections, bot, open_plan as P
now = time.time()
data = {s: P.coin_bars(p) for s, p in P.COINS.items()}
data["NVDA"] = P.stock_bars(bot.api, "NVDA", now); data["SPUS"] = P.stock_bars(bot.api, "SPUS", now)
for s, b in data.items():
    print(s, len(b), [dt.datetime.fromtimestamp(x[0], P.NY).strftime("%m-%d %H:%M") for x in (b[:1] + b[-1:])], b[-1:])
# إعادة تشغيل آخر يوم تداول كما سيراه البوت
d = dt.datetime(2026, 12, 31, tzinfo=P.NY)
st, msgs = {}, []
for k in range(0, 395, 1):
    t = (d.replace(hour=9, minute=30) + dt.timedelta(minutes=k)).timestamp()
    P.step(st, bot.api, lambda x, r=None: msgs.append(x) or len(msgs), lambda s: None, bot.extras, t,
           lambda s: [b for b in data[s] if b[0] + 900 <= t])
print(f"رسائل: {len(msgs)}"); print("\n======\n".join(msgs))
