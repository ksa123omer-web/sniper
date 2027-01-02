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

    def test_orb_repeats_after_stop(self):
        """فرصة أولى خاطئة ضربت الوقف، ثم اختراق ثانٍ: تنبيهان، وقف الثاني عند أدنى سعر بينهما"""
        b = [bar(T(9, 30), 100, 101, 99, 100), bar(T(9, 45), 100, 102, 100, 101.5), bar(T(10, 0), 101, 101, 98, 98.5),
             bar(T(10, 15), 98.5, 100, 97, 99.5), bar(T(10, 30), 99.5, 102, 99, 101.6), bar(T(10, 45), 101.6, 102, 101.2, 101.8)]
        k = [s for s in P.signals(PREV + b, T(11, 0), False) if s["kind"] == "orb"]
        self.assertEqual([(s["n"], s["entry"], s["stop"]) for s in k], [(1, 101.5, 99), (2, 101.6, 97)])
    def test_no_repeat_while_running(self):
        b = [bar(T(9, 30), 100, 101, 99, 100), bar(T(9, 45), 100, 102, 100, 101.5), bar(T(10, 0), 101, 101.5, 100, 100.5),
             bar(T(10, 15), 100.5, 102, 100, 101.4)]
        self.assertEqual(sum(s["kind"] == "orb" for s in P.signals(PREV + b, T(10, 30), False)), 1)
    def test_sweep_repeats(self):
        b = [bar(0, 10, 10.2, 9.5, 10.1), bar(900, 10.1, 10.2, 9.4, 9.6), bar(1800, 9.6, 10.3, 9.5, 10.2)]
        self.assertEqual([w for _, w in P.back_inside(b, 10)], [9.5, 9.4])
    def test_fvg_return(self):
        v = [(19, 19.5, 18.9, 19.3), (19.3, 19.8, 19, 19.7), (19.7, 20, 19, 19.1), (19.1, 19.2, 18, 18.1), (18.1, 18.4, 17.2, 17.5),
             (17.5, 18.2, 17.4, 18), (18, 18.5, 17.6, 18.2), (18.2, 18.3, 17.4, 17.5), (17.5, 17.7, 17.25, 17.3),
             (17.3, 17.4, 16.5, 17.3), (17.3, 18, 17.2, 17.9), (17.9, 19, 17.8, 18.9), (18.9, 19.4, 18.4, 19.2), (19.2, 19.3, 18.2, 18.6)]
        b = [bar(i * 900, *x) for i, x in enumerate(v)]
        self.assertEqual(P.fvg_returns(b[:-1]), [])
        self.assertEqual([x[:2] for x in P.fvg_returns(b)], [(b[-1], 16.5)])

    def test_flag(self):
        b = [bar(i * 900, 10, 10.2, 9.8, 10) for i in range(20)]
        b += [bar((20 + i) * 900, 10 + i * .5, 10.6 + i * .5, 9.9 + i * .5, 10.5 + i * .5) for i in range(8)]
        b += [bar((28 + i) * 900, 14, 14.1, 13.8, 14) for i in range(4)] + [bar(32 * 900, 14, 14.5, 14, 14.4)]
        self.assertEqual([x[:2] for x in P.flags(b)], [(b[-1], 13.8)])
    def trap_bars(self):
        """قمة 105، قاع 100، كسر إلى 112، رجوع للأوردر بلوك، فخ، إقفال تحت قاعه، كسر ثانٍ، رجوع"""
        c = [102, 103, 104, 104.5, 104.8, 105, 104, 103, 102, 101.5, 101, 100.2, 102, 104, 106, 108, 110, 112,
             108, 104, 103.2, 103, 103.6, 103.8, 103, 102, 101, 101.8, 102.5, 104.2, 102.5, 101.5, 100.6, 101.5, 103, 104.6, 103, 101.5]
        return [bar(i * 900, a, max(a, x) + .1, min(a, x) - .1, x) for i, (a, x) in enumerate(zip([101.5] + c, c))]
    def test_trap_needs_all_steps(self):
        b = self.trap_bars()
        hit = P.traps(b)
        self.assertEqual(len(hit), 1)
        last, stop, goal, marks = hit[0]
        self.assertEqual(last, b[-1]); self.assertLess(stop, 101); self.assertAlmostEqual(goal, 112.1)
        self.assertGreaterEqual(goal - last[4], 2 * (last[4] - stop))
        self.assertEqual(P.traps(b[:-1]), [])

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

    def test_coin_trade_carries_over_midnight(self):
        b = [bar(T(9, 30, 2), 100, 101, 99, 100), bar(T(9, 45, 2), 100, 102, 100, 101.5)]
        out, st = [], {}
        go = lambda now, bars: P.step(st, None, lambda t, r=None: out.append(t) or len(out), lambda s: None,
                                      lambda b, p: [], now, lambda s: bars if s == "QNT" else [], ("ZEC", "QNT"))
        go(T(10, 1, 2), b)
        go(T(15, 58, 2), b)
        self.assertEqual(len(st["plan15"]["open"]), 1)
        go(T(0, 20, 3), b + [bar(T(0, 0, 3), 101, 107, 101, 106)])
        self.assertTrue(any("🏆" in x for x in out)); self.assertNotIn(101.5, [t["entry"] for t in st["plan15"]["open"].values()])

    def test_photo_then_text_fallback(self):
        for broken in (False, True):
            sent, shots = [], []
            def photo(text, reply, title, bars, **k):
                if broken:
                    raise ValueError
                shots.append((text, k)); return 7
            P.step({}, None, lambda t, r=None: sent.append(t) or 1, lambda s: None, lambda b, p: [], T(10, 1),
                   lambda s: self.NV if s == "NVDA" else [], photo=photo)
            self.assertEqual((sum("🚨" in x for x in sent), len(shots)), (1, 0) if broken else (0, 1))

if __name__ == "__main__":
    unittest.main()
