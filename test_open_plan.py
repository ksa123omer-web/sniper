import datetime as dt, unittest
import open_plan as P

T = lambda h, m, d=4: dt.datetime(2027, 1, d, h, m, tzinfo=P.NY).timestamp()
def bar(t, o, h, l, c): return (t, o, h, l, c, 1)
# الخميس 31 ديسمبر: مدى 95-105
PREV = [bar(dt.datetime(2026, 12, 31, 9, 30, tzinfo=P.NY).timestamp() + i * 900, 100, 105, 95, 100) for i in range(26)]

class Signals(unittest.TestCase):
    def kinds(self, bars, now): return {s["kind"]: s for s in P.signals(PREV + bars, now, False)}
    def test_orb(self):
        b = [bar(T(9, 30), 100, 101, 99, 100), bar(T(9, 45), 100, 102, 100, 101.5)]
        self.assertNotIn("orb", self.kinds(b, T(9, 59)))      # الشمعة لم تكتمل
        s = self.kinds(b, T(10, 0))["orb"]
        self.assertEqual((s["entry"], s["stop"], s["target"]), (101.5, 99, 106.5))
    def test_wick_only(self):
        b = [bar(T(9, 30), 100, 101, 99, 100), bar(T(9, 45), 100, 103, 100, 100.9)]
        self.assertEqual(self.kinds(b, T(10, 0)), {})
    def test_crt_and_sweep(self):
        b = [bar(T(9, 30), 96, 97, 94, 94.5), bar(T(9, 45), 94.5, 96, 93, 95.5)]
        k = self.kinds(b, T(10, 0))
        self.assertEqual(k["crt"]["stop"], 93); self.assertIn("sweep", k)
    def test_pdh(self):
        b = [bar(T(9, 30), 104, 104.9, 103, 104), bar(T(9, 45), 104, 106, 103.5, 105.5)]
        self.assertEqual(self.kinds(b, T(10, 0))["pdh"]["stop"], 103)
    def test_crypto_blocks(self):
        t0 = dt.datetime(2027, 1, 4, 12, tzinfo=P.UTC).timestamp()
        b = [bar(t0 - 14400 + i * 900, 50, 52, 48, 50) for i in range(16)] + [bar(t0, 48.5, 49, 47, 48.6)]
        self.assertEqual([s["kind"] for s in P.signals(b, t0 + 900, True)], ["crt"])

class Step(unittest.TestCase):
    def run_day(self, data, times, ok=True):
        out, st = [], {}
        for now in times:
            live = {s: [b for b in v if b[0] <= now] for s, v in data.items()}
            P.step(st, None, lambda t, r=None: (out.append(t) or len(out)) if ok else None,
                   lambda s: None, lambda b, p: [], now, lambda s: live.get(s, []))
        return out, st
    NV = PREV + [bar(T(9, 30), 100, 101, 99, 100), bar(T(9, 45), 100, 102, 100, 101.5)]
    def test_once_then_target(self):
        d = {"NVDA": self.NV + [bar(T(10, 0), 101.5, 107, 101, 106)]}
        out, st = self.run_day(d, [T(9, 46), T(9, 50), T(10, 0) - 5, T(10, 0) + 15 - 20, T(10, 1)])
        self.assertEqual(sum("راقب" in x for x in out), 1)
        d2 = {"NVDA": self.NV}
        out, st = self.run_day(d2, [T(10, 0) + 15, T(10, 1), T(10, 2)])
        self.assertEqual(sum("🚨" in x for x in out), 1)
        P.step(st, None, lambda t, r=None: out.append(t) or 9, lambda s: None, lambda b, p: [], T(10, 5),
               lambda s: d.get(s, []))
        self.assertIn("🏆", out[-1]); self.assertEqual(st["plan15"]["open"], {})
    def test_stop_counts(self):
        d = {"NVDA": self.NV + [bar(T(10, 15), 101, 101, 98, 98.5)]}
        out, st = self.run_day(d, [T(10, 1), T(10, 16)])
        self.assertIn("🔴", out[-1]); self.assertEqual(st["plan15"]["lost"], 1)
    def test_failed_send_retries(self):
        _, st = self.run_day({"NVDA": self.NV}, [T(10, 1)], ok=False)
        self.assertEqual(st["plan15"]["sent"], [])
    def test_market_falling(self):
        spus = [bar(T(9, 30), 50, 51, 49, 50), bar(T(9, 45), 50, 50, 48, 48.2)]
        out, st = self.run_day({"NVDA": self.NV, "SPUS": spus}, [T(10, 1)])
        self.assertIn("⛔", out[-1]); self.assertEqual(st["plan15"]["open"], {})
    def test_old_signal_silent(self):
        out, _ = self.run_day({"NVDA": self.NV}, [T(11, 30)])
        self.assertEqual(out, [])
    def test_end_of_day(self):
        out, st = self.run_day({"NVDA": self.NV}, [T(10, 1), T(15, 56)])
        self.assertIn("⏰", out[-1]); self.assertEqual(st["plan15"]["open"], {})

    def test_weekend_coins_only(self):
        """السبت: لا يطلب نفيديا، ويرسل تنبيه العملة"""
        b = [bar(T(9, 30, 2), 100, 101, 99, 100), bar(T(9, 45, 2), 100, 102, 100, 101.5)]
        asked, out, st = [], [], {}
        for now in (T(9, 46, 2), T(10, 1, 2)):
            P.step(st, None, lambda t, r=None: out.append(t) or len(out), lambda s: None, lambda b, p: [], now,
                   lambda s: asked.append(s) or [x for x in b if x[0] <= now and s == "QNT"], ("ZEC", "QNT"))
        self.assertEqual(set(asked), {"ZEC", "QNT"})
        self.assertIn("🚨", out[-1]); self.assertIn("QNT", out[-1])

if __name__ == "__main__":
    unittest.main()
