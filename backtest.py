import os; os.environ.setdefault("TELEGRAM_TOKEN","x"); os.environ.setdefault("CHAT_ID","x")
import bot
for s in ("LZM","SOUN","NIO","USAS","TGB","PLUG"):
    b, d = bot.intraday(s), bot.history(s)
    print("RES", s, "min", len(b), "days", len(d), "news", bool(bot.headline(s)))
    if b:
        pl = bot.make_plan(b, d, b[-1][4])
        if pl and s == "LZM": print("\n".join("RES " + x for x in bot.plan_text(s, b[-1][4], 5.0, {"money": 9000, "ratio": 4, "jump": 1.5}, pl, None, "21:00").split("\n")))
