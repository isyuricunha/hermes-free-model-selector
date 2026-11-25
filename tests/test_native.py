import importlib.util
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock
import sys
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar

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

    def multiplex(self):
        active = ContextVar("active_profile", default=None)
        run = ModuleType("gateway.run")

        @contextmanager
        def scope(home):
            token = active.set(home)
            try:
                yield
            finally:
                active.reset(token)

        run._profile_runtime_scope = scope
        self.runner.config = SimpleNamespace(multiplex_profiles=True)
        self.runner._resolve_profile_home_for_source = lambda source: source.profile_home
        modules = patch.dict(sys.modules, {"gateway.run": run})
        modules.start()
        self.addCleanup(modules.stop)
        return active, scope

    async def test_deferred_callbacks_isolate_profiles_and_worker_threads(self):
        active, scope = self.multiplex()
        primary = Path("/profiles/default")
        secondary = Path("/profiles/yue")
        self.source.profile_home = primary
        other = SimpleNamespace(chat_id="456", user_id="owner", thread_id=42,
                                profile_home=secondary)
        self.runner._session_key_for_source = lambda source: source.chat_id
        self.runner.adapter.get_session_model_settings = lambda source: dict(
            session_key=source.chat_id, provider="kilocode", model="a:free")

        async def switch(event):
            self.assertEqual(active.get(), event.source.profile_home)
            await asyncio.sleep(0)
            self.assertEqual(await asyncio.to_thread(active.get), event.source.profile_home)
            return "Model switched"

        self.runner._handle_model_command.side_effect = switch
        with scope(primary):
            self.assertTrue(await self.native.open(self.source, "123"))
            first = self.runner.adapter.picker["on_model_selected"]
        with scope(secondary):
            self.assertTrue(await self.native.open(other, "456"))
            second = self.runner.adapter.picker["on_model_selected"]
        self.assertIsNone(active.get())
        with scope(Path("/profiles/unrelated")):
            self.assertEqual(await asyncio.gather(first("123", "a:free", "kilocode"),
                                                 second("456", "b-free", "kilocode")),
                             ["Model switched", "Model switched"])
            self.assertEqual(active.get(), Path("/profiles/unrelated"))
        self.assertIsNone(active.get())

    async def test_changed_profile_rejects_selection(self):
        active, _ = self.multiplex()
        self.source.profile_home = Path("/profiles/default")
        self.assertTrue(await self.native.open(self.source, "topic"))
        cb = self.runner.adapter.picker["on_model_selected"]
        self.source.profile_home = Path("/profiles/yue")
        self.assertIn("Profile changed", await cb("123", "a:free", "kilocode"))
        self.runner._handle_model_command.assert_not_awaited()
        self.assertIsNone(active.get())

    async def test_missing_multiplex_profile_fails_closed(self):
        self.multiplex()
        self.source.profile_home = None
        self.assertFalse(await self.native.open(self.source, "topic"))
        self.runner._handle_model_command.assert_not_awaited()

    async def test_scope_restored_after_switch_exception(self):
        active, scope = self.multiplex()
        self.source.profile_home = Path("/profiles/yue")
        self.assertTrue(await self.native.open(self.source, "topic"))
        cb = self.runner.adapter.picker["on_model_selected"]
        self.runner._handle_model_command.side_effect = RuntimeError("switch failed")
        with scope(Path("/profiles/default")):
            with self.assertRaisesRegex(RuntimeError, "switch failed"):
                await cb("123", "a:free", "kilocode")
            self.assertEqual(active.get(), Path("/profiles/default"))
        self.assertIsNone(active.get())

    async def test_opencode_alias_and_live_selection_recheck_in_profile_scope(self):
        active, scope = self.multiplex()
        home = Path("/profiles/yue")
        self.source.profile_home = home
        self.runner.adapter.list_session_model_picker_providers = lambda *a, **kw: [
            dict(slug="opencode-zen", name="OpenCode", models=["live-free", "retired-free"])]
        calls = []
        def live(slug, model):
            self.assertEqual(active.get(), home)
            calls.append((slug, model))
            return ["live-free"] if len(calls) == 1 else []
        with patch.object(selector, "canonical_provider", return_value="opencode"), patch.object(selector, "live_opencode_models", side_effect=live):
            self.assertTrue(await self.native.open(self.source, "topic", "opencode"))
            picker = self.runner.adapter.picker
            self.assertEqual(picker["providers"][0]["models"], ["live-free"])
            self.assertIn("no longer verified", await picker["on_model_selected"]("123", "live-free", "opencode-zen"))
            self.runner._handle_model_command.assert_not_awaited()
        self.assertIsNone(active.get())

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
