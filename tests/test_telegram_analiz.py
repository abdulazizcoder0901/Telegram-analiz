import json
import time
import re
import os
from urllib.parse import parse_qs, urlparse
import tempfile
import unittest
from pathlib import Path

from telegram_analiz import analyze, load_chats, select_chat
from telegram_analiz import leads as leads_mod
from telegram_analiz.cli import main
from telegram_analiz.loader import ExportError, flatten_text
from telegram_analiz.report import to_html, to_text
from telegram_analiz.scraper import normalize_channel, parse_count, parse_page, parse_tz, scrape_channel

FIX = Path(__file__).parent / "fixtures"


leads_mod.fetch_comments = lambda channel, post_id: ""  # testlarda tarmoqqa chiqilmaydi: izoh yo'q


class ScraperTests(unittest.TestCase):
    def setUp(self):
        self.page = (FIX / "channel_page.html").read_text(encoding="utf-8")

    def test_normalize_channel(self):
        for raw in ["@junior_academy", "junior_academy", "https://t.me/junior_academy",
                    "t.me/s/junior_academy/123", "https://telegram.me/junior_academy?x=1"]:
            self.assertEqual(normalize_channel(raw), "junior_academy")
        with self.assertRaises(ExportError):
            normalize_channel("a b")

    def test_parse_count(self):
        self.assertEqual(parse_count("1.2K"), 1200)
        self.assertEqual(parse_count("2,1K"), 2100)
        self.assertEqual(parse_count("3.4M"), 3_400_000)
        self.assertEqual(parse_count("860"), 860)
        self.assertEqual(parse_count("12 345"), 12345)
        self.assertIsNone(parse_count("abc"))

    def test_timezone(self):
        posts, _ = parse_page(self.page, "test_academy", parse_tz("+5"))
        self.assertEqual(posts[0].date.isoformat(), "2026-10-01T14:15:00")
        posts, _ = parse_page(self.page, "test_academy", parse_tz("UTC"))
        self.assertEqual(posts[0].date.isoformat(), "2026-10-01T09:15:00")
        with self.assertRaises(ExportError):
            parse_tz("Mars/Olympus")

    def test_parse_page(self):
        posts, info = parse_page(self.page, "test_academy")
        self.assertEqual(info["title"], "Test Academy")
        self.assertEqual(info["subscribers"], 2500)
        self.assertIn("Sinov kanali & dasturlash\nKurslar", info["description"])
        self.assertEqual([p.id for p in posts], [101, 102, 103, 104])
        first, second, third, fourth = posts
        self.assertEqual(first.views, 1200)
        self.assertEqual(first.media_type, "photo")
        self.assertEqual(first.reactions, {"👍": 45, "🔥": 12})
        self.assertIn("Python kursi boshlandi! 🚀\nRo'yxatdan", first.text)
        self.assertEqual(first.link, "https://t.me/test_academy/101")
        self.assertFalse(first.edited)
        self.assertEqual(second.media_type, "video_file")
        self.assertEqual(second.forwarded_from, "Other Channel")
        self.assertTrue(second.edited)
        self.assertEqual(third.media_type, "poll")
        self.assertEqual(third.views, 2100)
        self.assertEqual(third.reply_to, 101)
        self.assertEqual(third.reactions, {"✨ maxsus": 3, "⭐": 2})
        self.assertEqual(fourth.media_type, "unsupported")
        self.assertEqual(fourth.views, 1250)
        self.assertEqual(fourth.text, "")

    def test_scrape_paginates_and_stops(self):
        calls = []

        def fake_fetch(channel, before):
            calls.append(before)
            return self.page if before is None else "<html></html>"

        chat = scrape_channel("@test_academy", delay=0, fetch=fake_fetch)
        self.assertEqual(calls, [None, 101])
        self.assertEqual({m.sender for m in chat.messages}, {"Test Academy"})
        self.assertEqual(chat.subscribers, 2500)
        self.assertEqual(len(chat.messages), 4)

    def test_scrape_missing_channel(self):
        with self.assertRaises(ExportError):
            scrape_channel("nonexistent_ch", delay=0, fetch=lambda c, b: "<html></html>")

    def test_channel_analysis(self):
        posts, info = parse_page(self.page, "test_academy")
        from telegram_analiz.loader import Chat
        chat = Chat("Test Academy", "public_channel", None, posts, "test_academy", None, info["subscribers"])
        r = analyze(chat)
        ch = r["channel"]
        self.assertEqual(ch["total_views"], 1200 + 860 + 2100 + 1250)
        self.assertEqual(ch["max_views"], 2100)
        self.assertEqual(ch["top_posts"][0]["id"], 103)
        self.assertAlmostEqual(ch["err_pct"], round(100 * round(5410 / 4) / 2500, 1))
        self.assertIn(["python", 1], [[k, v] for k, v in r["content"]["top_words"]])
        self.assertIn(["#python", 1], r["content"]["top_hashtags"])
        self.assertIn(["@mentor_uz", 1], r["content"]["top_mentions"])
        domains = dict(r["content"]["top_domains"])
        self.assertEqual(domains.get("example.uz"), 1)
        self.assertEqual(domains.get("youtube.com"), 1)
        self.assertIn("Tavsiyalar".upper()[:3], to_text(r).upper())
        self.assertIn("<svg", to_html(r))


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.chat = select_chat(load_chats(FIX / "export.json"), None)

    def test_flatten_text(self):
        self.assertEqual(flatten_text(["a ", {"type": "bold", "text": "b"}]), "a b")
        self.assertEqual(flatten_text(None), "")

    def test_load(self):
        self.assertEqual(self.chat.name, "Sinov guruhi")
        self.assertEqual(len(self.chat.messages), 10)
        self.assertEqual(self.chat.messages[2].text, "Salom Ali qalaysan?")

    def test_analysis(self):
        r = analyze(self.chat)
        t = r["totals"]
        self.assertEqual(t["messages"], 9)
        self.assertEqual(t["service_messages"], 1)
        self.assertEqual(t["participants"], 2)
        self.assertEqual(t["span_days"], 3)
        self.assertEqual(t["longest_streak"]["days"], 3)
        self.assertEqual(t["forwarded"], 1)
        self.assertEqual(t["edited"], 1)
        self.assertEqual(t["reactions"], 2)
        senders = {s["name"]: s for s in r["senders"]}
        self.assertEqual(senders["Ali"]["messages"], 5)
        self.assertEqual(senders["Vali"]["replies"], 1)
        self.assertEqual(dict(r["content"]["top_words"])["python"], 2)
        media = dict(r["content"]["media"])
        self.assertEqual(media["Ovozli xabar"], 1)
        self.assertEqual(media["Rasm"], 1)
        self.assertNotIn("channel", r)
        self.assertIn("Ali", r["response_times"])

    def test_full_export_and_select(self):
        data = json.loads((FIX / "export.json").read_text(encoding="utf-8"))
        small = dict(data, name="Kichik", id=7, messages=data["messages"][:2])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "result.json"
            p.write_text(json.dumps({"chats": {"list": [small, data]}}), encoding="utf-8")
            chats = load_chats(d)
            self.assertEqual(len(chats), 2)
            self.assertEqual(select_chat(chats, None).name, "Sinov guruhi")
            self.assertEqual(select_chat(chats, "kichik").name, "Kichik")
            with self.assertRaises(ExportError):
                select_chat(chats, "yo'q")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            html_path, json_path = Path(d) / "r.html", Path(d) / "r.json"
            code = main([str(FIX / "export.json"), "--quiet", "--html", str(html_path), "--json", str(json_path)])
            self.assertEqual(code, 0)
            self.assertIn("Sinov guruhi", html_path.read_text(encoding="utf-8"))
            self.assertEqual(json.loads(json_path.read_text(encoding="utf-8"))["totals"]["messages"], 9)
            self.assertEqual(main(["--saved-html", str(FIX / "channel_page.html"), "--quiet"]), 0)
            self.assertEqual(main([str(Path(d) / "missing.json")]), 1)


def comment(cid, name, text, at="2026-12-22T10:00:00+00:00", reply=None, user=None):
    author = (f'<a class="tgme_widget_message_author_name" href="https://t.me/{user}"><span dir="auto" class="name color2">{name}</span></a>'
              if user else f'<span class="tgme_widget_message_author_name"><span dir="auto" class="name color1">{name}</span></span>')
    quoted = f'<div class="tgme_widget_message_reply" data-reply-to="{reply}"></div>' if reply else ""
    return (f'<div class="tgme_widget_message_wrap"><div data-post-id="{cid}">{author}{quoted}'
            f'<div class="tgme_widget_message_text js-message_text" dir="auto">{text}</div>'
            f'<a><time datetime="{at}">x</time></a></div></div>')


class LeadsTests(unittest.TestCase):
    from datetime import timedelta as _td, timezone as _tz
    TZ = _tz(_td(hours=5))

    def setUp(self):
        from telegram_analiz.history import HistoryStore, JSONStore
        leads_mod._MEMORY.clear()
        self.redis = FakeRedis()
        self.store = JSONStore(HistoryStore("https://x", "t", opener=self.redis))

    def posts(self, *ids, day="2026-12-22"):
        from datetime import datetime
        from telegram_analiz.loader import Message
        return {i: Message(id=i, date=datetime.fromisoformat(day + "T12:00:00"), sender="K", sender_id="k", text=f"post {i}",
                           kind="message", views=1000, link=f"https://t.me/k/{i}") for i in ids}

    def load(self, pages, posts, min_fetched=0.0, today="2026-12-24"):
        from datetime import date
        self.asked = []

        def fetch(channel, pid):
            self.asked.append(pid)
            if pages[pid] is None:
                raise OSError("yo'q")
            return pages[pid]
        return leads_mod.refresh(self.store, "junior_ITacademy", posts.values(), date.fromisoformat(today), min_fetched,
                                 key="k", fetch=fetch)

    def summary(self, data, posts, start="2026-12-21", end="2026-12-24"):
        from datetime import date
        return leads_mod.summarize(data, date.fromisoformat(start), date.fromisoformat(end), self.TZ, posts)

    def test_what_counts_as_a_lead(self):
        posts = self.posts(1, 2)
        page = "3 comments".join(["<b>", "</b>"]) + comment(10, "Ali", "+") + comment(11, "Junior", "Javob berdik", reply=10) \
            + comment(12, "Vali", " ➕ yozing", user="vali") + comment(13, "Soli", "Narxi qancha? +") + comment(14, "Guli", "+", reply=12)
        data = self.load({1: page, 2: comment(20, "Vali", "+", at="2026-12-23T10:00:00+00:00", user="VALI")}, posts)
        s = self.summary(data, posts)
        self.assertEqual((s["total"], s["waiting"]), (2, 0))  # Vali ikki postda yozgan, bir marta sanaladi
        self.assertEqual(s["by_day"], {"2026-12-22": 2})
        self.assertEqual([(p["id"], p["leads"], p["per_100_views"]) for p in s["posts"]], [(1, 2, 0.2)])

    def test_unanswered_and_own_reply(self):
        posts = self.posts(1)
        s = self.summary(self.load({1: comment(10, "Ali", "+") + comment(11, "Ali", "javob yo'qmi", reply=10)}, posts), posts)
        self.assertEqual((s["total"], s["waiting"]), (1, 1))

    def test_period_uses_local_day(self):
        posts = self.posts(1)
        data = self.load({1: comment(10, "Ali", "+", at="2026-12-22T20:30:00+00:00")}, posts)  # Toshkentda 23-dekabr
        self.assertEqual(self.summary(data, posts, end="2026-12-22")["total"], 0)
        self.assertEqual(self.summary(data, posts)["by_day"], {"2026-12-23": 1})

    def test_no_names_in_store(self):
        posts = self.posts(1)
        self.load({1: comment(10, "Alijon Valiyev", "+ telefonim 901234567", user="alijon_v")}, posts)
        saved = json.dumps(self.redis.data, ensure_ascii=False, default=str)
        self.assertIn("leads", saved)
        for secret in ("Alijon", "alijon_v", "901234567"):
            self.assertNotIn(secret, saved)

    def test_page_without_authors_keeps_known_people(self):
        posts = self.posts(1)
        named = comment(10, "Ali", "+") + comment(11, "Ali", "+") + comment(12, "Vali", "+")
        self.load({1: named}, posts)
        blank = comment(10, "", "+") + comment(11, "", "+") + comment(12, "", "+") + comment(13, "", "+")
        data = self.load({1: blank}, posts, min_fetched=9e9)
        s = self.summary(data, posts)
        self.assertEqual((s["total"], s["unnamed"]), (3, 1))
        data = self.load({1: named + comment(13, "Vali", "+")}, posts, min_fetched=9e9)
        self.assertEqual(self.summary(data, posts)["total"], 2)

    def test_failed_posts_and_refresh_rules(self):
        posts = self.posts(1, 2) | self.posts(3, day="2026-12-01")
        data = self.load({1: comment(10, "Ali", "+"), 2: None, 3: ""}, posts)
        self.assertEqual(data["missing"], {2})
        data = self.load({1: None, 2: "", 3: ""}, posts, min_fetched=9e9)
        self.assertEqual(sorted(self.asked), [1, 2])  # eski post kuniga bir marta
        self.assertEqual((data["missing"], data["stale"]), (set(), {1}))
        self.assertEqual(self.summary(data, posts)["total"], 1)

    def test_block_never_shows_zero_when_unknown(self):
        from telegram_analiz.report import render_leads_block
        self.assertIn("lidlar soni noma'lum", render_leads_block(None, None, None, None, 0))

    def test_daily_report_line(self):
        from telegram_analiz.daily import build_text
        data = DailyReportTests.DATA | {"leads": {"total": 7, "waiting": 2, "partial": False}}
        self.assertIn('Lidlar ("+" yozganlar): <b>7</b> · javobsiz 2', build_text(data, []))
        self.assertNotIn("Lidlar", build_text(data | {"leads": {"total": 0, "waiting": 0, "partial": True}}, []))


