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
    def test_refresh(self):
        with patch.object(selector, "load_rows", return_value=[]) as load:
            selector.handle(Context(), "--refresh")
            load.assert_called_once_with(refresh=True)
    def test_invalid_flag(self):
        self.assertIn("Usage:", selector.handle(Context(), "--global"))
