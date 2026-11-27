import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


mochi = runpy.run_path(str(Path(__file__).resolve().parents[1] / "mochi"))
landed = mochi["landed"]
agy_result = mochi["agy_result"]
agy_env = mochi["agy_env"]
pick_backend = mochi["pick_backend"]
normalize_backend = mochi["normalize_backend"]


class QuotaAndBackendTest(unittest.TestCase):
    def test_five_hour_limit_requeues_without_using_retry_budget(self):
        message = "You've hit your 5-hour limit · resets 5:10pm (UTC)"
        database = Mock(side_effect=[[{"state": "running"}], [], []])
        cooldown, retry = Mock(), Mock()
        with patch.dict(landed.__globals__, q=database, kvset=cooldown, journal=Mock(),
                        agy_ok=lambda: True, agy_out=lambda: False, codex_ok=lambda: True, codex_out=lambda: False,
                        requeue=retry, log=Mock()):
            landed("run-id", 1, "act", False, message, "claude", False)
        self.assertEqual(cooldown.call_args.args[0], "claude_out_until")
        database.assert_called_with("update events set state='new', run=null where run=%s and state='taken'", "run-id")
        retry.assert_not_called()

    def test_fable_only_limit_hands_the_same_events_to_opus(self):
        message = "You've hit your Fable limit · resets Dec 1, 2am (UTC). Switch to another model to continue."
        database = Mock(side_effect=[[{"state": "running", "model": mochi["FABLE"]}], [], []])
        cooldown, retry = Mock(), Mock()
        with patch.dict(landed.__globals__, q=database, kvset=cooldown, journal=Mock(), requeue=retry, log=Mock()):
            landed("run-id", 1, "act", False, message, "claude", False, pinned=True)
        self.assertEqual(cooldown.call_args.args[0], "fable_out_until")
        database.assert_called_with("update events set state='new', run=null where run=%s and state='taken'", "run-id")
        retry.assert_not_called()
        claude_model = mochi["claude_model"]
        with patch.dict(claude_model.__globals__, fable_out=lambda: True):
            self.assertEqual(claude_model("act"), mochi["OPUS"])
        with patch.dict(claude_model.__globals__, fable_out=lambda: False):
            self.assertEqual((claude_model("act"), claude_model("check")), (mochi["FABLE"], mochi["OPUS"]))

    def test_a_named_model_limit_on_opus_leaves_claude_for_the_fallback(self):
        message = "You've hit your Opus limit · resets Dec 1, 2am (UTC). Switch to another model to continue."
        database = Mock(side_effect=[[{"state": "running", "model": mochi["OPUS"]}], [], []])
        cooldown, retry = Mock(), Mock()
        with patch.dict(landed.__globals__, q=database, kvset=cooldown, journal=Mock(),
                        agy_ok=lambda: True, agy_out=lambda: False, requeue=retry, log=Mock()):
            landed("run-id", 1, "act", False, message, "claude", False)
        self.assertEqual(cooldown.call_args.args[0], "claude_out_until")
        retry.assert_not_called()

    def test_agy_quota_falls_over_to_codex_without_burning_retries(self):
        message = "RESOURCE_EXHAUSTED: quota exceeded"
        database = Mock(side_effect=[[{"state": "running"}], [], []])
        cooldown, retry = Mock(), Mock()
        with patch.dict(landed.__globals__, q=database, kvset=cooldown, journal=Mock(),
                        claude_out=lambda: True, codex_ok=lambda: True, codex_out=lambda: False,
                        requeue=retry, log=Mock()):
            landed("run-id", 1, "act", False, message, "agy", False)
        self.assertTrue(cooldown.call_args.args[0].startswith("agy_out_until:"))
        database.assert_called_with("update events set state='new', run=null where run=%s and state='taken'", "run-id")
        retry.assert_not_called()

    def test_codex_quota_falls_over_to_agy_without_burning_retries(self):
        message = "You've hit your 5-hour limit"
        database = Mock(side_effect=[[{"state": "running"}], [], []])
        cooldown, retry = Mock(), Mock()
        with patch.dict(landed.__globals__, q=database, kvset=cooldown, journal=Mock(),
                        claude_out=lambda: True, agy_ok=lambda: True, agy_out=lambda: False,
                        requeue=retry, log=Mock()):
            landed("run-id", 1, "act", False, message, "codex", False)
        self.assertTrue(cooldown.call_args.args[0].startswith("codex_out_until:"))
        database.assert_called_with("update events set state='new', run=null where run=%s and state='taken'", "run-id")
        retry.assert_not_called()

    def test_other_failures_and_pinned_quota_keep_normal_retry(self):
        cases = (
            ("claude", "tool hit the 5-hour timeout", False),
            ("agy", "unexpected crash", False),
            ("agy", "quota exceeded", True),
            ("codex", "You've hit your 5-hour limit", True),
        )
        for backend, message, pinned in cases:
            with self.subTest(backend=backend, pinned=pinned):
                retry, cooldown = Mock(), Mock()
                with patch.dict(landed.__globals__, q=Mock(return_value=[{"state": "running"}]),
                                journal=Mock(), requeue=retry, kvset=cooldown,
                                claude_out=lambda: True, agy_ok=lambda: True, agy_out=lambda: False,
                                codex_ok=lambda: True, codex_out=lambda: False, log=Mock()):
                    landed("run-id", 1, "act", False, message, backend, False, pinned=pinned)
                retry.assert_called_once_with("run-id", message)
                if not pinned:
                    cooldown.assert_not_called()

    def test_agy_success_stores_prefixed_session_for_resume(self):
        database = Mock(side_effect=[[{"state": "running"}], [], [], [], [{"checks": 2}], [], [], []])
        with patch.dict(landed.__globals__, q=database, journal=Mock(), ME="home"):
            landed("run-id", 7, "act", True, "All done.\nSTATE: nothing", "agy", False, "cid-123")
        self.assertIn(
            ("update convs set session=%s, node=%s where id=%s", "agy:cid-123", "home", 7),
            [c.args for c in database.call_args_list],
        )

    def test_agy_result_parses_stream_json_and_errors(self):
        stream = "\n".join([
            json.dumps({"event": "init", "conversation_id": "c-1", "init": {}}),
            json.dumps({"event": "step_update", "step_update": {"text_delta": "partial"}}),
            json.dumps({"event": "result", "result": {"conversation_id": "c-1", "status": "SUCCESS", "response": "final answer"}}),
        ])
        self.assertEqual(agy_result(stream, ""), (True, "final answer", "c-1"))
        err_stream = json.dumps({"event": "result", "result": {"conversation_id": "c-2", "status": "ERROR", "error": "quota reached"}})
        self.assertEqual(agy_result(err_stream, "stderr"), (False, "quota reached", "c-2"))
        self.assertEqual(agy_result("not json", "boom"), (False, "boom", None))

    def test_agy_env_strips_billed_credentials(self):
        cleaned = agy_env({"HOME": "/home/user", "GEMINI_API_KEY": "secret", "AGY_ADC_AUTH": "true"})
        self.assertEqual(cleaned, {"HOME": "/home/user"})

    def test_pick_backend_and_aliases(self):
        self.assertEqual(normalize_backend("gemini"), "agy")
        self.assertEqual(normalize_backend("gemini-4-neon"), "agy")
        self.assertEqual(normalize_backend("codex"), "codex")
        with patch.dict(pick_backend.__globals__, claude_out=lambda: False, agy_ok=lambda: True, agy_out=lambda: False,
                        codex_ok=lambda: True, codex_out=lambda: False):
            self.assertEqual(pick_backend(None), "claude")
            self.assertEqual(pick_backend("agy"), "agy")
        with patch.dict(pick_backend.__globals__, claude_out=lambda: True, agy_ok=lambda: True, agy_out=lambda: False,
                        codex_ok=lambda: True, codex_out=lambda: False):
            self.assertEqual(pick_backend(None), "agy")
        with patch.dict(pick_backend.__globals__, claude_out=lambda: True, agy_ok=lambda: True, agy_out=lambda: True,
                        codex_ok=lambda: True, codex_out=lambda: False):
            self.assertEqual(pick_backend(None), "codex")
