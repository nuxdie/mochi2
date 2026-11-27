import datetime as dt
import json
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


mochi = runpy.run_path(str(Path(__file__).resolve().parents[1] / "mochi"))
UTC = dt.timezone.utc


def fake_q(busy=(), hidden=(), asked=(), said=(), spoke=()):
    def _q(sql, *args):
        if "from runs where state='running'" in sql:
            return [{"conv": c} for c in busy]
        if "from kv where k like 'pig-hidden:%'" in sql:
            return [{"k": f"pig-hidden:{c}"} for c in hidden]
        if "from events where conv is not null" in sql:
            return list(asked)
        if "from said where state='sent'" in sql:
            return list(said)
        if "from runs r where r.conv is not null" in sql:
            return list(spoke)
        raise AssertionError(f"unexpected query: {sql}")
    return _q


class ArchiveTest(unittest.TestCase):
    def test_archive_convs_shapes_filters_and_fingerprints(self):
        t0 = dt.datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
        t1 = dt.datetime(2026, 11, 27, 10, 1, tzinfo=UTC)
        t2 = dt.datetime(2026, 11, 27, 10, 2, tzinfo=UTC)
        asked = [
            # builder-hidden (<= 308): must be excluded
            {"id": "e1", "c": 308, "at": t0, "source": "pig", "text": "test prompt",
             "file": None, "options": None, "model": None, "kind": "event"},
            # normal conv (> 308), even if hidden: must be kept
            {"id": "e2", "c": 309, "at": t0, "source": "telegram",
             "text": "check this [file: /home/user/files/20261127-100000.abcd-invoice.pdf]",
             "file": None, "options": None, "model": None, "kind": "event"},
            # running conv: must be excluded while active
            {"id": "e3", "c": 400, "at": t0, "source": "phone-app", "text": "working?",
             "file": None, "options": None, "model": None, "kind": "event"},
            # direct run outcome conv (no said row)
            {"id": "e4", "c": 401, "at": t0, "source": "cli", "text": "(photo, no caption) [file: /x/20261127-100000-pic.png]",
             "file": None, "options": None, "model": None, "kind": "event"},
        ]
        said = [
            {"id": "10", "c": 309, "at": t1, "source": "Mochi", "text": "Looks paid.",
             "file": "/x/20261127-100100-receipt.pdf", "options": "Archive|Keep",
             "model": "claude-fable-5-2", "kind": "said"},
            # standalone said (conv is null -> c = -id)
            {"id": "101", "c": -101, "at": t1, "source": "Mochi", "text": "Good morning!",
             "file": None, "options": None, "model": "gpt-5.4", "kind": "said"},
            # background-only GAVE_UP notice: must be excluded
            {"id": "102", "c": 402, "at": t1, "source": "Mochi",
             "text": mochi["GAVE_UP"] + " (model timed out)",
             "file": None, "options": None, "model": None, "kind": "said"},
        ]
        spoke = [
            {"id": "r1", "c": 401, "at": t2, "source": "Mochi", "text": "Saved the photo.",
             "file": None, "options": None, "model": "gemini-4-neon", "kind": "run"},
        ]
        store = {}
        fn = mochi["archive_convs"]
        with patch.dict(fn.__globals__,
                        q=fake_q(busy=[400], hidden=[308, 309], asked=asked, said=said, spoke=spoke),
                        kv=lambda k, d=None: store.get(k, d)):
            convs, state = fn()
            by_id = {c["id"]: c for c in convs}
            self.assertEqual(set(by_id), {"v2:309", "v2:401", "v2:s101"})

            c309 = by_id["v2:309"]
            self.assertEqual(c309["metadata"], {"version": "v2", "conv": 309, "sources": ["telegram"]})
            self.assertEqual(c309["messages"][0]["text"], "check this\n\n[attached: invoice.pdf]")
            self.assertEqual(c309["messages"][1]["text"], "Looks paid.\n\n[attached: receipt.pdf]\n\n_Options: Archive · Keep_")
            self.assertEqual(c309["messages"][1]["model"], "claude-fable-5-2")

            c401 = by_id["v2:401"]
            self.assertEqual(c401["messages"][0]["text"], "[attached: pic.png]")
            self.assertEqual(c401["messages"][1]["text"], "Saved the photo.")
            self.assertEqual(c401["messages"][1]["model"], "gemini-4-neon")

            self.assertEqual(by_id["v2:s101"]["messages"][0]["text"], "Good morning!")

            # Second pass with saved fingerprints returns nothing unless all_convs=True
            store["archive_sync"] = state
            convs2, _ = fn()
            self.assertEqual(convs2, [])
            convs_all, _ = fn(all_convs=True)
            self.assertEqual({c["id"] for c in convs_all}, {"v2:309", "v2:401", "v2:s101"})

    def test_archive_sync_dry_live_and_error(self):
        sample = [{"id": "v2:500", "title": "hi", "created_at": "2026-11-27T10:00:00+00:00",
                   "updated_at": "2026-11-27T10:00:01+00:00",
                   "messages": [{"id": "v2:e:1", "role": "user", "text": "hi", "created_at": "2026-11-27T10:00:00+00:00"}]}]
        state = {"v2:500": "deadbeef"}
        fn = mochi["archive_sync"]
        saved, sent = {}, []

        def fake_run(cmd, input, capture_output, timeout):
            sent.append((cmd, json.loads(input.decode())))
            return SimpleNamespace(returncode=0, stdout=b'{"status":"completed","summary":{"inserted_messages":1}}\n', stderr=b"")

        with patch.dict(fn.__globals__,
                        archive_convs=lambda all_convs=False: (sample, state),
                        load=lambda p, d=None: {"llm_archive": {"sync": {"ssh": "user@archive.local"}}},
                        kvset=lambda k, v: saved.update({k: v}),
                        log=lambda *a: None):
            with patch.object(fn.__globals__["subprocess"], "run", side_effect=fake_run) as mrun:
                self.assertEqual(fn(dry=True), "mochi-v2: 1 conversations, 1 messages (dry run)")
                self.assertEqual(mrun.call_count, 0)
                self.assertEqual(saved, {})

                res = fn(dry=False)
                self.assertEqual(res, "mochi-v2: 1 conversations sent, 1 new messages")
                self.assertEqual(saved, {"archive_sync": state})
                cmd, payload = sent[0]
                self.assertIn("sync mochi-v2", cmd[-1])
                self.assertEqual(payload["format"], "llm-chats-archive/conversations-v1")
                self.assertEqual(payload["provider"], "mochi")

            saved.clear()
            bad = SimpleNamespace(returncode=1, stdout=b"", stderr=b"ssh failed")
            with patch.object(fn.__globals__["subprocess"], "run", return_value=bad):
                with self.assertRaises(RuntimeError):
                    fn(dry=False)
                self.assertEqual(saved, {})


if __name__ == "__main__":
    unittest.main()
