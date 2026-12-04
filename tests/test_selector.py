import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("selector", Path(__file__).parents[1] / "__init__.py")
selector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selector)

ROWS = [{"slug": "kilo", "name": "Kilo", "models": ["a:free", "b-free", "paid", "a:free", "free-trial", "x-free-preview"]},
        {"slug": "paid", "name": "Paid", "models": ["premium"]}]

class Context:
    def __init__(self, answers=()):
        self.answers = iter(answers)
        self.questions = []
    def ask_choice(self, question, choices):
        self.questions.append((question, choices))
        return next(self.answers, None)
    def register_skill(self, name, path, description):
        self.skill = (name, path, description)
    def register_hook(self, name, handler):
        self.hook = (name, handler)
    def register_command(self, name, **kwargs):
        self.name, self.handler = name, kwargs["handler"]

class SelectorTests(unittest.TestCase):
    def test_suffix(self):
        for model in ["a:free", "org/a-free", "A-FREE"]:
            self.assertTrue(selector.is_free(model))
        for model in ["free", "a-free-preview", "a:free2", "a:free --global", None]:
            self.assertFalse(selector.is_free(model))
    def test_rows(self):
        self.assertEqual(selector.filter_rows(ROWS), [{"slug": "kilo", "name": "Kilo", "models": ["a:free", "b-free"]}])
    def test_command(self):
        self.assertEqual(selector.command_for("kilo", "a:free"), "/model a:free --provider kilo --session")
        with self.assertRaises(ValueError):
            selector.command_for("kilo", "paid")
    def test_list(self):
        with patch.object(selector, "load_rows", return_value=selector.filter_rows(ROWS)):
            result = selector.handle(Context(), "kilo --list")
            self.assertIn("a:free", result)
            self.assertNotIn("premium", result)
    def test_choice(self):
        with patch.object(selector, "load_rows", return_value=selector.filter_rows(ROWS)):
            result = selector.handle(Context(["1"]), "")
            self.assertIn("/model b-free --provider kilo --session", result)
    def test_pagination(self):
        self.assertEqual(selector.choose(Context(["next", "7"]), "Choose", list(map(str, range(12)))), 7)
    def test_cancel(self):
        self.assertIsNone(selector.choose(Context(["cancel"]), "Choose", ["a"]))
    def test_register(self):
        ctx = Context()
        selector.register(ctx)
        self.assertEqual(ctx.name, "freemodel")
        self.assertTrue(ctx.skill[1].is_file())
    def test_refresh(self):
        with patch.object(selector, "load_rows", return_value=[]) as load:
            selector.handle(Context(), "--refresh")
            load.assert_called_once_with(refresh=True)
    def test_provider_aliases_and_exact_precedence(self):
        zen = dict(slug="opencode-zen", name="OpenCode", models=["live-free"])
        other = dict(slug="opencode", name="Other", models=["different-free"])
        go = dict(slug="opencode-go", name="Go", models=["go-free"])
        def normalize(s):
            return {"opencode-zen": "opencode", "zen": "opencode"}.get(s.lower(), s.lower())
        with patch.object(selector, "canonical_provider", side_effect=normalize):
            self.assertEqual(selector.match_provider([zen, go], "OPENCODE"), [zen])
            self.assertEqual(selector.match_provider([zen, other], "opencode"), [other])
            self.assertEqual(selector.match_provider([zen, other], "zen"), [])
            self.assertEqual(selector.match_provider([zen, go], "opencode-go"), [go])

    def test_live_opencode_intersection_and_no_curated_fallback(self):
        rows = [
            dict(slug="opencode-zen", name="OpenCode",
                 models=["live-free", "muse-spark-1.3-contributor-free"]),
            dict(slug="kilo", name="Kilo", models=["a:free"]),
        ]
        def normalize(s):
            return "opencode" if s in ("opencode-zen", "opencode", "zen") else s
        with patch.object(selector, "canonical_provider", side_effect=normalize):
            with patch.object(selector, "live_opencode_models", return_value=["live-free", "paid"]) as probe:
                filtered, failed = selector.available_rows(rows, "opencode")
                self.assertEqual(filtered, [{**rows[0], "models": ["live-free"]}])
                self.assertEqual(failed, [])
                probe.assert_called_once_with("opencode-zen", "live-free")
            with patch.object(selector, "live_opencode_models", return_value=None):
                self.assertEqual(selector.available_rows(rows), ([rows[1]], ["opencode-zen"]))
            with patch.object(selector, "live_opencode_models", return_value=[]):
                self.assertEqual(selector.available_rows(rows, "opencode"), ([], []))
            with patch.object(selector, "live_opencode_models", side_effect=RuntimeError("unavailable")):
                self.assertEqual(selector.available_rows(rows, "opencode"), ([], ["opencode-zen"]))

    def test_text_list_alias_uses_live_catalog(self):
        rows = [dict(slug="opencode-zen", name="OpenCode", models=["live-free", "retired-free"])]
        with patch.object(selector, "load_rows", return_value=rows), \
             patch.object(selector, "canonical_provider", return_value="opencode"), \
             patch.object(selector, "live_opencode_models", return_value=["live-free"]):
            reply = selector.handle(Context(), "opencode --list")
            self.assertIn("/model live-free --provider opencode-zen --session", reply)
            self.assertNotIn("retired-free", reply)

    def test_invalid_flag(self):
        self.assertIn("Usage:", selector.handle(Context(), "--global"))