class DoorTests(unittest.TestCase):
    RAW = {"member_events": [{"u": "h1", "t": "join", "at": "2026-12-26T08:00:00+00:00", "n": "@ali"},
                             {"u": "h2", "t": "leave", "at": "2026-12-26T09:00:00+00:00"}]}

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("door_api", Path(__file__).parent.parent / "api" / "door.py")
        self.api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.api)
        self.env = dict(os.environ)
        os.environ["LOGIN_KEY"] = "maxfiy"

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)

    def now(self):
        from datetime import datetime, timezone
        return datetime(2026, 12, 26, 12, tzinfo=timezone.utc)

    def test_names_leave_shared_data(self):
        from telegram_analiz import door
        raw = json.loads(json.dumps(self.RAW))
        data = door.pop_names(raw)
        self.assertNotIn("@ali", json.dumps(raw))
        view = door.public_view(data, False, now=self.now())
        self.assertEqual((view["joined"], view["left"], view["events"][0]["t"]), (1, 1, "leave"))
        self.assertNotIn("@ali", json.dumps(view))
        self.assertIn("@ali", json.dumps(door.public_view(data, True, now=self.now())))

    def test_last_24_hours_and_bot_events_after_the_log(self):
        from telegram_analiz import door
        data = {"until": "2026-12-26T10:00:00+00:00", "events": [
            {"t": "join", "at": "2026-12-26T09:59:00+00:00", "n": "@a"}, {"t": "leave", "at": "2026-12-25T11:59:00+00:00", "n": "@eski"}]}
        feed = [{"t": "join", "at": "2026-12-26T11:00:00+00:00", "n": "@yangi"}, {"t": "join", "at": "2026-12-26T09:59:00+00:00", "n": "@a"}]
        view = door.public_view(data, True, feed, True, now=self.now())
        self.assertEqual([e["n"] for e in view["events"]], ["@yangi", "@a"])  # eskisi yo'q, takror yo'q
        self.assertEqual((view["joined"], view["left"], view["live"]), (2, 0, True))

    def test_counts_for_24_12_and_1_hours(self):
        from telegram_analiz import door
        data = {"until": "2026-12-26T12:00:00+00:00", "events": [
            {"t": "join", "at": "2026-12-26T11:30:00+00:00", "n": "@a"}, {"t": "leave", "at": "2026-12-26T11:00:00+00:00"},
            {"t": "join", "at": "2026-12-26T10:59:59+00:00"}, {"t": "join", "at": "2026-12-25T23:59:00+00:00"}]}
        view = door.public_view(data, False, now=self.now())
        self.assertEqual(view["windows"], {"24": [3, 1], "12": [2, 1], "1": [1, 1]})
        page = door.render()
        for label in ("24 soat", "12 soat", "1 soat"):
            self.assertIn(f">{label}</button>", page)

    def test_bot_reports_channel_changes(self):
        from telegram_analiz import bot, door
        from telegram_analiz.history import HistoryStore, JSONStore

        def update(old, new, chat="Junior_ITacademy", key="chat_member", **user):
            return {key: {"chat": {"username": chat}, "date": 1766743200, "old_chat_member": {"status": old},
                          "new_chat_member": {"status": new, "user": user}}}
        event = bot.member_event(update("left", "member", username="ali"), "junior_ITacademy")
        self.assertEqual((event["t"], event["n"]), ("join", "@ali"))
        self.assertEqual(bot.member_event(update("member", "left", first_name="Vali"), "junior_ITacademy")["n"], "Vali")
        self.assertIsNone(bot.member_event(update("member", "administrator", username="a"), "junior_ITacademy"))
        self.assertIsNone(bot.member_event(update("left", "member", chat="boshqa", username="a"), "junior_ITacademy"))
        store = JSONStore(HistoryStore("https://x", "t", opener=FakeRedis()))
        self.assertEqual(door.load_feed(store, "junior_ITacademy"), ([], False))
        door.push(store, "junior_ITacademy", bot.member_event(update("left", "administrator", key="my_chat_member"), "junior_ITacademy"))
        self.assertEqual(door.load_feed(store, "junior_ITacademy"), ([], True))
        door.push(store, "junior_ITacademy", event)
        door.push(store, "junior_ITacademy", {"t": "off", "at": "2026-12-26T11:00:00+00:00"})
        self.assertEqual(door.load_feed(store, "junior_ITacademy"), ([event], False))

    def test_webhook_stores_member_event(self):
        import importlib.util
        from telegram_analiz import bot, daily, door
        from telegram_analiz.history import HistoryStore, JSONStore
        spec = importlib.util.spec_from_file_location("bot_api2", Path(__file__).parent.parent / "api" / "bot.py")
        api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(api)
        store = JSONStore(HistoryStore("https://x", "t", opener=FakeRedis()))
        store.set(daily.CONFIG_KEY, {"token": "5:x"})
        body = json.dumps({"chat_member": {"chat": {"username": "junior_ITacademy"}, "date": 1766743200, "old_chat_member": {"status": "left"},
                                           "new_chat_member": {"status": "member", "user": {"username": "ali"}}}}).encode()
        self.assertEqual(api.handle_post({}, body, env={}, store=store)[0], 403)
        header = {"X-Telegram-Bot-Api-Secret-Token": bot.webhook_secret("5:x")}
        self.assertEqual(api.handle_post(header, body, env={}, store=store)[1]["action"], "join")
        self.assertEqual(door.load_feed(store, "junior_ITacademy")[0][0]["n"], "@ali")

    def test_secret_links_stay_out_of_logs(self):
        import importlib.util
        import io
        from unittest import mock
        for path in sorted((Path(__file__).parent.parent / "api").glob("*.py")):
            spec = importlib.util.spec_from_file_location("log_" + path.stem, path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            h = mod.handler.__new__(mod.handler)
            h.command, h.path, h.client_address = "GET", "/api/x?key=MAXFIY&open=MAXFIY", ("127.0.0.1", 1)
            with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
                h.log_request(200)
            self.assertIn("/api/x", err.getvalue(), path.name)
            self.assertNotIn("MAXFIY", err.getvalue(), path.name)

    def test_scenes_play_without_buttons(self):
        from telegram_analiz import door
        card = door.render({"net": 1, "goal": 50, "at": "", "posts": None})
        self.assertEqual([card.count(f"data-m='{m}'") for m in ("door", "tree", "room")], [1, 1, 1])
        self.assertNotIn("dr-stop", card + door.CSS)
        self.assertEqual(card.split("<script")[0].count("<div"), card.split("<script")[0].count("</div>"))

    def test_scene_numbers(self):
        from datetime import date, datetime
        from telegram_analiz.loader import Message
        mod = _load_api()
        entry = {"raw": {"followers": {"current": 6080}}, "data_at": 1766743200}
        self.assertEqual({k: mod.scene_base(entry, 5870, 1.2)[k] for k in ("net", "goal", "posts")}, {"net": 210, "goal": 590, "posts": 1.2})
        self.assertNotIn("net", mod.scene_base({"raw": None}, 5870, None))

        def post(i, day, views):
            return Message(id=i, date=datetime.fromisoformat(day + "T10:00:00"), sender="K", sender_id="k", text="x", kind="message",
                           views=views, link="")
        posts = [post(1, "2026-12-26", 5), post(2, "2026-12-22", 600), post(3, "2026-12-20", 600), post(6, "2026-12-25", 9), post(4, "2026-12-10", 1000), post(5, "2026-12-09", 1400)]
        self.assertEqual(mod.views_ratio(posts, date(2026, 12, 26)), 0.5)
        self.assertIsNone(mod.views_ratio(posts[:3], date(2026, 12, 26)))

    def test_only_owner_link_unlocks_names(self):
        from telegram_analiz import door
        token = door.names_token("maxfiy")
        self.assertNotIn("maxfiy", token)
        self.assertEqual(self.api.handle({"open": ["x"]}, "")[0], 403)
        status, _, headers = self.api.handle({"open": [token]}, "")
        self.assertEqual((status, headers["Location"]), (302, "/"))
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertFalse(self.api.handle({}, "jr_names=x")[1]["names"])
        self.assertTrue(self.api.handle({}, f"a=b; jr_names={token}")[1]["names"])
        os.environ.pop("LOGIN_KEY")
        self.assertFalse(self.api.handle({}, "jr_names=")[1]["names"])

    def test_display_name(self):
        from types import SimpleNamespace as N
        from telegram_analiz.admin_stats import display_name
        self.assertEqual(display_name(N(username="ali", first_name="A")), "@ali")
        self.assertEqual(display_name(N(username=None, first_name="Ali", last_name="Valiyev")), "Ali Valiyev")
        self.assertIsNone(display_name(N(deleted=True, username=None)))


if __name__ == "__main__":
    unittest.main()


def _load_api():
    import importlib.util
    spec = importlib.util.spec_from_file_location("api_analyze", Path(__file__).parent.parent / "api" / "analyze.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class VercelFunctionTests(unittest.TestCase):
    def setUp(self):
        self.mod = _load_api()
        self.page = (FIX / "channel_page.html").read_text(encoding="utf-8")
        self.calls = []

        def fake_fetch(channel, before, timeout=10):
            self.calls.append(before)
            return self.page if before is None else ""

        self.mod.fetch_page = fake_fetch

    def test_dashboard_html(self):
        status, ctype, body, headers = self.mod.run({"preset": ["all"]})
        self.assertEqual(status, 200)
        self.assertRegex(headers["Cache-Control"], r"s-maxage=\d+$")
        self.assertIn("data-next=", body)
        self.assertEqual(self.mod.DEFAULT_CHANNEL, "junior_ITacademy")
        self.assertIn("Junior: Telegram", body)
        self.assertIn("↻</i> Yangilash", body)
        self.assertEqual(body.count("id='door'"), 0)  # admin statistikasi ulanmagan
        import html as _h
        text = _h.unescape(body)
        for label in ("Bugun", "Kecha", "7 kun", "14 kun", "30 kun", "Shu oy", "O'tgan oy",
                      "O'tgan oyda shu sana", "Oyni tanlang", "Ko'rsatish"):
            self.assertIn(label, text)
        self.assertEqual(body.count("class='pill on'"), 0)  # "all" tugmalar orasida yo'q
        # Oy va sana oralig'i bitta tugma ichida; alohida maydonlar yo'q
        self.assertEqual(body.count("id='dp-btn'"), 1)
        self.assertNotIn("type='date'", body)
        self.assertNotIn("<select id='t-month'", body)
        self.assertNotIn("<h1>Test Academy", body)
        # "Asosiy" va "Tavsiyalar" bo'limlari; tavsiyalar asosiy qismda takrorlanmaydi
        self.assertIn("id='tab-main'", body)
        self.assertIn("id='tab-tips'", body)
        main_part = body.split("<section id='p-main'")[1].split("</section>")[0]
        tips_part = body.split("<section id='p-tips'")[1].split("</section>")[0]
        self.assertNotIn("<h2>Tavsiyalar</h2>", main_part)
        self.assertIn("<h2>Tavsiyalar</h2>", tips_part)
        self.assertEqual(self.mod.run({"channel": ["a b"]})[0], 400)
        self.assertEqual(self.mod.slot_start(300 * 5 + 7), 300 * 5)

    def test_period_picker_sends_only_the_active_period(self):
        def sent(query):
            body = self.mod.run(query)[2]
            fields = re.findall(r"<input type='hidden' id='t-(\w+)' name='\w+' value='([^']*)'( disabled)?>", body)
            self.assertEqual([f[0] for f in fields], ["preset", "month", "from", "to"])
            return {k: v for k, v, off in fields if not off}, re.search(r"class='dp-label'>([^<]*)", body)[1]
        self.assertEqual(sent({"month": ["2026-10"]}), ({"month": "2026-10"}, "2026 oktabr"))
        self.assertEqual(sent({"from": ["2026-10-01"], "to": ["2026-10-03"]})[0],
                         {"from": "2026-10-01", "to": "2026-10-03"})
        self.assertEqual(sent({"preset": ["7"]})[0], {"preset": "7"})

    def test_type_menu_keeps_the_period(self):
        import html as _h
        body = self.mod.run({"from": ["2026-10-01"], "to": ["2026-10-03"], "type": ["photo"]})[2]
        menu = _h.unescape(body.split("id='tp-pop'")[1].split("</div>")[0])
        links = re.findall(r"<a href='([^']+)'( aria-current='true')?>", menu)
        queries = [parse_qs(urlparse(u).query) for u, _ in links]
        self.assertTrue(all(q["from"] == ["2026-10-01"] and q["to"] == ["2026-10-03"] for q in queries))
        self.assertNotIn("type", queries[0])  # "Barcha turlar"
        self.assertEqual([q["type"] for q, (_, cur) in zip(queries, links) if cur], [["photo"]])
        self.assertIn("<input type='hidden' name='type' value='photo'>", body)  # davr almashsa ham tur qoladi

    def test_charts_have_both_views_and_safe_data(self):
        from telegram_analiz import charts
        card = charts.chart_card("k", "Sarlavha", ["01.12", "02.12"], [charts.series("</script><b>", [1, None])])
        self.assertIn("Chiziqli", card)
        self.assertIn("Ustunli", card)
        self.assertEqual(card.count("</script>"), 1)
        spec = json.loads(re.search(r"<script type='application/json'>(.*?)</script>", card)[1])
        self.assertEqual(spec["s"][0]["v"], [1, None])
        self.assertEqual(charts.chart_card("k", "Bo'sh", ["1"], [charts.series("x", [None])]), "")

    def test_json_and_cache(self):
        status, _, body, _ = self.mod.run({"from": ["2026-10-01"], "to": ["2026-10-03"], "format": ["json"]})
        data = json.loads(body)
        self.assertEqual(data["channel"]["total_views"], 5410)
        self.assertEqual(data["filters"]["compare"], {"from": "2026-09-28", "to": "2026-09-30", "available": True})
        self.assertEqual(data["compare"]["totals"]["messages"], 0)
        n = len(self.calls)
        self.mod.run({"month": ["2026-10"], "type": ["poll"], "format": ["json"]})
        self.assertEqual(len(self.calls), n, "keshdan olinishi kerak")
        # "Yangilash": qaytadan yig'adi va ?v=<olingan vaqt> ga yo'naltiradi
        status, _, _, headers = self.mod.run({"preset": ["7"], "refresh": ["123"], "v": ["1"]})
        self.assertEqual(status, 302)
        self.assertGreater(len(self.calls), n)
        loc = headers["Location"]
        self.assertIn("preset=7", loc)
        self.assertNotIn("refresh", loc)
        v = int(parse_qs(urlparse(loc).query)["v"][0])
        n = len(self.calls)
        _, _, body, _ = self.mod.run({"preset": ["14"], "v": [str(v)]})
        self.assertEqual(len(self.calls), n, "shu v uchun yangi kesh ishlatiladi")
        self.assertIn(f"v={v}", body)  # tugmalar v ni olib yuradi
        # kesh "v" dan eski bo'lsa — qayta yig'iladi
        self.mod._CACHE[("junior_ITacademy", "+5")]["fetched"] = v - 5
        self.mod.run({"preset": ["14"], "v": [str(v)]})
        self.assertGreater(len(self.calls), n)
        # yangi 5 daqiqalik oraliq boshlansa — qayta yig'iladi
        n = len(self.calls)
        self.mod._CACHE[("junior_ITacademy", "+5")]["fetched"] -= 1300
        self.mod.run({"preset": ["14"]})
        self.assertGreater(len(self.calls), n)

    def test_dashboard_with_comparison(self):
        status, _, body, _ = self.mod.run({"from": ["2026-10-01"], "to": ["2026-10-03"]})
        self.assertEqual(status, 200)
        self.assertIn("class='d", body)  # KPI ostida o'zgarish qatori
        self.assertIn("solishtirish <b>", body)
        self.assertIn("id='p-tips'", body)

    def test_filters(self):
        _, _, body, _ = self.mod.run({"month": ["2026-10"], "type": ["poll"], "format": ["json"]})
        data = json.loads(body)
        self.assertEqual(data["filters"]["posts_shown"], 1)
        self.assertEqual(data["channel"]["total_views"], 2100)
        status, _, body, _ = self.mod.run({"preset": ["all"], "type": ["text"]})
        self.assertEqual(status, 200)
        self.assertIn("Postlar topilmadi", body)


class FilterTests(unittest.TestCase):
    def setUp(self):
        from telegram_analiz.loader import Chat
        posts, info = parse_page((FIX / "channel_page.html").read_text(encoding="utf-8"), "test_academy", parse_tz("UTC"))
        self.chat = Chat("Test Academy", "public_channel", None, posts, "test_academy", None, info["subscribers"])

    def test_parse_filters(self):
        from telegram_analiz.filters import parse_filters
        f = parse_filters("30")
        self.assertEqual((f.period, f.types), ("30", []))
        self.assertEqual(parse_filters("bogus").period, "all")
        f = parse_filters("7", "2026-10-03", "2026-10-01", ["all", "photo", "photo"])
        self.assertEqual(f.period, "custom")
        self.assertEqual((str(f.date_from), str(f.date_to)), ("2026-10-01", "2026-10-03"))
        self.assertEqual(f.types, ["photo"])

    def test_apply_period_and_type(self):
        from datetime import date
        from telegram_analiz.filters import apply_filters, coverage_warning, parse_filters, type_options
        today = date(2026, 10, 3)
        ids = lambda f: [m.id for m in apply_filters(self.chat, f, today).messages]
        self.assertEqual(ids(parse_filters("all")), [101, 102, 103, 104])
        self.assertEqual(ids(parse_filters(None, "2026-10-02", "2026-10-02")), [102])
        self.assertEqual(ids(parse_filters("all", types=["text"])), [])
        self.assertEqual(ids(parse_filters("all", types="poll")), [103])
        self.assertEqual(ids(parse_filters("7", types=["photo", "video_file"])), [101, 102])
        self.assertIsNotNone(coverage_warning(self.chat, parse_filters("30"), today))
        self.assertIsNone(coverage_warning(self.chat, parse_filters("all"), today))
        self.assertEqual({k for k, _, _ in type_options(self.chat)}, {"photo", "video_file", "poll", "unsupported"})

    def test_presets_and_comparison(self):
        from datetime import date
        from telegram_analiz.filters import format_range, parse_filters, shift_month
        today = date(2026, 11, 3)
        f = parse_filters("this_month")
        self.assertEqual(f.bounds(today), (date(2026, 11, 1), today))
        self.assertEqual(f.comparison(today), (date(2026, 10, 1), date(2026, 10, 3)))
        self.assertEqual(format_range(*f.bounds(today), today), "1–3-noy")
        self.assertEqual(format_range(*f.comparison(today), today), "1–3-okt")
        for day, expected in ((date(2027, 1, 1), (date(2026, 12, 1), date(2026, 12, 1))),      # yil almashdi
                              (date(2027, 3, 30), (date(2027, 2, 1), date(2027, 2, 28))),      # qisqa fevral
                              (date(2026, 12, 31), (date(2026, 11, 1), date(2026, 11, 30))),
                              (date(2026, 11, 30), (date(2026, 10, 1), date(2026, 10, 31)))):  # oy tugadi: butun oy
            self.assertEqual(f.comparison(day), expected)
            self.assertEqual(parse_filters(None, month=f"{day:%Y-%m}").comparison(day), expected)  # ro'yxatdan tanlansa ham
        f = parse_filters("7")
        self.assertEqual(f.comparison(today), (date(2026, 10, 21), date(2026, 10, 27)))
        f = parse_filters("yesterday")
        self.assertEqual(f.bounds(today), (date(2026, 11, 2), date(2026, 11, 2)))
        f = parse_filters(None, month="2026-09")
        self.assertEqual(f.bounds(today), (date(2026, 9, 1), date(2026, 9, 30)))
        self.assertEqual(f.comparison(today), (date(2026, 8, 1), date(2026, 8, 31)))
        f = parse_filters("last_month")
        self.assertEqual(f.bounds(today), (date(2026, 10, 1), date(2026, 10, 31)))
        self.assertEqual(shift_month(date(2026, 3, 31)), date(2026, 2, 28))
        self.assertEqual(format_range(date(2026, 10, 28), date(2026, 11, 3), today), "28-okt – 3-noy")
        self.assertEqual(format_range(date(2025, 12, 1), date(2025, 12, 1), today), "1-dek 2025")
        # aniq sana oy va presetdan ustun
        self.assertEqual(parse_filters("7", "2026-10-01", None, month="2026-09").period, "custom")


def _fake_admin_stats():
    """Telegram stats.getBroadcastStats grafik formatidagi sun'iy ma'lumot (2026-09-28 — 2026-11-01)."""
    from datetime import date, datetime, timedelta, timezone
    days = [date(2026, 9, 28) + timedelta(days=i) for i in range(35)]
    xs = [int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000) for d in days]
    joined = [10 + (i % 5) for i in range(35)]
    left = [4 + (i % 3) for i in range(35)]
    total, totals = 5000, []
    for j, lft in zip(joined, left):
        total += j - lft
        totals.append(total)
    return {
        "channel": "@test_academy",
        "graphs": {
            "growth_graph": {"columns": [["x", *xs], ["y0", *totals]], "names": {"y0": "Total followers"}},
            "followers_graph": {"columns": [["x", *xs], ["y0", *joined], ["y1", *left]],
                                "names": {"y0": "Joined", "y1": "Left"}},
        },
        "enabled_notifications": {"part": 30, "total": 100},
    }, days, joined, left, totals


class AdminStatsTests(unittest.TestCase):
    def test_month_summary(self):
        from datetime import date
        from telegram_analiz.admin_stats import daily_series, month_summary, parse_month
        raw, days, joined, left, totals = _fake_admin_stats()
        series = daily_series(raw)
        self.assertEqual(len(series), 35)
        start, end = parse_month("2026-10")
        s = month_summary(series, start, end)
        oct_idx = [i for i, d in enumerate(days) if d.month == 10]
        self.assertTrue(s["complete"])
        self.assertEqual(s["start_total"], totals[oct_idx[0] - 1])  # 30-sentabr oxiridagi son
        self.assertFalse(s["start_estimated"])
        self.assertEqual(s["end_total"], totals[oct_idx[-1]])
        self.assertEqual(s["joined"], sum(joined[i] for i in oct_idx))
        self.assertEqual(s["left"], sum(left[i] for i in oct_idx))
        self.assertEqual(s["total_change"], s["joined"] - s["left"])
        self.assertEqual(s["mismatch"], 0)
        self.assertEqual(len(s["days"]), 31)
        self.assertEqual(parse_month(None, date(2026, 11, 2)), (date(2026, 10, 1), date(2026, 10, 31)))
        with self.assertRaises(ExportError):
            month_summary(series, *parse_month("2025-01"))
        with self.assertRaises(ExportError):
            parse_month("oktabr")

    def test_partial_month_and_estimated_start(self):
        from telegram_analiz.admin_stats import daily_series, month_summary, parse_month
        raw, days, joined, left, totals = _fake_admin_stats()
        s = month_summary(daily_series(raw), *parse_month("2026-11"))
        self.assertFalse(s["complete"])
        self.assertEqual(s["to"], "2026-11-01")
        s = month_summary(daily_series(raw), *parse_month("2026-09"))
        self.assertTrue(s["start_estimated"])
        self.assertEqual(s["start_total"], totals[0] - (joined[0] - left[0]))

    def test_cli_from_json(self):
        from telegram_analiz.admin_stats import main as admin_main
        raw, *_ = _fake_admin_stats()
        with tempfile.TemporaryDirectory() as d:
            src, out_html, out_json = Path(d) / "raw.json", Path(d) / "o.html", Path(d) / "o.json"
            src.write_text(json.dumps(raw), encoding="utf-8")
            self.assertEqual(admin_main(["--from-json", str(src), "--month", "2026-10",
                                         "--html", str(out_html), "--json", str(out_json)]), 0)
            page = out_html.read_text(encoding="utf-8")
            self.assertIn("Oy boshida", page)
            self.assertIn("<svg", page)
            self.assertEqual(json.loads(out_json.read_text(encoding="utf-8"))["month"], "2026-10")
            self.assertEqual(admin_main(["--from-json", str(src), "--month", "2024-01"]), 1)


class FakeRedis:
    """Upstash REST API'ga o'xshatilgan soxta server (urllib opener o'rniga)."""

    def __init__(self):
        self.data = {}

    def __call__(self, request, timeout=None):
        import io
        cmd = json.loads(request.data.decode("utf-8"))
        if cmd[0] == "HSET":
            h = self.data.setdefault(cmd[1], {})
            for k, v in zip(cmd[2::2], cmd[3::2]):
                h[k] = v
            result = len(cmd[2:]) // 2
        elif cmd[0] == "HGETALL":
            result = [x for kv in self.data.get(cmd[1], {}).items() for x in kv]
        elif cmd[0] == "SET":
            if "NX" in cmd[3:] and cmd[1] in self.data:
                result = None
            else:
                self.data[cmd[1]] = cmd[2]
                result = "OK"
        elif cmd[0] == "GET":
            result = self.data.get(cmd[1])
        elif cmd[0] == "HMGET":
            h = self.data.get(cmd[1], {})
            result = [h.get(k) for k in cmd[2:]]
        elif cmd[0] == "HINCRBY":
            h = self.data.setdefault(cmd[1], {})
            h[cmd[2]] = str(int(h.get(cmd[2], 0)) + int(cmd[3]))
            result = int(h[cmd[2]])
        elif cmd[0] == "LPUSH":
            self.data.setdefault(cmd[1], []).insert(0, cmd[2])
            result = len(self.data[cmd[1]])
        elif cmd[0] == "LTRIM":
            self.data[cmd[1]] = self.data.get(cmd[1], [])[int(cmd[2]):int(cmd[3]) + 1]
            result = "OK"
        elif cmd[0] == "LRANGE":
            result = self.data.get(cmd[1], [])
        elif cmd[0] == "DEL":
            result = int(self.data.pop(cmd[1], None) is not None)
        else:
            result = None

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        return R(json.dumps({"result": result}).encode())


class FollowersTests(unittest.TestCase):
    def test_history_store_roundtrip_and_merge(self):
        from datetime import date
        from telegram_analiz.history import HistoryStore, merge, store_from_env
        fake = FakeRedis()
        store = HistoryStore("https://x.upstash.io", "t", opener=fake)
        store.save("@Junior_Academy", {date(2026, 10, 1): {"total": 6000, "joined": 5, "left": 2}})
        loaded = store.load("junior_academy")
        self.assertEqual(loaded, {date(2026, 10, 1): {"total": 6000, "joined": 5, "left": 2}})
        merged = merge(loaded, {date(2026, 10, 1): {"total": 6001, "joined": None, "left": 3},
                                date(2026, 10, 2): {"total": 6004, "joined": 4, "left": 1}})
        self.assertEqual(merged[date(2026, 10, 1)], {"total": 6001, "joined": 5, "left": 3})
        self.assertEqual(len(merged), 2)
        self.assertIsNone(store_from_env({}))
        self.assertIsNotNone(store_from_env({"KV_REST_API_URL": "u", "KV_REST_API_TOKEN": "t"}))
        s2 = store_from_env({"STORAGE_REST_API_URL": "https://s", "STORAGE_REST_API_TOKEN": "t2"})
        self.assertEqual((s2.url, s2.token), ("https://s", "t2"))
        self.assertIsNone(store_from_env({"STORAGE_REST_API_URL": "https://s"}))

    def _api(self, configured=True, fail=False):
        from unittest import mock
        mod = _load_api()
        page = (FIX / "channel_page.html").read_text(encoding="utf-8")
        mod.fetch_page = lambda channel, before, timeout=10: page if before is None else ""
        raw, *_ = _fake_admin_stats()
        raw["followers"] = {"current": 5237.0, "previous": 5292.0}  # Telegram kasr son beradi
        raw["views_per_post"] = {"current": 1000, "previous": 1408}
        xs = raw["graphs"]["followers_graph"]["columns"][0]
        raw["graphs"]["new_followers_by_source_graph"] = {
            "columns": [xs, ["y0", *[2] * (len(xs) - 1)], ["y1", *[1] * (len(xs) - 1)]],
            "names": {"y0": "Search", "y1": "Channels"}}

        def fake_fetch(channel, media_ids=None):
            if fail:
                raise RuntimeError("tarmoq xatosi")
            return raw
        mod.fetch_admin = fake_fetch
        env = {"TG_API_ID": "1", "TG_API_HASH": "h", "TG_SESSION": "s" * 100} if configured else {}
        return mod, mock.patch.dict(os.environ, env, clear=False), raw

    def test_not_configured(self):
        mod, env, _ = self._api(configured=False)
        with env:
            for k in ("TG_API_ID", "TG_API_HASH", "TG_SESSION"):
                os.environ.pop(k, None)
            _, _, body, _ = mod.run({"month": ["2026-10"]})
        self.assertIn("hali ulanmagan", body)

    def test_followers_block(self):
        mod, env, raw = self._api()
        with env:
            _, _, body, _ = mod.run({"month": ["2026-10"]})
            _, _, js, _ = mod.run({"month": ["2026-10"], "format": ["json"]})
        f = json.loads(js)["followers"]
        self.assertEqual(f["from"], "2026-10-01")
        self.assertIsNotNone(f["start_total"])
        self.assertEqual(f["total_change"], f["joined"] - f["left"])
        import html as _h
        text = _h.unescape(body)
        for label in ("Obunachilar", "Oy boshida", "Qo'shildi", "Chiqib ketdi", "Sof o'zgarish",
                      "Bildirishnoma yoqilgan", "Post boshiga ko'rish", "Har kuni qo'shilgan va chiqib ketgan",
                      "Kunlar bo'yicha jadval", "Yangi obunachilar qayerdan keldi", "Qidiruv"):
            self.assertIn(label, text)
        self.assertNotIn("−55 (1.04%)", text)  # Telegram'ning 7 kunligi davr o'zgarishi bilan adashtirmasin
        self.assertIn("Telegram'ning o'z hisobi", text.split("id='more-posts'")[1])
        self.assertIn("obunachilar <b>5 237</b>", text)  # tepadagi son ham kartochkadagidek
        main_part = body.split("<section id='p-main'")[1]
        self.assertLess(main_part.index("class='followers'"), main_part.index("<h2 class='sec'>Postlar</h2>"))

    def test_admin_error_does_not_break_dashboard(self):
        mod, env, _ = self._api(fail=True)
        with env:
            status, _, body, _ = mod.run({"month": ["2026-10"]})
        self.assertEqual(status, 200)
        self.assertIn("Telegram statistikasini olib bo", body)
        self.assertIn("id='tab-tips'", body)


class PostImpactTests(unittest.TestCase):
    def posts(self):
        from datetime import datetime
        from telegram_analiz.loader import Message
        return [Message(1, datetime(2026, 12, 24, 10), "k", "k", "eski", "message", "photo", views=1000),
                Message(2, datetime(2026, 12, 26, 10), "k", "k", "<b>yangi</b>", "message", "video_file", views=500, link="https://t.me/k/2"),
                Message(3, datetime(2026, 12, 27, 18), "k", "k", "", "message", "album", views=None)]

    def rows(self):
        from datetime import date, datetime, timezone
        from telegram_analiz import impact
        from telegram_analiz.scraper import parse_tz
        members = {"xesh1": {"j": ["2026-12-26T05:00:00+00:00", "2026-12-27T14:00:00+00:00"], "l": ["2026-12-27T05:00:01+00:00"]},
                   "xesh2": {"j": ["2026-12-26T04:59:59+00:00", "2026-12-27T05:00:00+00:00"], "l": ["2026-12-26T08:00:00+00:00"]}}
        series = {date(2026, 12, 24): {"joined": 50, "left": 20}, date(2026, 12, 26): {"joined": 2, "left": 1},
                  date(2026, 12, 27): {"joined": 2, "left": 1}}
        return impact.compute(self.posts(), members, series, {2: {"leads": 5}}, parse_tz("+5"),
                              datetime(2026, 12, 27, 15, tzinfo=timezone.utc))

    def test_joins_leaves_and_leads_within_24_hours(self):
        new, mid, old = self.rows()
        self.assertEqual((mid["joined"], mid["left"], mid["leads"], mid["per_100_views"], mid["partial"]), (2, 1, 5, 1.0, False))
        self.assertEqual((new["joined"], new["left"], new["leads"], new["partial"]), (1, 0, 0, True))
        self.assertEqual((old["joined"], old["left"]), (None, None))  # jurnal bu kunni to'liq ko'rmagan
        self.assertEqual((mid["type"], new["type"]), ("Video", "Albom"))

    def test_table_hides_member_hashes_and_escapes_text(self):
        from telegram_analiz import impact
        page = impact.render(self.rows())
        self.assertNotIn("xesh", page)
        self.assertNotIn("<b>yangi", page)
        self.assertIn("hozircha", page)
        self.assertNotIn("class='im-more'", page)
        self.assertEqual(impact.render([]), "")
        self.assertIn("Yana 5 ta postni", impact.render(self.rows()[:1] * 20))

    def test_hidden_post_types_are_asked_once(self):
        from telegram_analiz import post_media
        from telegram_analiz.history import HistoryStore, JSONStore
        js = JSONStore(HistoryStore("https://x", "t", opener=FakeRedis()))
        posts = {m.id: m for m in self.posts()}
        posts[1].media_type = posts[3].media_type = "unsupported"
        self.assertEqual(post_media.wanted(js, "junior_ITacademy"), [])
        self.assertEqual(post_media.apply(js, "junior_ITacademy", posts), 0)
        self.assertEqual(post_media.wanted(js, "junior_ITacademy"), [3, 1])
        post_media.save(js, "junior_ITacademy", {"3": {"media": "video_file", "text": "Asl matn"}, "1": {"media": None, "text": "x"}})
        self.assertEqual(post_media.wanted(js, "junior_ITacademy"), [])
        self.assertEqual(post_media.apply(js, "junior_ITacademy", posts), 2)
        self.assertEqual((posts[3].media_type, posts[3].text, posts[1].media_type, posts[1].text), ("video_file", "Asl matn", None, "eski"))
        posts[1].media_type, posts[1].text = "unsupported", ""
        post_media.save(js, "junior_ITacademy", {"1": {"media": None, "text": ""}})
        post_media.apply(js, "junior_ITacademy", posts)
        self.assertEqual(posts[1].media_type, "other")

    def test_telegram_message_kinds(self):
        import asyncio
        from datetime import datetime, timezone
        from types import SimpleNamespace as N
        from telegram_analiz import admin_stats

        def media(name):
            return type(name, (), {})()
        when = datetime(2026, 12, 26, tzinfo=timezone.utc)
        found = [N(id=1, date=when, message="havola", media=media("MessageMediaWebPage"), photo=object()),
                 N(id=2, date=when, message="", media=media("MessageMediaDocument"), video=object()),
                 N(id=3, date=when, message="", media=media("MessageMediaPhoto"), photo=object(), grouped_id=7),
                 N(id=4, date=when, message="", media=media("MessageMediaGiveaway")), None]

        class Client:
            async def get_messages(self, entity, ids):
                return found
        out = asyncio.run(admin_stats._post_media(Client(), None, [1, 2, 3, 4, 5]))
        self.assertEqual([out[k]["media"] for k in "12345"], [None, "video_file", "album", "other", "other"])


class PlanTests(unittest.TestCase):
    def test_clean_items_and_progress(self):
        from datetime import date
        from telegram_analiz import plan
        items = plan.clean_items([{"metric": "joined", "plan": "10 000"},
                                  {"metric": "custom", "name": " Sifatli lidlar ", "plan": "120", "actual": "37"}])
        self.assertEqual(items, [{"metric": "joined", "name": "", "plan": 10000},
                                 {"metric": "custom", "name": "Sifatli lidlar", "plan": 120, "actual": 37}])
        for bad in ([{"metric": "x", "plan": 1}], [{"metric": "custom", "name": "", "plan": 1}],
                    [{"metric": "joined", "plan": ""}], [{"metric": "joined", "plan": "-5"}], "nope",
                    [{"metric": "joined", "plan": 1}] * 21):
            with self.assertRaises(plan.PlanError):
                plan.clean_items(bad)
        today = date(2026, 11, 4)
        self.assertEqual(plan.month_progress(2026, 11, today), {"days_total": 30, "days_elapsed": 4})
        self.assertEqual(plan.month_progress(2026, 10, today)["days_elapsed"], 31)
        self.assertEqual(plan.month_progress(2026, 12, today)["days_elapsed"], 0)
        a = plan.actuals_for_month({"totals": {"messages": 5, "reactions": 9}, "channel": {"total_views": 700, "avg_views": 140}},
                                   {"joined": 300, "left": 50, "total_change": 250, "net": 250, "end_total": 6200})
        self.assertEqual(a, {"leads": None, "posts": 5, "views": 700, "avg_views": 140, "reactions": 9,
                             "joined": 300, "left": 50, "net": 250, "end_total": 6200})
        self.assertIsNone(plan.actuals_for_month(None, None)["joined"])

    def _plan_api(self, env):
        import importlib.util
        from unittest import mock
        spec = importlib.util.spec_from_file_location("api_plan", Path(__file__).parent.parent / "api" / "plan.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fake = FakeRedis()
        from telegram_analiz.history import HistoryStore, JSONStore
        mod._store = lambda: JSONStore(HistoryStore("https://x", "t", opener=fake))
        return mod, mock.patch.dict(os.environ, env, clear=False), fake

    def test_api_plan_roundtrip(self):
        mod, env, fake = self._plan_api({})
        with env:
            os.environ.pop("PLAN_PASSWORD", None)
            st, d = mod.get_plan({"month": ["2026-11"]})
            self.assertEqual((st, d["items"], d["protected"]), (200, [], False))
            body = json.dumps({"month": "2026-11", "items": [{"metric": "joined", "plan": 10000}]}).encode()
            st, d = mod.save_plan(body)
            self.assertEqual((st, d["saved"]), (200, True))
            self.assertIn("tg:junior_academy:plan:2026-11", fake.data)
            st, d = mod.get_plan({"month": ["2026-11"], "channel": ["@junior_academy"]})
            self.assertEqual(d["items"], [{"metric": "joined", "name": "", "plan": 10000}])
            self.assertEqual(mod.get_plan({"month": ["2026-10"]})[1]["items"], [])
            self.assertEqual(mod.save_plan(b"{bad")[0], 400)
            self.assertEqual(mod.save_plan(json.dumps({"month": "x", "items": []}).encode())[0], 400)

    def test_api_plan_password(self):
        mod, env, _ = self._plan_api({"PLAN_PASSWORD": "sir"})
        with env:
            body = {"month": "2026-11", "items": [{"metric": "posts", "plan": 60}]}
            self.assertEqual(mod.save_plan(json.dumps(body).encode())[0], 403)
            self.assertEqual(mod.save_plan(json.dumps(body | {"password": "xato"}).encode())[0], 403)
            self.assertEqual(mod.save_plan(json.dumps(body | {"password": "sir"}).encode())[0], 200)
            self.assertTrue(mod.get_plan({"month": ["2026-11"]})[1]["protected"])

    def test_dashboard_plan_tab(self):
        mod = _load_api()
        page = (FIX / "channel_page.html").read_text(encoding="utf-8")
        mod.fetch_page = lambda channel, before, timeout=10: page if before is None else ""
        _, _, body, _ = mod.run({"month": ["2026-10"]})
        self.assertIn("id='tab-plan'", body)
        self.assertLess(body.index("id='tab-plan'"), body.index("id='tab-tips'"))  # Plan Tavsiyalardan oldin
        ctx = json.loads(body.split("<script type='application/json' id='plan-ctx'>")[1].split("</script>")[0])
        self.assertEqual(ctx["month"], "2026-10")
        self.assertEqual(ctx["actuals"]["posts"], 4)
        self.assertEqual(ctx["actuals"]["views"], 5410)
        self.assertIn("month=2026-09", ctx["prev_href"])
        self.assertTrue(ctx["next_href"].endswith("#plan"))
        _, _, js, _ = mod.run({"month": ["2026-10"], "format": ["json"]})
        self.assertEqual(json.loads(js)["plan_context"]["days_total"], 31)


class FrozenMonthStartTests(unittest.TestCase):
    def test_month_start_does_not_change_when_telegram_revises_history(self):
        from datetime import date
        from unittest import mock
        from telegram_analiz.admin_stats import daily_series
        from telegram_analiz.history import HistoryStore
        mod, env, raw = FollowersTests._api(FollowersTests())
        fake = FakeRedis()
        with env, mock.patch.object(mod.history, "store_from_env", lambda *a: HistoryStore("https://x", "t", opener=fake)):
            _, _, js, _ = mod.run({"month": ["2026-10"], "format": ["json"]})
            first = json.loads(js)["followers"]
            self.assertEqual(first["start_frozen_on"], mod.datetime.now(mod.parse_tz("+5")).date().isoformat())
            self.assertIn("tg:junior_academy:month_start:2026-10", fake.data)

            # Telegram eski kunlarni "tuzatdi": barcha jami sonlar 40 ga kamaydi
            growth = raw["graphs"]["growth_graph"]["columns"][1]
            raw["graphs"]["growth_graph"]["columns"][1] = [growth[0]] + [v - 40 for v in growth[1:]]
            fake.data.pop("tg:junior_academy:admin_lock", None)  # qulf muddati (90 soniya) o'tdi
            _, _, js, _ = mod.run({"month": ["2026-10"], "format": ["json"], "refresh": ["1"]})
            # refresh 302 qaytaradi; keyingi so'rov yangi ma'lumot bilan
            _, _, js, _ = mod.run({"month": ["2026-10"], "format": ["json"]})
            second = json.loads(js)["followers"]
        self.assertEqual(second["start_total"], first["start_total"])          # oy boshi o'zgarmadi
        self.assertEqual(second["end_total"], first["end_total"] - 40)          # oy oxiri yangilandi
        self.assertEqual(second["total_change"], second["end_total"] - second["start_total"])

    def test_apply_start_recomputes(self):
        from telegram_analiz.admin_stats import apply_start
        s = apply_start({"end_total": 1100, "joined": 150, "left": 40, "start_total": 990, "start_estimated": True},
                        1000, "2026-11-01")
        self.assertEqual((s["start_total"], s["total_change"], s["mismatch"]), (1000, 100, -10))
        self.assertEqual((s["churn_pct"], s["growth_pct"], s["start_estimated"]), (4.0, 10.0, False))


class ManualMonthStartTests(unittest.TestCase):
    def _setup(self, env_extra=None):
        from unittest import mock
        from telegram_analiz.history import HistoryStore, JSONStore
        mod, env, raw = FollowersTests._api(FollowersTests())
        import importlib.util
        spec = importlib.util.spec_from_file_location("api_plan2", Path(__file__).parent.parent / "api" / "plan.py")
        plan_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plan_mod)
        fake = FakeRedis()
        plan_mod._store = lambda: JSONStore(HistoryStore("https://x", "t", opener=fake))
        patch = mock.patch.object(mod.history, "store_from_env", lambda *a: HistoryStore("https://x", "t", opener=fake))
        return mod, plan_mod, env, patch, fake

    def test_manual_value_wins_and_can_be_reset(self):
        mod, plan_mod, env, patch, fake = self._setup()
        with env, patch:
            os.environ.pop("PLAN_PASSWORD", None)
            auto = json.loads(mod.run({"month": ["2026-10"], "format": ["json"]})[2])["followers"]["start_total"]
            st, d = plan_mod.save_plan(json.dumps({"action": "month_start", "month": "2026-10", "total": "5000"}).encode())
            self.assertEqual((st, d["total"]), (200, 5000))
            f = json.loads(mod.run({"month": ["2026-10"], "format": ["json"]})[2])["followers"]
            self.assertEqual((f["start_total"], f["start_manual"]), (5000, True))
            self.assertEqual(f["total_change"], f["end_total"] - 5000)
            _, _, body, _ = mod.run({"month": ["2026-10"]})
            self.assertIn("1-okt holati</div>", body.split("class='followers'")[1][:3000])
            self.assertNotIn("qo'lda", body.split("class='followers'")[1][:3000])  # belgi ko'rsatilmaydi
            self.assertNotIn("ms-form", body)  # sahifada tuzatish formasi/tugmasi yo'q
            self.assertNotIn("Tuzatish", body)
            # avtomatikka qaytarish: kalit o'chadi, son qayta hisoblanadi va yana qotiriladi
            self.assertEqual(plan_mod.save_plan(json.dumps({"action": "month_start", "month": "2026-10", "total": ""}).encode())[0], 200)
            f = json.loads(mod.run({"month": ["2026-10"], "format": ["json"]})[2])["followers"]
            self.assertEqual((f["start_total"], f["start_manual"]), (auto, False))

    def test_password_and_validation(self):
        mod, plan_mod, env, patch, _ = self._setup()
        with env, patch, mock_env({"PLAN_PASSWORD": "sir"}):
            body = {"action": "month_start", "month": "2026-11", "total": 5939}
            self.assertEqual(plan_mod.save_plan(json.dumps(body).encode())[0], 403)
            self.assertEqual(plan_mod.save_plan(json.dumps(body | {"password": "sir"}).encode())[0], 200)
            self.assertEqual(plan_mod.save_plan(json.dumps(body | {"password": "sir", "total": "-3"}).encode())[0], 400)

    def test_default_is_this_month_and_tile_always_shown(self):
        mod, plan_mod, env, patch, _ = self._setup()
        self.assertEqual(mod.DEFAULT_PRESET, "this_month")
        with env, patch:
            # 7 kunlik davr ham: "Oy boshida" + alohida "Davr boshida"
            _, _, body, _ = mod.run({"from": ["2026-10-20"], "to": ["2026-10-27"]})
        block = body.split("class='followers'")[1].split("<h2 class='sec'>Postlar</h2>")[0]
        self.assertIn(">Oy boshida<", block)
        self.assertIn(">Davr boshida<", block)
        self.assertIn("1-okt holati", block)


def mock_env(values):
    from unittest import mock
    return mock.patch.dict(os.environ, values, clear=False)


class AudienceTests(unittest.TestCase):
    def test_classify_groups_and_percentages(self):
        from datetime import date, timedelta, timezone
        from telegram_analiz.audience import classify
        tz = timezone(timedelta(hours=5))
        members = {
            "a": {"j": ["2026-11-03T05:00:00+00:00"], "l": ["2026-11-06T05:00:00+00:00"]},   # shu oy qo'shilib chiqdi
            "b": {"j": ["2026-10-20T05:00:00+00:00"], "l": ["2026-11-04T05:00:00+00:00"]},   # eski
            "c": {"j": [], "l": ["2026-11-05T05:00:00+00:00"]},                                # join yozuvi yo'q
            "d": {"j": ["2026-11-07T05:00:00+00:00"], "l": []},                                # yangi, qoldi
            "e": {"j": ["2026-11-08T05:00:00+00:00"], "l": ["2026-10-25T05:00:00+00:00"]},   # qaytgan
            "f": {"j": ["2026-10-31T19:30:00+00:00"], "l": []},  # UTC+5 da 1-noyabr — davrga kiradi
        }
        # kuzatuv 25-oktabrdan: davr (1-noyabr) boshidan oldin → join yozuvi yo'q chiqqan "eski"
        r = classify(members, date(2026, 11, 1), date(2026, 11, 30), "2026-10-24T00:00:00+00:00", tz)
        j = {g["key"]: g["n"] for g in r["joined"]["groups"]}
        lf = {g["key"]: g["n"] for g in r["left"]["groups"]}
        self.assertEqual((r["joined"]["total"], j), (4, {"new": 3, "returning": 1}))
        self.assertEqual(r["joined"]["then_left"]["n"], 1)
        self.assertEqual((r["left"]["total"], lf), (3, {"in_period": 1, "old": 2, "unknown": 0}))
        self.assertTrue(r["complete"])
        self.assertEqual(sum(g["pct"] for g in r["left"]["groups"]), 100.0)
        # kunlar bo'yicha: "f" UTC+5 da 1-noyabr, "a" 3-noyabrda qo'shilib 6-noyabrda chiqqan
        self.assertEqual(r["by_day"]["joined"]["2026-11-01"], {"new": 1, "returning": 0, "then_left": 0})
        self.assertEqual(r["by_day"]["joined"]["2026-11-03"], {"new": 1, "returning": 0, "then_left": 1})
        self.assertEqual(r["by_day"]["left"]["2026-11-06"], {"in_period": 1, "old": 0, "unknown": 0})
        self.assertEqual(sum(v["old"] for v in r["by_day"]["left"].values()), 2)
        # kuzatuv davr o'rtasida boshlangan bo'lsa — join yozuvisiz chiqqan "noma'lum"
        r2 = classify(members, date(2026, 11, 1), date(2026, 11, 30), "2026-11-03T00:00:00+00:00", tz)
        self.assertEqual({g["key"]: g["n"] for g in r2["left"]["groups"]}["unknown"], 1)
        self.assertFalse(r2["complete"])

    def test_member_log_dedup_and_hash(self):
        from telegram_analiz.admin_stats import member_hash
        from telegram_analiz.history import HistoryStore, MemberLog
        fake = FakeRedis()
        log = MemberLog(HistoryStore("https://x", "t", opener=fake))
        h = member_hash(123456789, "secret")
        self.assertEqual(len(h), 16)
        self.assertNotIn("123456789", h)
        self.assertNotEqual(h, member_hash(123456789, "boshqa"))
        ev = [{"u": h, "t": "join", "at": "2026-11-10T10:00:00+00:00"},
              {"u": h, "t": "leave", "at": "2026-11-11T10:00:00+00:00"}]
        self.assertEqual(log.record("@Junior_Academy", ev, "2026-11-12T00:00:00+00:00"), 1)
        self.assertEqual(log.record("junior_academy", ev, "2026-11-13T00:00:00+00:00"), 0)  # takror yozilmaydi
        members, since = log.load("junior_academy")
        self.assertEqual(members[h], {"j": ["2026-11-10T10:00:00+00:00"], "l": ["2026-11-11T10:00:00+00:00"]})
        self.assertEqual(since, "2026-11-10T10:00:00+00:00")
        self.assertNotIn("123456789", json.dumps(fake.data))

    def test_fetch_collects_admin_log(self):
        import asyncio
        from datetime import datetime, timezone
        from types import SimpleNamespace
        try:
            from telethon import types
        except ImportError:
            self.skipTest("telethon o'rnatilmagan")
        from telegram_analiz.admin_stats import _member_events

        class Client:
            def iter_admin_log(self, entity, **kw):
                assert kw == {"join": True, "leave": True, "invite": True}
                evs = [types.ChannelAdminLogEventActionParticipantJoin(),
                       types.ChannelAdminLogEventActionParticipantLeave(),
                       types.ChannelAdminLogEventActionChangeTitle(prev_value="a", new_value="b")]

                async def gen():
                    for i, a in enumerate(evs):
                        yield SimpleNamespace(original=SimpleNamespace(action=a), user_id=100 + i,
                                              date=datetime(2026, 11, 11, 10, i, tzinfo=timezone.utc))
                return gen()
        events = asyncio.run(_member_events(Client(), None, "k"))
        self.assertEqual([e["t"] for e in events], ["join", "leave"])
        self.assertEqual(events[0]["at"], "2026-11-11T10:00:00+00:00")


class AudiencePanelTests(unittest.TestCase):
    def test_tiles_become_buttons_with_panels(self):
        from unittest import mock
        from telegram_analiz.history import HistoryStore
        mod, env, raw = FollowersTests._api(FollowersTests())
        raw["member_events"] = [
            {"u": "a1", "t": "join", "at": "2026-10-10T05:00:00+00:00"},
            {"u": "a1", "t": "leave", "at": "2026-10-12T05:00:00+00:00"},
            {"u": "b2", "t": "join", "at": "2026-10-11T05:00:00+00:00"},
        ]
        fake = FakeRedis()
        with env, mock.patch.object(mod.history, "store_from_env", lambda *a: HistoryStore("https://x", "t", opener=fake)):
            _, _, body, _ = mod.run({"month": ["2026-10"]})
            js = json.loads(mod.run({"month": ["2026-10"], "format": ["json"]})[2])
        aud = js["followers"]["audience"]
        self.assertEqual((aud["joined"]["total"], aud["left"]["total"]), (2, 1))
        self.assertEqual({g["key"]: g["n"] for g in aud["left"]["groups"]}["in_period"], 1)
        block = body.split("class='followers'")[1]
        self.assertIn("aria-controls='aud-joined'", block)
        self.assertIn("aria-controls='aud-left'", block)
        self.assertIn("<dialog id='aud-left' class='aud-modal'", block)  # modal oyna, sahifa ichida emas
        self.assertIn("aria-haspopup='dialog'", block)
        self.assertIn("Shu davrda qo&#x27;shilganlar (yangi auditoriya)", block)
        # modal oynalarda sanali kunlik jadval
        joined_dlg = block.split("<dialog id='aud-joined'")[1].split("</dialog>")[0]
        left_dlg = block.split("<dialog id='aud-left'")[1].split("</dialog>")[0]
        self.assertIn("<th>Sana</th>", joined_dlg)
        self.assertIn("<td>31-okt</td><td>+", joined_dlg)
        self.assertIn("<td>12-okt</td><td>−", left_dlg)
        self.assertLess(left_dlg.index("31-okt"), left_dlg.index("1-okt<"))  # yangi kunlar tepada
        self.assertNotIn("a1", json.dumps(js["followers"]))  # xesh ham sahifaga chiqmaydi
        self.assertIn("[hidden]{display:none!important}", body)  # yashirin forma/panellar ko'rinmasin


class AdminLockTests(unittest.TestCase):
    """Telegram'ga bir vaqtda faqat bitta nusxa ulanishi va eskirgan statistika ogohlantirishi."""

    def _two_instances(self):
        from unittest import mock
        from telegram_analiz.history import HistoryStore
        fake = FakeRedis()
        calls = {"n": 0}
        mods = []
        for _ in range(2):
            mod, env, raw = FollowersTests._api(FollowersTests())

            def fetch(channel, media_ids=None, raw=raw):
                calls["n"] += 1
                return raw
            mod.fetch_admin = fetch
            mods.append(mod)
        patches = [mock.patch.object(m.history, "store_from_env",
                                     lambda *a: HistoryStore("https://x", "t", opener=fake)) for m in mods]
        return mods, env, patches, fake, calls

    def test_second_instance_uses_shared_copy(self):
        (a, b), env, patches, fake, calls = self._two_instances()
        with env, patches[0], patches[1]:
            a.run({"month": ["2026-10"]})
            self.assertEqual(calls["n"], 1)
            self.assertIn("tg:junior_academy:admin_raw", fake.data)
            _, _, js, _ = b.run({"month": ["2026-10"], "format": ["json"]})  # boshqa server nusxasi
            self.assertEqual(calls["n"], 1, "ikkinchi nusxa Telegram'ga ulanmasligi kerak")
            self.assertEqual(json.loads(js)["followers"]["joined"], 373)

    def test_lock_blocks_concurrent_fetch_then_allows_after_expiry(self):
        (a, b), env, patches, fake, calls = self._two_instances()
        with env, patches[0], patches[1]:
            a.run({"month": ["2026-10"]})
            # "Yangilash": yangi ma'lumot kerak, lekin qulf hali band → ulanmaydi, umumiy nusxa ishlatiladi
            status, _, _, _ = b.run({"month": ["2026-10"], "refresh": ["1"]})
            self.assertEqual((status, calls["n"]), (302, 1))
            b._ADMIN.clear()
            _, _, _, headers = b.run({"month": ["2026-10"], "v": [str(int(time.time()) + 5)]})
            self.assertEqual((headers["Cache-Control"], calls["n"]), ("no-store", 1))  # eski nusxa CDN'da qolmaydi
            fake.data.pop("tg:junior_academy:admin_lock")  # kutish vaqti o'tdi
            b._ADMIN.clear()
            b.run({"month": ["2026-10"], "refresh": ["2"]})
            self.assertEqual(calls["n"], 2)

    def test_failed_session_shows_visible_warning_and_is_not_retried_by_others(self):
        (a, b), env, patches, fake, calls = self._two_instances()

        def dead(channel, media_ids=None):
            calls["n"] += 1
            raise ExportError("Telegram sessiyasi yaroqsiz yoki bekor qilingan. make_session bilan yangi TG_SESSION yarating.")
        a.fetch_admin = b.fetch_admin = dead
        with env, patches[0], patches[1]:
            _, _, body, _ = a.run({"month": ["2026-10"]})
            _, _, body_b, _ = b.run({"month": ["2026-10"]})
        self.assertEqual(calls["n"], 1)  # ikkinchi nusxa o'lik sessiya bilan qayta urinmaydi
        for page in (body, body_b):
            self.assertIn("Obunachilar statistikasi yangilanmayapti: Telegram ulanishi uzilgan", page)
            self.assertIn("class='tb-warn'", page)
            self.assertIn("class='card warn-card' role='alert'", page)

    def test_stale_warning_names_last_day(self):
        from datetime import date
        mod = _load_api()
        entry = {"series": {date(2026, 11, 12): {"total": 5940, "joined": 31, "left": 20}},
                 "fetch_error": "Telegram statistikasini olib bo'lmadi: Telegram sessiyasi yaroqsiz yoki bekor qilingan."}
        msg = mod.admin_stale_warning(entry, date(2026, 11, 16))
        self.assertIn("12-noy dan beri yangilanmayapti", msg)
        self.assertIn("QR kod orqali qayta ulash kerak", msg)
        fresh = {"series": {date(2026, 11, 15): {"total": 1, "joined": 1, "left": 0}}, "fetch_error": None}
        self.assertIsNone(mod.admin_stale_warning(fresh, date(2026, 11, 16)))
        self.assertIsNone(mod.admin_stale_warning(None, date(2026, 11, 16)))
        self.assertIn("ma'lumot bermayapti", mod.admin_stale_warning(dict(entry, fetch_error=None), date(2026, 11, 16)))


class SourceTests(unittest.TestCase):
    def test_labels_and_by_day(self):
        from datetime import date
        from telegram_analiz.admin_stats import source_by_day, source_label, source_totals
        raw, *_ = _fake_admin_stats()
        xs = raw["graphs"]["followers_graph"]["columns"][0]
        raw["graphs"]["new_followers_by_source_graph"] = {
            "columns": [xs, ["y0", *[3] * (len(xs) - 1)], ["y1", *[1] * (len(xs) - 1)]],
            "names": {"y0": "URL", "y1": "Similar Channels"}}
        self.assertEqual(source_label("Search"), "Qidiruv")
        self.assertEqual(source_label("Yangi manba"), "Yangi manba")
        tot = dict(source_totals(raw, "new_followers_by_source_graph", date(2026, 10, 1), date(2026, 10, 31)))
        self.assertEqual(tot, {"Havola (t.me)": 93, "O'xshash kanallar tavsiyasi": 31})
        days = source_by_day(raw, "new_followers_by_source_graph", date(2026, 10, 30), date(2026, 10, 31))
        self.assertEqual(days, {"2026-10-30": {"Havola (t.me)": 3, "O'xshash kanallar tavsiyasi": 1},
                                "2026-10-31": {"Havola (t.me)": 3, "O'xshash kanallar tavsiyasi": 1}})

    def test_join_source_from_admin_log(self):
        from types import SimpleNamespace
        from telegram_analiz.admin_stats import join_source

        class ChannelAdminLogEventActionParticipantJoinByInvite(SimpleNamespace):
            pass

        class ChannelAdminLogEventActionParticipantJoinByRequest(SimpleNamespace):
            pass

        class ChannelAdminLogEventActionParticipantJoin(SimpleNamespace):
            pass
        inv = SimpleNamespace(title="Instagram reklama", link="https://t.me/+AbC")
        self.assertEqual(join_source(ChannelAdminLogEventActionParticipantJoinByInvite(invite=inv)),
                         "Taklif havolasi: Instagram reklama")
        self.assertEqual(join_source(ChannelAdminLogEventActionParticipantJoinByRequest(
            invite=SimpleNamespace(title="", link="https://t.me/+XyZ"))), "Taklif havolasi: t.me/+XyZ (so'rov orqali)")
        self.assertEqual(join_source(ChannelAdminLogEventActionParticipantJoin()), "Ochiq havola / qidiruv (@username)")

    def test_join_sources_stored_and_classified(self):
        from datetime import date, timedelta, timezone
        from telegram_analiz.audience import classify
        from telegram_analiz.history import HistoryStore, MemberLog
        log = MemberLog(HistoryStore("https://x", "t", opener=FakeRedis()))
        log.record("ch", [{"u": "a", "t": "join", "at": "2026-11-14T10:00:00+00:00", "s": "Taklif havolasi: Reklama 1"},
                          {"u": "b", "t": "join", "at": "2026-11-14T11:00:00+00:00", "s": "Taklif havolasi: Reklama 1"},
                          {"u": "c", "t": "join", "at": "2026-11-15T11:00:00+00:00", "s": "Ochiq havola / qidiruv (@username)"}],
                   "2026-11-16T00:00:00+00:00")
        members, since = log.load("ch")
        r = classify(members, date(2026, 11, 1), date(2026, 11, 30), since, timezone(timedelta(hours=5)))
        self.assertEqual(r["join_sources"][0], {"label": "Taklif havolasi: Reklama 1", "n": 2, "pct": 66.7})

    def test_modal_shows_sources(self):
        from unittest import mock
        from telegram_analiz.history import HistoryStore
        mod, env, raw = FollowersTests._api(FollowersTests())
        raw["member_events"] = [{"u": "a1", "t": "join", "at": "2026-10-10T05:00:00+00:00", "s": "Taklif havolasi: Reklama"}]
        fake = FakeRedis()
        with env, mock.patch.object(mod.history, "store_from_env", lambda *a: HistoryStore("https://x", "t", opener=fake)):
            _, _, body, _ = mod.run({"month": ["2026-10"]})
        dlg = body.split("<dialog id='aud-joined'")[1].split("</dialog>")[0]
        for text in ("Qayerdan keldi", "Qidiruv", "Manbalar kunlar bo'yicha", "Taklif havolasi: Reklama"):
            self.assertIn(text, dlg)
        self.assertIn("<td>31-okt</td>", dlg.split("Manbalar kunlar")[1])


class ChurnTests(unittest.TestCase):
    def _data(self):
        from datetime import date, datetime, timedelta, timezone
        from telegram_analiz.loader import Message
        tz = timezone(timedelta(hours=5))
        days, posts = [], []
        for i in range(20):
            d = date(2026, 11, 1) + timedelta(days=i)
            promo = i % 5 == 0          # har 5-kuni sotuv posti
            many = i % 4 == 1           # ba'zi kunlari 3 ta post
            left = 20 + (30 if promo else 0) + (20 if many else 0)
            if i == 12:
                left = 90               # keskin ko'p chiqish kuni
            days.append({"date": d.isoformat(), "joined": 30, "left": left})
            n = 3 if many else 1
            for k in range(n):
                text = "Kurs narxi 500 ming so'm, adminga yozing" if (promo and k == 0) else f"Foydali maslahat {i}-{k}"
                posts.append(Message(id=i * 10 + k, date=datetime(d.year, d.month, d.day, 10 + 3 * k), sender="ch",
                                     sender_id="ch", text=text, kind="message", link=f"https://t.me/ch/{i * 10 + k}"))
        # jurnal: 60 ta qo'shilgan, 24 tasi 1 kunda chiqqan; chiqishlar post (10:00 +5) dan keyin 1 soatda
        members = {}
        for u in range(60):
            j = datetime(2026, 11, 2 + u % 15, 4, 0, tzinfo=timezone.utc)
            row = {"j": [j.isoformat()], "l": []}
            if u < 24:
                row["l"].append((j + timedelta(days=1, hours=2)).isoformat())  # = 11:00 +5, postdan 1 soat keyin
            members[f"u{u}"] = row
        return days, posts, members, tz

    def test_findings_and_recommendations(self):
        from datetime import date
        from telegram_analiz.churn import analyze_churn
        days, posts, members, tz = self._data()
        r = analyze_churn(days, posts, members, tz, today=date(2026, 11, 30))
        self.assertEqual(r["spikes"][0]["date"], "2026-11-13")
        self.assertEqual(r["spikes"][0]["left"], 90)
        self.assertTrue(r["spikes"][0]["posts"])
        self.assertGreaterEqual(r["promo_ratio"], 1.15)
        self.assertGreaterEqual(r["post_count_ratio"], 1.2)
        self.assertEqual(r["fast_churn"], {"joined": 60, "left_within_2d": 24, "pct": 40.0})
        self.assertGreater(r["after_post"]["pct"], r["after_post"]["expected_pct"])
        text = " ".join(r["findings"])
        self.assertEqual(r["median_hours_to_leave"], 26.0)
        for part in ("Eng ko'p chiqish 13.11", "Sotuvga oid post", "Kuniga 3 va undan ko'p post", "2 kun ichida chiqib ketgan"):
            self.assertIn(part, text)
        tips = " ".join(r["recommendations"])
        for part in ("xush kelibsiz", "Sotuv postlarini kamaytiring", "Kuniga 1–2 ta postdan", "interaktiv"):
            self.assertIn(part, tips)

    def test_quiet_channel_has_only_general_tips(self):
        from datetime import date, timedelta
        from telegram_analiz.churn import analyze_churn
        days = [{"date": (date(2026, 11, 1) + timedelta(days=i)).isoformat(), "joined": 10, "left": 10} for i in range(10)]
        r = analyze_churn(days, [], None, None, today=date(2026, 11, 30))
        self.assertEqual((r["findings"], r["spikes"]), ([], []))
        self.assertEqual(len(r["recommendations"]), 2)
        self.assertEqual(analyze_churn(days[:2], [], None, None, today=date(2026, 11, 30))["findings"], [])

    def test_today_is_excluded(self):
        from datetime import date
        from telegram_analiz.churn import analyze_churn
        days, posts, members, tz = self._data()
        r = analyze_churn(days, posts, None, tz, today=date(2026, 11, 13))  # 13-noyabr hali tugamagan
        self.assertNotIn("2026-11-13", [s["date"] for s in r["spikes"]])

    def test_card_rendered_in_tips(self):
        from datetime import date
        from telegram_analiz.churn import analyze_churn
        from telegram_analiz.report import render_churn_card
        days, posts, members, tz = self._data()
        html_ = render_churn_card(analyze_churn(days, posts, members, tz, today=date(2026, 11, 30)))
        for part in ("Nega obunachilar chiqib ketmoqda", "Nima topildi", "Ushlab qolish uchun", "Ko&#x27;p chiqish bo&#x27;lgan kunlar"
                     if False else "Ko'p chiqish bo'lgan kunlar", "<td>13-noy</td><td>−90</td>", "href='https://t.me/ch/"):
            self.assertIn(part, html_)
        self.assertEqual(render_churn_card(None), "")


class ChurnFastLeaveTests(unittest.TestCase):
    def test_same_day_leavers_reported_in_hours(self):
        from datetime import date, datetime, timedelta, timezone
        from telegram_analiz.churn import analyze_churn
        from telegram_analiz.report import render_churn_card
        days = [{"date": (date(2026, 11, 1) + timedelta(days=i)).isoformat(), "joined": 10, "left": 10} for i in range(10)]
        members = {}
        for u in range(30):
            j = datetime(2026, 11, 3, 6, 0, tzinfo=timezone.utc)
            members[f"u{u}"] = {"j": [j.isoformat()], "l": [(j + timedelta(hours=3)).isoformat()] if u < 12 else []}
        r = analyze_churn(days, [], members, timezone(timedelta(hours=5)), today=date(2026, 11, 30))
        self.assertEqual(r["median_hours_to_leave"], 3.0)
        self.assertIn("3 soat ichida ketgan", " ".join(r["findings"]))
        self.assertIn("3 soatda ketgan", render_churn_card(r))


class ChurnWordingTests(unittest.TestCase):
    def test_minutes_and_course_signup_promo(self):
        from datetime import date, datetime, timedelta, timezone
        from telegram_analiz.churn import _is_promo, analyze_churn
        from telegram_analiz.report import render_churn_card
        self.assertTrue(_is_promo("Junior Akademiyasi kurslariga yoziling"))
        self.assertFalse(_is_promo("Farzandingiz bir kunda qancha vaqt telefonda?"))
        days = [{"date": (date(2026, 11, 1) + timedelta(days=i)).isoformat(), "joined": 10, "left": 10} for i in range(10)]
        j = datetime(2026, 11, 3, 6, 0, tzinfo=timezone.utc)
        members = {f"u{u}": {"j": [j.isoformat()], "l": [(j + timedelta(minutes=12)).isoformat()] if u < 12 else []}
                   for u in range(30)}
        r = analyze_churn(days, [], members, timezone(timedelta(hours=5)), today=date(2026, 11, 30))
        self.assertIn("12 daqiqa ichida ketgan", " ".join(r["findings"]))
        self.assertIn("~12 daqiqada ketgan", render_churn_card(r))


class PrivateChannelTests(unittest.TestCase):
    """Yopiq kanal: taklif havolasi orqali topish va postlarni admin sessiyasidan olish."""

    def test_invite_hash(self):
        from telegram_analiz.admin_stats import invite_hash
        self.assertEqual(invite_hash("https://t.me/+AbC1-d_EfGh12345"), "AbC1-d_EfGh12345")
        self.assertEqual(invite_hash("+AbC1-d_EfGh12345"), "AbC1-d_EfGh12345")
        self.assertEqual(invite_hash("https://t.me/joinchat/AbCdEfGh12"), "AbCdEfGh12")
        self.assertIsNone(invite_hash("@junior_academy"))

    def test_resolve_by_invite(self):
        import asyncio
        try:
            from telethon.tl import functions, types
        except ImportError:
            self.skipTest("telethon o'rnatilmagan")
        from telegram_analiz.admin_stats import resolve_channel
        from telegram_analiz.loader import ExportError as EE

        class Client:
            def __init__(self, member=True):
                self.member = member

            async def __call__(self, req):
                assert isinstance(req, functions.messages.CheckChatInviteRequest)
                assert req.hash == "AbC1-d_EfGh12345"
                if not self.member:
                    return types.ChatInvite(title="Junior", photo=types.PhotoEmpty(id=0), participants_count=5849,
                                            color=0)
                return types.ChatInviteAlready(chat=types.Channel(id=123, title="Junior IT academy",
                                                                  photo=types.ChatPhotoEmpty(), date=None,
                                                                  access_hash=999))
        peer = asyncio.run(resolve_channel(Client(), "https://t.me/+AbC1-d_EfGh12345"))
        self.assertEqual((peer.channel_id, peer.access_hash), (123, 999))
        with self.assertRaises(EE):
            asyncio.run(resolve_channel(Client(member=False), "https://t.me/+AbC1-d_EfGh12345"))

    def test_post_from_message_and_albums(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace as NS
        from telegram_analiz.admin_stats import merge_albums, post_from_message

        class ReactionEmoji(NS):
            pass

        class ReactionCustomEmoji(NS):
            pass

        class ReactionPaid(NS):
            pass

        def msg(i, **kw):
            base = dict(id=i, date=datetime(2026, 11, 20, 14, 0, tzinfo=timezone.utc), message="", views=100,
                        reactions=None, fwd_from=None, edit_date=None, grouped_id=None)
            base.update(kw)
            return NS(**base)
        reacts = NS(results=[NS(reaction=ReactionEmoji(emoticon="❤"), count=5),
                             NS(reaction=ReactionCustomEmoji(document_id=1), count=2),
                             NS(reaction=ReactionPaid(), count=1)])
        p = post_from_message(msg(10, message="Salom", photo=True, reactions=reacts, edit_date=1), 777)
        self.assertEqual(p["media"], "photo")
        self.assertEqual(p["reactions"], {"❤": 5, "✨ maxsus": 2, "⭐": 1})
        self.assertEqual(p["link"], "https://t.me/c/777/10")
        self.assertEqual(p["at"], "2026-11-20T14:00:00+00:00")
        self.assertTrue(p["edited"])
        self.assertEqual(post_from_message(msg(11, video_note=True, video=True), 1)["media"], "video_message")
        self.assertEqual(post_from_message(msg(12, voice=True, document=True), 1)["media"], "voice_message")
        self.assertIsNone(post_from_message(msg(13, message="faqat matn"), 1)["media"])
        album = [post_from_message(msg(20, photo=True, grouped_id=5, views=90), 1),
                 post_from_message(msg(21, photo=True, grouped_id=5, message="Albom matni", views=120,
                                       reactions=NS(results=[NS(reaction=ReactionEmoji(emoticon="👍"), count=3)])), 1),
                 post_from_message(msg(22, message="alohida"), 1)]
        merged = merge_albums(album)
        self.assertEqual([m["id"] for m in merged], [20, 22])
        self.assertEqual((merged[0]["media"], merged[0]["text"], merged[0]["views"], merged[0]["reactions"]),
                         ("album", "Albom matni", 120, {"👍": 3}))
        self.assertNotIn("group", merged[0])
        withc = post_from_message(msg(30, message="+ qoldiring", replies=NS(replies=17)), 1)
        self.assertEqual(withc["comments"], 17)
        self.assertIsNone(post_from_message(msg(31), 1)["comments"])

    def test_dashboard_uses_admin_posts_when_channel_is_private(self):
        from unittest import mock
        mod, env, raw = FollowersTests._api(FollowersTests())
        raw["channel_info"] = {"id": 777, "title": "Junior IT academy", "description": "Yopiq kanal",
                               "subscribers": 5849}
        raw["similar"] = [{"title": "Boshqa IT maktab", "username": "boshqa_it", "subscribers": 12000}]
        raw["posts"] = [
            {"id": 1, "at": "2026-10-10T14:00:00+00:00", "text": "Kurs narxi, adminga yozing", "views": 1500,
             "reactions": {"❤": 4}, "media": "photo", "forwarded": None, "edited": False,
             "link": "https://t.me/c/777/1", "comments": 23},
            {"id": 2, "at": "2026-10-12T14:00:00+00:00", "text": "Foydali maslahat", "views": 1800,
             "reactions": {}, "media": None, "forwarded": None, "edited": False, "link": "https://t.me/c/777/2"},
        ]

        def no_public(*a, **kw):
            raise AssertionError("yopiq kanalda ochiq sahifa chaqirilmasligi kerak")
        mod.fetch_page = no_public
        with env, mock.patch.dict(os.environ, {"TG_CHANNEL": "https://t.me/+AbC1-d_EfGh12345"}):
            status, _, body, _ = mod.run({"month": ["2026-10"]})
            _, _, js, _ = mod.run({"month": ["2026-10"], "format": ["json"]})
        self.assertEqual(status, 200)
        d = json.loads(js)
        self.assertEqual((d["totals"]["messages"], d["chat"]["subscribers"]), (2, 5237))  # statistikadagi son
        self.assertEqual(d["channel"]["total_views"], 3300)
        self.assertEqual(d["similar_channels"][0]["username"], "boshqa_it")
        self.assertEqual((d["comments"]["total"], d["comments"]["top_posts"][0]["comments"]), (23, 23))
        self.assertIn("https://t.me/c/777/2", body)
        self.assertIn("Junior: Telegram", body)

    def test_private_channel_error_page(self):
        from unittest import mock
        mod, env, raw = FollowersTests._api(FollowersTests())
        raw["posts_error"] = "ChannelPrivateError: kanalga kirish yo'q"
        mod.fetch_page = lambda *a, **kw: ""
        with env, mock.patch.dict(os.environ, {"TG_CHANNEL": "https://t.me/+AbC1-d_EfGh12345"}):
            status, _, body, _ = mod.run({"month": ["2026-10"]})
        self.assertEqual(status, 502)
        self.assertIn("Kanal yopiq va postlarni Telegram", body)
        self.assertIn("ChannelPrivateError", body)


class SimilarChannelsTests(unittest.TestCase):
    def test_similar_channels_request(self):
        import asyncio
        from types import SimpleNamespace as NS
        try:
            from telethon.tl import functions
        except ImportError:
            self.skipTest("telethon o'rnatilmagan")
        from telegram_analiz.admin_stats import _similar_channels

        class Client:
            async def __call__(self, req):
                assert isinstance(req, functions.channels.GetChannelRecommendationsRequest)
                return NS(chats=[NS(title="Mars IT", username="marsit", participants_count=70000),
                                 NS(title="Yopiq kanal", username=None, participants_count=None)])
        out = asyncio.run(_similar_channels(Client(), "peer"))
        self.assertEqual(out[0], {"title": "Mars IT", "username": "marsit", "subscribers": 70000})
        self.assertIsNone(out[1]["username"])


class JoinBotTests(unittest.TestCase):
    TOKEN = "123:abc"

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("api_bot", Path(__file__).parent.parent / "api" / "bot.py")
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.calls = []
        self.reply = {"ok": True, "result": True}

    def api_factory(self, token):
        def call(method, params):
            self.calls.append((method, params))
            return self.reply
        return call

    def store(self):
        from telegram_analiz.history import HistoryStore, JSONStore
        self.redis = FakeRedis()
        return JSONStore(HistoryStore("https://x", "t", opener=self.redis))

    def post(self, update, secret=None, env=None, store=None):
        from telegram_analiz import bot
        headers = {"X-Telegram-Bot-Api-Secret-Token": bot.webhook_secret(self.TOKEN) if secret is None else secret}
        return self.mod.handle_post(headers, json.dumps(update).encode(), env=env or {"TG_BOT_TOKEN": self.TOKEN},
                                    api_factory=self.api_factory, store=store)

    @staticmethod
    def join(chat_id=-100555, user_id=42):
        return {"update_id": 1, "chat_join_request": {"chat": {"id": chat_id}, "from": {"id": user_id}}}

    def test_approves_join_request_and_counts(self):
        from datetime import date
        store = self.store()
        status, out = self.post(self.join(), store=store)
        self.assertEqual(status, 200)
        self.assertEqual(out["action"], "approved")
        self.assertEqual(self.calls, [("approveChatJoinRequest", {"chat_id": -100555, "user_id": 42})])
        self.assertEqual(self.redis.data["tg:junior_academy:bot_approved"][date.today().isoformat()], "1")

    def test_wrong_secret_is_rejected(self):
        status, _ = self.post(self.join(), secret="nope")
        self.assertEqual(status, 403)
        self.assertEqual(self.calls, [])
        status, _ = self.mod.handle_post({}, b"{}", env={})
        self.assertEqual(status, 403)

    def test_other_updates_ignored(self):
        status, out = self.post({"update_id": 2, "message": {"text": "salom"}})
        self.assertEqual((status, out["action"]), (200, "ignored"))
        self.assertEqual(self.calls, [])

    def test_telegram_error_still_200(self):
        self.reply = {"ok": False, "description": "HIDE_REQUESTER_MISSING"}
        status, out = self.post(self.join())
        self.assertEqual((status, out["action"]), (200, "error"))

    def test_only_first_channel_or_configured_one(self):
        store = self.store()
        self.post(self.join(chat_id=-1001), store=store)
        _, out = self.post(self.join(chat_id=-1002), store=store)
        self.assertEqual(out["action"], "foreign_chat")
        _, out = self.post(self.join(chat_id=-1002), env={"TG_BOT_TOKEN": self.TOKEN, "TG_CHANNEL_ID": "-1003"})
        self.assertEqual(out["action"], "foreign_chat")

    def test_setup_needs_key(self):
        env = {"TG_BOT_TOKEN": self.TOKEN, "BOT_SETUP_KEY": "k1"}
        self.assertEqual(self.mod.handle_get({"key": ["bad"]}, env=env, api_factory=self.api_factory)[0], 403)
        self.assertEqual(self.mod.handle_get({}, env={"TG_BOT_TOKEN": self.TOKEN}, api_factory=self.api_factory)[0], 403)
        status, out = self.mod.handle_get({"key": ["k1"], "setup": ["1"]}, env=env, api_factory=self.api_factory)
        self.assertEqual(status, 200)
        method, params = self.calls[0]
        self.assertEqual(method, "setWebhook")
        self.assertEqual(params["allowed_updates"], ["chat_join_request", "message", "chat_member", "my_chat_member"])
        self.assertTrue(params["url"].endswith("/api/bot"))


class RenamedChannelTests(unittest.TestCase):
    """Kanal @junior_academy → @junior_ITacademy: nom yangi, bazadagi tarix eski kalitlarda."""

    def test_names(self):
        from telegram_analiz import history, plan
        for raw in ("junior_academy", "@Junior_Academy", "junior_itacademy", "@junior_ITacademy"):
            self.assertEqual(history.canonical(raw), "junior_ITacademy")
            self.assertEqual(history.storage_name(raw), "junior_academy")
        self.assertEqual(history.canonical("@NajotTalim"), "NajotTalim")
        self.assertEqual(history.storage_name("@NajotTalim"), "najottalim")
        self.assertEqual(plan.storage_key("junior_ITacademy", "2026-11"), "tg:junior_academy:plan:2026-11")

    def test_old_link_opens_new_channel(self):
        mod = _load_api()
        page = (FIX / "channel_page.html").read_text(encoding="utf-8")
        asked = []
        mod.fetch_page = lambda channel, before, timeout=10: (asked.append(channel), page if before is None else "")[1]
        _, _, js, _ = mod.run({"channel": ["@junior_academy"], "month": ["2026-10"], "format": ["json"]})
        self.assertEqual(set(asked), {"junior_ITacademy"})
        self.assertEqual(json.loads(js)["chat"]["username"], "junior_ITacademy")


class SessionSourceTests(unittest.TestCase):
    ENV = {"TG_API_ID": "1", "TG_API_HASH": "h", "TG_SESSION": "eski"}

    def _run(self, fake):
        from unittest import mock
        from telegram_analiz.history import HistoryStore
        mod = _load_api()
        return mod, mock.patch.dict(os.environ, self.ENV), mock.patch.object(
            mod.history, "store_from_env", lambda *a: HistoryStore("https://x", "t", opener=fake))

    def test_qr_session_wins_over_env(self):
        fake = FakeRedis()
        mod, env, store = self._run(fake)
        with env, store:
            self.assertEqual(mod.telegram_session(), "eski")
            fake.data["tg:session"] = json.dumps({"session": "yangi"})
            self.assertEqual(mod.telegram_session(), "yangi")
            os.environ.pop("TG_SESSION")
            self.assertTrue(mod.admin_configured())
            fake.data.clear()
            with self.assertRaises(ExportError):
                mod.telegram_session()

    def test_no_telegram_connection_when_store_is_down(self):
        def broken(request, timeout=None):
            raise OSError("baza yo'q")
        mod, env, store = self._run(broken)
        calls = []
        mod.fetch_admin = lambda channel, media_ids=None: calls.append(channel)
        with env, store:
            entry = mod.admin_data("junior_ITacademy", 1.0)
        self.assertEqual(calls, [])
        self.assertIn("Baza javob bermadi", entry["error"])


class QrLoginTests(unittest.TestCase):
    def setUp(self):
        import importlib.util
        from telegram_analiz.history import HistoryStore, JSONStore
        spec = importlib.util.spec_from_file_location("api_tglogin", Path(__file__).parent.parent / "api" / "tglogin.py")
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.fake = FakeRedis()
        self.mod._store = lambda: JSONStore(HistoryStore("https://x", "t", opener=self.fake))

    def test_key_required(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"LOGIN_KEY": ""}):
            self.assertFalse(self.mod._authorized(""))
        with mock.patch.dict(os.environ, {"LOGIN_KEY": "k"}):
            self.assertFalse(self.mod._authorized("boshqa"))
            self.assertTrue(self.mod._authorized("k"))

    def test_flow_saves_session_and_clears_stale_cache(self):
        self.assertEqual(self.mod.check()[0], 409)  # boshlanmagan
        self.fake.data["tg:junior_academy:admin_raw"] = "{}"
        answers = iter([({"status": "waiting", "url": "tg://login?token=a"}, "s1"),
                        ({"status": "password"}, "s2"), ({"status": "ok", "user": "Admin"}, "s3")])
        used = []
        self.mod._client_run = lambda session, action: (used.append(session), next(answers))[1]
        self.assertEqual(self.mod.start()[1]["status"], "waiting")
        self.assertEqual(self.mod.check()[1]["status"], "password")
        self.assertNotIn("tg:session", self.fake.data)
        self.assertEqual(self.mod.password("p")[1]["status"], "ok")
        self.assertEqual(used, ["", "s1", "s2"])
        self.assertEqual(json.loads(self.fake.data["tg:session"])["session"], "s3")
        self.assertNotIn("tg:login_pending", self.fake.data)
        self.assertNotIn("tg:junior_academy:admin_raw", self.fake.data)

    def test_export_token_states(self):
        import asyncio
        try:
            from telethon import errors, types
        except ImportError:
            self.skipTest("telethon yo'q")
        from telegram_analiz.tglogin import export_token

        user = types.User(id=1, first_name="Admin", username="adm")
        success = types.auth.LoginTokenSuccess(types.auth.Authorization(user=user))

        class Client:
            def __init__(self, *answers):
                self.answers, self.dc = list(answers), None

            async def __call__(self, request):
                a = self.answers.pop(0)
                if isinstance(a, Exception):
                    raise a
                return a

            async def _switch_dc(self, dc):
                self.dc = dc

        go = lambda c: asyncio.run(export_token(c, 1, "h"))  # noqa: E731
        self.assertEqual(go(Client(types.auth.LoginToken(expires=None, token=b"ab"))),
                         {"status": "waiting", "url": "tg://login?token=YWI"})
        c = Client(types.auth.LoginTokenMigrateTo(dc_id=4, token=b"x"), success)
        self.assertEqual(go(c), {"status": "ok", "user": "Admin (@adm)"})
        self.assertEqual(c.dc, 4)
        self.assertEqual(go(Client(errors.SessionPasswordNeededError(request=None))), {"status": "password"})


class DailyReportTests(unittest.TestCase):
    DATA = {
        "chat": {"subscribers": 6080}, "filters": {"from": "2026-12-25"}, "warnings": [],
        "totals": {"messages": 2, "reactions": 8}, "channel": {"total_views": 1358},
        "followers": {"days": [{"date": "2026-12-25", "total": 6050, "joined": 138, "left": 74, "net": 64}]},
        "plan_context": {"month": "2026-12", "days_total": 31, "days_elapsed": 26, "actuals": {
            "posts": 26, "avg_views": 1433, "joined": 1246, "left": 1036, "net": 210}},
    }

    def setUp(self):
        from telegram_analiz.history import HistoryStore, JSONStore
        self.fake = FakeRedis()
        self.store = JSONStore(HistoryStore("https://x", "t", opener=self.fake))
        self.calls, self.webhook, self.fail = [], "", False

    def factory(self, token):
        def call(method, params):
            self.calls.append((method, params))
            if method == "getMe":
                return {"ok": token == "1:good", "result": {"username": "jr_bot"}}
            if method == "getWebhookInfo":
                return {"ok": True, "result": {"url": self.webhook}}
            return {"ok": not (self.fail and method == "sendMessage"), "description": "blocked"}
        return call

    def sent(self):
        return [p for m, p in self.calls if m == "sendMessage"]

    def test_text(self):
        from telegram_analiz.daily import build_text
        text = build_text(self.DATA, [{"metric": "joined", "plan": 2000},
                                      {"metric": "custom", "name": "Lid <A>", "plan": 110, "actual": 11}])
        for part in ("25-dekabr hisoboti", "Qo'shildi: <b>138</b>", "Chiqib ketdi: <b>74</b>", "<b>+64</b>", "6 050",
                     "Postlar: <b>2</b>", "1 358", "<b>1 246</b> / 2 000 (62%), kuniga yana 151 kerak",
                     "Lid &lt;A&gt;: <b>11</b> / 110 (10%), kuniga yana 20 kerak"):
            self.assertIn(part, text)
        self.assertIn("plan kiritilmagan", build_text(self.DATA, []))

    def test_text_without_stats_does_not_invent_numbers(self):
        from telegram_analiz.daily import build_text
        text = build_text(dict(self.DATA, followers={"days": []}, warnings=["Telegram ulanishi uzilgan"]), [])
        self.assertNotIn("Qo'shildi: <b>", text)
        self.assertIn("olinmadi", text)
        self.assertIn("Telegram ulanishi uzilgan", text)

    def test_connect_start_and_daily_send(self):
        from telegram_analiz import daily
        with self.assertRaises(daily.ReportError):
            daily.connect(self.store, "yomon", self.factory)
        self.webhook = "https://chatplace.example/hook"
        with self.assertRaises(daily.ReportError):  # boshqa xizmatning boti buzilmaydi
            daily.connect(self.store, "1:good", self.factory)
        self.assertNotIn("setWebhook", [m for m, _ in self.calls])
        self.webhook = ""
        st = daily.connect(self.store, " 1:good ", self.factory)
        self.assertEqual((st["bot"], st["chats"]), ("jr_bot", 0))
        self.assertNotIn("1:good", json.dumps(st))
        code = st["link"].split("start=")[1]

        def msg(text, chat=7, kind="private"):
            return daily.handle_message({"chat": {"id": chat, "type": kind}, "text": text}, self.store, self.factory,
                                        lambda: self.DATA)
        for bad in ("/start", "/start boshqa", "/start ў", "salom"):
            self.assertEqual(msg(bad)["action"], "ignored")
        self.assertEqual(msg(f"/start {code}", kind="group")["action"], "ignored")
        self.assertEqual(self.sent(), [])
        self.assertEqual(msg(f"/start {code}"), {"action": "connected", "sent": 1, "errors": []})
        self.assertEqual(msg(f"/start {code}")["action"], "already_connected")
        self.assertEqual(len(self.sent()), 2)  # tasdiq + birinchi hisobot
        self.assertEqual(daily.connect(self.store, "1:good", self.factory)["chats"], 1)  # qayta ulashda saqlanadi

        go = lambda: daily.send_report(self.store, self.factory, lambda: self.DATA, once=True)  # noqa: E731
        self.fail = True
        self.assertEqual(go()["sent"], 0)
        self.fail = False
        self.assertEqual(go()["sent"], 1)  # xatodan keyin qayta urinish mumkin
        self.assertEqual(go()["sent"], 0)  # bir kunda ikki marta yuborilmaydi

    def _api(self, name):
        import importlib.util
        spec = importlib.util.spec_from_file_location("api_x", Path(__file__).parent.parent / "api" / name)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_endpoint_authorization(self):
        from unittest import mock
        mod = self._api("report.py")
        mod._store = lambda: self.store
        with mock.patch.dict(os.environ, {"CRON_SECRET": "", "LOGIN_KEY": ""}):
            self.assertEqual(mod.handle_get({}, "Bearer ")[0], 403)
        with mock.patch.dict(os.environ, {"CRON_SECRET": "c", "LOGIN_KEY": "k"}):
            self.assertEqual(mod.handle_get({}, "Bearer x")[0], 403)
            self.assertEqual(mod.handle_post(b'{"key":"x","action":"send"}')[0], 403)
            self.assertEqual(mod.handle_get({}, "Bearer c")[1]["sent"], 0)
            self.assertIn("Kunlik hisobot boti", mod.handle_get({"key": ["k"]})[1])
            self.assertEqual(mod.handle_get({"key": ["k"], "step": ["status"]})[1], {"bot": None, "chats": 0})

    def test_webhook_accepts_report_bot(self):
        from telegram_analiz import bot, daily
        mod = self._api("bot.py")
        daily.connect(self.store, "1:good", self.factory)
        body = json.dumps({"message": {"chat": {"id": 7, "type": "private"}, "text": "/start x"}}).encode()
        post = lambda token: mod.handle_post({"X-Telegram-Bot-Api-Secret-Token": bot.webhook_secret(token)}, body,  # noqa: E731
                                             env={}, api_factory=self.factory, store=self.store)
        self.assertEqual(post("1:good"), (200, {"ok": True, "action": "ignored"}))
        self.assertEqual(post("2:other")[0], 403)


class CollectTests(unittest.TestCase):
    """Postlar to'liq yig'ilishi: parallel so'rovlar va t.me ning vaqtincha bo'sh javobi."""

    def setUp(self):
        from datetime import datetime, timedelta
        from telegram_analiz.loader import Message
        self.mod = _load_api()
        self.empty, self.calls = 0, 0

        def post(i):  # id 1..60, kuniga bitta
            return Message(id=i, date=datetime(2026, 10, 1) + timedelta(days=i), sender="K", sender_id="k",
                           text="x", kind="message")

        def fetch(channel, before, timeout=10):
            import time as _t
            self.calls += 1
            _t.sleep(0.005)
            if before and self.empty:
                self.empty -= 1
                return ""
            top = (before or 61) - 1
            low = max(1, top - 9)
            return f"{low}-{top}" + (' rel="prev"' if low > 1 else "")

        def parse(page, channel, tz):
            if not page:
                return [], {}
            low, top = (int(x) for x in page.split()[0].split("-"))
            return [post(i) for i in range(low, top + 1)], {"title": "K"}
        self.mod.fetch_page, self.mod.parse_page = fetch, parse
        self.mod.time = __import__("types").SimpleNamespace(time=__import__("time").time, sleep=lambda s: None,
                                                            monotonic=__import__("time").monotonic)

    def collect(self):
        import time
        return self.mod.collect("k_kanal", "+5", None, None, 1.0, time.monotonic() + 20)

    def test_parallel_requests_get_full_history(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(6) as pool:
            entries = [f.result() for f in [pool.submit(self.collect) for _ in range(6)]]
        self.assertEqual({len(e["posts"]) for e in entries}, {60})
        self.assertEqual(self.calls, 6)  # har sahifa bir marta olinadi

    def test_temporary_empty_page_is_retried(self):
        self.empty = 2
        entry = self.collect()
        self.assertEqual((len(entry["posts"]), entry["complete"]), (60, True))

    def test_persistent_empty_page_is_not_reported_as_complete(self):
        self.empty = 3
        entry = self.collect()
        self.assertEqual((len(entry["posts"]), entry["complete"]), (10, False))
        self.assertEqual(len(self.collect()["posts"]), 60)  # keyingi so'rov davom ettiradi
