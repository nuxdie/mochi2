import runpy
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch


mochi = runpy.run_path(str(Path(__file__).resolve().parents[1] / "mochi"))


class DesktopPetTest(unittest.TestCase):
    def test_a_question_waits_with_its_answers_and_anything_else_as_news(self):
        item = mochi["pig_item"]
        self.assertEqual(item({"id": 19, "text": "A or B?", "file": None, "options": "A|B"}),
                         {"event": "ask", "id": "s19", "text": "A or B?", "options": "A|B"})
        self.assertEqual(item({"id": 20, "text": "", "file": "/x/brief.html", "options": None}),
                         {"event": "news", "id": "s20", "text": "brief.html", "options": ""})

    def test_submit_with_selected_provider_and_conversation(self):
        turn = mochi["pet_turn"]
        for ui in ("ask", "chat"):
            for backend in ("auto", "claude", "codex", "agy"):
                with self.subTest(ui=ui, backend=backend):
                    emit = Mock()
                    eid = uuid.uuid4()
                    with patch.dict(turn.__globals__, emit=emit, q=Mock(), codex_ok=lambda: True, agy_ok=lambda: True):
                        result = turn({"id": str(eid), "text": "hello", "conv": 4, "ui": ui, "backend": backend})
                    self.assertTrue(result["accepted"])
                    emit.assert_called_once_with("pig", "hello", 4, meta={"backend": backend, "pet_ui": ui}, eid=eid)

    def test_rejects_unavailable_agy_backend(self):
        turn = mochi["pet_turn"]
        with patch.dict(turn.__globals__, emit=Mock(), q=Mock(), agy_ok=lambda: False):
            result = turn({"id": str(uuid.uuid4()), "text": "hello", "conv": 4, "ui": "chat", "backend": "agy"})
        self.assertIn("error", result)


class PhoneAppTest(unittest.TestCase):
    """The app on his phone: a token of its own for the window's endpoints, served by whichever home it reaches."""

    def serve(self, leader):
        import threading
        from http.server import ThreadingHTTPServer
        server = ThreadingHTTPServer(("127.0.0.1", 0), mochi["API"])
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def ask(self, url, token, data=None, headers=None):
        import json, urllib.error, urllib.request
        req = urllib.request.Request(url, data=None if data is None else json.dumps(data).encode(),
                                     headers=dict({"Authorization": f"Bearer {token}"}, **(headers or {})))
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_the_phone_token_opens_the_window_and_nothing_else(self):
        api, said = mochi["API"], []
        g = api.do_POST.__globals__
        with patch.dict(g, CL={"token": "homes"}, PHONE="phone", pet_list=lambda find: {"groups": []},
                        pet_turn=lambda m, source="pig": said.append(source) or {"accepted": True},
                        door=lambda m, tg=None: said.append(m)):
            g["S"].leader = True
            self.addCleanup(setattr, g["S"], "leader", False)
            url = self.serve(True)
            self.assertEqual(self.ask(url + "/pet-list", "phone", {})[0], 200)
            self.assertEqual(self.ask(url + "/door", "phone", {"event": "ask", "text": "x"})[0], 404)
            self.assertEqual(self.ask(url + "/beacon", "phone")[0], 404)
            self.assertEqual(self.ask(url + "/pet-list", "wrong", {})[0], 404)
            for path in ("/pet-file", "/pet-list?x=1&y=/door", "/pet-list?a=/embed", "/pet-turn?/handres", "/pet-list/", "/x/pet-list/door"):
                with self.subTest(path=path):  # the window's endpoints exactly: no query, no other way in
                    before = list(said)
                    status, body = self.ask(url + path, "phone", {"event": "ask", "text": "x", "rid": 1, "texts": ["x"]})
                    self.assertIn(status, (200, 404))
                    self.assertFalse(status == 200 and b"groups" not in body and b"accepted" not in body, (path, body))
                    self.assertEqual([x for x in said if isinstance(x, dict)], [x for x in before if isinstance(x, dict)])
            for path in ("/pet-list", "/pet-turn", "/beacon", "/hand", "/door"):
                self.assertEqual(self.ask(url + path, "phone")[0], 404, path)  # asked with GET
            del said[:]
            self.ask(url + "/pet-turn", "phone", {})
            self.ask(url + "/pet-turn", "homes", {})
            self.ask(url + "/pet-turn", "homes", {}, {"X-Mochi-Caller": "phone"})
            self.assertEqual(said, ["phone-app", "pig", "phone-app"])
            self.ask(url + "/pet-answer", "phone", {"id": 7, "answer": "Yes"})
            self.assertEqual(said[-1], {"event": "answer", "id": 7, "answer": "Yes", "_node": "phone"})

    def test_a_home_that_does_not_lead_passes_the_window_on_once(self):
        import json, threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        got = []

        class Leader(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def answer(self):
                size = int(self.headers.get("Content-Length") or 0)
                got.append((self.path, self.headers.get("Authorization"), self.headers.get("X-Mochi-Caller"),
                            self.headers.get("X-Mochi-Onward"), self.rfile.read(size)))
                data = b"\x89PNG" if "pet-file" in self.path else b'{"from": "leader"}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_GET = do_POST = answer

        leader = ThreadingHTTPServer(("127.0.0.1", 0), Leader)
        threading.Thread(target=leader.serve_forever, daemon=True).start()
        self.addCleanup(leader.server_close)
        self.addCleanup(leader.shutdown)
        g = mochi["API"].do_POST.__globals__
        with patch.dict(g, CL={"token": "homes"}, PHONE="phone", OTHER=f"http://127.0.0.1:{leader.server_port}"):
            g["S"].leader = False
            url = self.serve(False)
            self.assertEqual(self.ask(url + "/mochi2/pet-list", "phone", {"find": "x"}), (200, b'{"from": "leader"}'))
            self.assertEqual(self.ask(url + "/mochi2/pet-file?id=4&peek=1", "phone"), (200, b"\x89PNG"))
            self.assertEqual(got, [("/pet-list", "Bearer homes", "phone", "1", b'{"find": "x"}'),
                                   ("/pet-file?id=4&peek=1", "Bearer homes", "phone", "1", b"")])
            self.assertEqual(self.ask(url + "/door", "homes", {})[0], 409)  # only the window's endpoints,
            self.assertEqual(self.ask(url + "/pet-list", "homes", {})[0], 409)  # only for the phone (a hand asks the leader itself),
            self.assertEqual(self.ask(url + "/pet-list", "homes", {}, {"X-Mochi-Onward": "1", "X-Mochi-Caller": "phone"})[0], 409)  # and only once
            self.assertEqual(self.ask(url + "/pet-file", "phone", {"event": "ask", "text": "x"})[0], 404)
            self.assertEqual(len(got), 2)


class TableViewTest(unittest.TestCase):
    def test_tables_wrap_for_wide_layout_and_copy_tsv(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("pet_panel_test_mod", str(Path(__file__).resolve().parents[1] / "pet_panel.py"))
        panel = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(panel)
        copied = []
        html_out = panel.md().render(
            "| Role | Sent |\n|---|---:|\n| **PM** | `128` |\n| Eng | 54 |\n",
            {"copy": lambda text, shown: copied.append((text, shown)) or f'<a class="copy">{shown}</a>'},
        )
        self.assertIn('<div class="tbl"><a class="copy">Copy</a><div class="tbl-scroll"><table>', html_out)
        self.assertIn('</table></div></div>', html_out)
        self.assertIn('text-align:right', html_out)
        self.assertIn(("Role\tSent\nPM\t128\nEng\t54", "Copy"), copied)
