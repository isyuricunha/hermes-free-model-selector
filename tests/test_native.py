import importlib.util
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock
import sys

spec = importlib.util.spec_from_file_location("selector_native", Path(__file__).parents[1]/"__init__.py")
selector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selector)

class Adapter:
    def get_session_model_settings(self, source):
        return dict(session_key="topic", provider="kilocode", model="a:free")
    def list_session_model_picker_providers(self, source, **kwargs):
        return [dict(slug="kilocode", name="Kilo", models=["a:free", "b-free", "paid"])]
    async def send_model_picker(self, **kwargs):
        self.picker = kwargs
        return SimpleNamespace(success=True)

class Runner:
    def __init__(self):
        self.adapter = Adapter()
        self._handle_model_command = AsyncMock(return_value="Model switched")
    def _normalize_source_for_session_key(self, source):
        return source
    def _session_key_for_source(self, source):
        return "topic"
    def _delivery_adapter_for(self, source):
        return self.adapter
    def _thread_metadata_for_source(self, source):
        return {"thread_id": 42}

class NativeTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.runner = Runner()
        self.native = selector.NativePicker()
        self.native.observe(gateway=self.runner)
        self.source = SimpleNamespace(chat_id="123", user_id="owner", thread_id=42)
        modules = {}
        actor = ModuleType("gateway.approval_actor")
        actor.opener_authority = lambda e: {"requester_id": e.source.user_id}
        event = ModuleType("gateway.platforms.event")
        event.MessageEvent = SimpleNamespace
        modules[actor.__name__] = actor
        modules[event.__name__] = event
        self.modules = patch.dict(sys.modules, modules)
        self.modules.start()
        self.addCleanup(self.modules.stop)

    async def test_native_picker_and_switch(self):
        self.assertTrue(await self.native.open(self.source, "topic"))
        p = self.runner.adapter.picker
        self.assertEqual(p["providers"][0]["models"], ["a:free", "b-free"])
        self.assertEqual(p["providers"][0]["total_models"], 2)
        self.assertEqual(p["metadata"], {"thread_id": 42})
        cb = p["on_model_selected"]
        self.assertEqual(cb.prompt_authority["requester_id"], "owner")
        self.assertIn("Invalid", await cb("123", "paid", "kilocode"))
        self.assertIn("Invalid", await cb("other", "a:free", "kilocode"))
        self.runner._handle_model_command.assert_not_awaited()
        self.assertEqual(await cb("123", "b-free", "kilocode"), "Model switched")
        e = self.runner._handle_model_command.await_args.args[0]
        self.assertEqual(e.text, "/model b-free --provider kilocode --session")
        self.assertIs(e.source, self.source)
        self.assertIn("Invalid", await cb("123", "a:free", "kilocode"))
        self.runner._handle_model_command.assert_awaited_once()

    async def test_wrong_session(self):
        self.assertFalse(await self.native.open(self.source, "wrong"))
    async def test_missing_actor(self):
        self.source.user_id = ""
        self.assertFalse(await self.native.open(self.source, "topic"))
    async def test_provider_filter(self):
        self.assertFalse(await self.native.open(self.source, "topic", "cline"))
    async def test_stale_session(self):
        self.assertTrue(await self.native.open(self.source, "topic"))
        self.runner._session_key_for_source = lambda _: "another"
        cb = self.runner.adapter.picker["on_model_selected"]
        self.assertIn("Session changed", await cb("123", "a:free", "kilocode"))
        self.runner._handle_model_command.assert_not_awaited()
