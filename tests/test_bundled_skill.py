import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bundled_skill_plugin", ROOT / "__init__.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

class BundledSkillTests(unittest.TestCase):
    def test_registration_and_packaged_content(self):
        ctx = Mock()
        plugin.register(ctx)
        ctx.register_skill.assert_called_once()
        args, kwargs = ctx.register_skill.call_args
        self.assertEqual(args[0], 'selecting-free-models')
        self.assertEqual(args[1], ROOT / "skills" / 'selecting-free-models' / "SKILL.md")
        self.assertEqual(kwargs["description"], 'Browse free-suffix models and safely guide session switching.')
        content = args[1].read_text(encoding="utf-8")
        self.assertTrue(content.startswith("---\nname: " + args[0] + "\ndescription: "))
        self.assertIn(kwargs["description"], content)
        self.assertLess(len(content.splitlines()), 500)
