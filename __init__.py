"""Free model browser for Hermes Agent, with no inference calls."""
from __future__ import annotations

import asyncio
import logging
import re
import weakref
from contextlib import nullcontext

LOG = logging.getLogger(__name__)
PAGE_SIZE = 6
FREE = re.compile(r"(?::free|-free)$", re.IGNORECASE)
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/@+~-]*$")
SAFE_PROVIDER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")


def is_free(model):
    return isinstance(model, str) and bool(FREE.search(model)) and bool(SAFE_ID.fullmatch(model))


def filter_rows(rows):
    result = []
    for row in rows:
        slug = row.get("slug")
        if not isinstance(slug, str) or not SAFE_PROVIDER.fullmatch(slug):
            continue
        models = list(dict.fromkeys(m for m in row.get("models", []) if is_free(m)))
        if models:
            result.append({"slug": slug, "name": str(row.get("name") or slug), "models": sorted(models, key=str.casefold)})
    return sorted(result, key=lambda row: row["name"].casefold())


def load_rows(refresh=False):
    # One compatibility boundary: reuse the installed Hermes picker/catalog implementation.
    from hermes_cli.config import load_config
    from hermes_cli.model_switch_providers import list_picker_providers
    cfg = load_config()
    model = cfg.get("model") or {}
    if not isinstance(model, dict):
        model = {"default": str(model)}
    return filter_rows(list_picker_providers(
        current_provider=model.get("provider") or "",
        current_base_url=model.get("base_url") or "",
        current_model=model.get("default") or "",
        user_providers=cfg.get("providers") or {},
        custom_providers=cfg.get("custom_providers") or [],
        include_moa=False,
        max_models=None,
        non_blocking_catalogs=not refresh,
        probe_custom_providers=refresh,
        refresh=refresh,
    ))


def canonical_provider(slug):
    """Use Hermes' alias registry; exact matching still works on older installs."""
    try:
        from hermes_cli.providers import normalize_provider
    except ImportError:
        return slug.casefold()
    return normalize_provider(slug) or slug.casefold()


def match_provider(rows, provider):
    if not provider:
        return rows
    exact = [r for r in rows if r["slug"].casefold() == provider.casefold()]
    if exact:
        return exact
    canonical = canonical_provider(provider)
    matches = [r for r in rows if canonical_provider(r["slug"]) == canonical]
    # Do not silently choose between multiple configured endpoints.
    return matches if len(matches) == 1 else []


def live_opencode_models(slug, candidate):
    """Use the same runtime credentials/endpoint as native model switching.

    The normal picker merges live and curated lists, so it cannot prove that
    an OpenCode model is advertised by the actual endpoint.
    """
    from hermes_cli.models import fetch_api_models
    from hermes_cli.runtime_provider import resolve_runtime_provider

    runtime = resolve_runtime_provider(requested=slug, target_model=candidate)
    if canonical_provider(str(runtime.get("provider") or "")) != canonical_provider(slug):
        return None
    if not runtime.get("api_key") or not runtime.get("base_url"):
        return None
    return fetch_api_models(runtime["api_key"], runtime["base_url"])


def available_rows(rows, provider=None):
    """Restrict Zen/Go to the live catalog; never resurrect curated-only IDs."""
    result = []
    unavailable = []
    for row in match_provider(rows, provider):
        slug = row["slug"]
        if canonical_provider(slug) not in {"opencode", "opencode-go"}:
            result.append(row)
            continue
        try:
            live = live_opencode_models(slug, row["models"][0])
        except Exception:
            # No raw credential-resolution errors or response bodies in logs.
            LOG.warning("Live OpenCode catalog unavailable for %s", slug)
            live = None
        if live is None:
            unavailable.append(slug)
            continue
        # Restrict the native chat picker (which already excludes non-chat
        # routes) to exact IDs advertised by the real endpoint.
        advertised = set(live)
        models = [model for model in row["models"] if model in advertised]
        if models:
            result.append({**row, "models": models})
    return result, unavailable


def empty_catalog_message(unavailable):
    if unavailable:
        return "Live OpenCode catalog unavailable. No unverified models shown. Try /freemodel --refresh."
    return "No models ending in :free or -free were found. Try /freemodel --refresh."


def command_for(slug, model):
    if not SAFE_PROVIDER.fullmatch(slug) or not is_free(model):
        raise ValueError("Invalid free model route")
    return f"/model {model} --provider {slug} --session"


def choose(ctx, question, entries):
    page = 0
    while True:
        start = page * PAGE_SIZE
        choices = [{"value": str(i), "label": label} for i, label in enumerate(entries[start:start + PAGE_SIZE], start)]
        if page:
            choices.append({"value": "prev", "label": "Previous page"})
        if start + PAGE_SIZE < len(entries):
            choices.append({"value": "next", "label": "Next page"})
        choices.append({"value": "cancel", "label": "Cancel"})
        answer = ctx.ask_choice(f"{question} ({page + 1}/{(len(entries) + PAGE_SIZE - 1) // PAGE_SIZE})", choices)
        if answer == "next":
            page += 1
        elif answer == "prev":
            page -= 1
        elif answer is None or answer == "cancel":
            return None
        elif isinstance(answer, str) and answer.isdecimal():
            i = int(answer)
            if start <= i < min(start + PAGE_SIZE, len(entries)):
                return i
            return None
        else:
            return None


def handle(ctx, raw_args):
    args = raw_args.split()
    if any(a.startswith("--") and a not in {"--refresh", "--list"} for a in args):
        return "Usage: /freemodel [provider] [--list] [--refresh]"
    positional = [a for a in args if not a.startswith("--")]
    if len(positional) > 1:
        return "Usage: /freemodel [provider] [--list] [--refresh]"
    try:
        rows, unavailable = available_rows(load_rows(refresh="--refresh" in args),
                                           positional[0] if positional else None)
    except Exception:
        LOG.exception("Unable to load Hermes model picker catalog")
        return "Free model catalog unavailable. Try /freemodel --refresh or /model."
    if not rows:
        return empty_catalog_message(unavailable)
    summary = "\n".join(f"{r['name']} ({r['slug']}): {len(r['models'])}" for r in rows)
    if "--list" in args:
        if positional:
            return "\n".join([summary, *[command_for(rows[0]["slug"], m) for m in rows[0]["models"]]])
        return summary + "\nUse /freemodel <provider> --list to see model IDs."
    if len(rows) == 1:
        row = rows[0]
    else:
        idx = choose(ctx, "Select a provider · free model IDs only", [f"{r['name']} ({len(r['models'])})" for r in rows])
        if idx is None:
            return summary + "\nUse /freemodel <provider> --list."
        row = rows[idx]
    idx = choose(ctx, row["name"] + " · Select a free model", row["models"])
    if idx is None:
        return "\n".join([row["name"], *[command_for(row["slug"], m) for m in row["models"]]])
    return "Send this native Hermes command to switch the current session:\n" + command_for(row["slug"], row["models"][idx]) + "\nFree suffixes do not guarantee access or unlimited usage."


class NativePicker:
    """Use the gateway's authorized command context and existing adapter picker.

    The ingress hook only remembers the runner; it does not inspect, rewrite,
    or act on inbound events. The registered command is the authorization boundary.
    """
    def __init__(self):
        self._runner = None

    def observe(self, gateway=None, **_):
        if gateway is not None:
            self._runner = weakref.ref(gateway)

    async def open(self, source, session_key, provider=None):
        runner = self._runner() if self._runner else None
        if runner is None or source is None or not session_key or not getattr(source, "user_id", None):
            return False
        from gateway.approval_actor import opener_authority
        from gateway.platforms.event import MessageEvent

        # The adapter's documented accessors read the correct profile and session.
        normalized = await asyncio.to_thread(runner._normalize_source_for_session_key, source)
        if runner._session_key_for_source(normalized) != session_key:
            return False
        adapter = runner._delivery_adapter_for(normalized)
        if adapter is None or not all(callable(getattr(adapter, name, None)) for name in (
            "get_session_model_settings", "list_session_model_picker_providers", "send_model_picker"
        )):
            return False
        if not callable(getattr(runner, "_handle_model_command", None)):
            return False
        # Native /model captures the routed home before the deferred picker callback.
        # In multiplex mode a tap can arrive with no scope (or another profile's).
        multiplexed = bool(getattr(getattr(runner, "config", None), "multiplex_profiles", False))
        profile_home = None
        runtime_scope = None
        if multiplexed:
            from gateway.run import _profile_runtime_scope
            profile_home = runner._resolve_profile_home_for_source(source)
            if profile_home is None:
                return False
            runtime_scope = _profile_runtime_scope

        with runtime_scope(profile_home) if runtime_scope else nullcontext():
            settings = await asyncio.to_thread(adapter.get_session_model_settings, normalized)
            raw = await asyncio.to_thread(adapter.list_session_model_picker_providers, normalized,
                                          max_models=None, include_moa=False)
            if not settings or settings.get("session_key") != session_key or raw is None:
                return False
            candidates = await asyncio.to_thread(match_provider, filter_rows(raw), provider)
            rows, unavailable = await asyncio.to_thread(available_rows, candidates)
        if not rows:
            # A verified empty or unavailable live catalog must not fall through
            # to a second, potentially differently scoped model picker.
            return empty_catalog_message(unavailable) if candidates else False
        for row in rows:
            row["total_models"] = len(row["models"])
            row["is_current"] = row["slug"] == settings.get("provider")
        allowed = {(row["slug"], model) for row in rows for model in row["models"]}
        opener = MessageEvent(text="/freemodel", source=source)
        selected = False

        async def on_selected(chat_id, model_id, provider_slug):
            nonlocal selected
            if selected or str(chat_id) != str(normalized.chat_id) or (provider_slug, model_id) not in allowed:
                return "Invalid or expired free model selection."
            # Rebind the opening profile for both route checks and the native
            # switch. asyncio.to_thread inherits this context, unlike os.environ.
            current_multiplex = bool(getattr(getattr(runner, "config", None),
                                             "multiplex_profiles", False))
            if current_multiplex != multiplexed:
                return "Profile changed. Open /freemodel again."
            with runtime_scope(profile_home) if runtime_scope else nullcontext():
                if multiplexed:
                    try:
                        current_home = runner._resolve_profile_home_for_source(source)
                    except Exception:
                        return "Profile changed. Open /freemodel again."
                    if current_home != profile_home:
                        return "Profile changed. Open /freemodel again."
                # Do not let a stale button apply to a different routed conversation.
                if runner._session_key_for_source(normalized) != session_key:
                    return "Session changed. Open /freemodel again."
                selected = True
                if canonical_provider(provider_slug) in {"opencode", "opencode-go"}:
                    try:
                        live = await asyncio.to_thread(live_opencode_models, provider_slug, model_id)
                    except Exception:
                        live = None
                    if live is None or model_id not in live:
                        return "Model no longer verified by OpenCode. Open /freemodel again."
                # Delegate to the SAME locked native /model implementation, including
                # its guard, provider resolution, persistence and session handling.
                event = MessageEvent(text=command_for(provider_slug, model_id), source=source)
                reply = await runner._handle_model_command(event)
                return reply or ""

        on_selected.prompt_authority = opener_authority(opener)
        if not on_selected.prompt_authority:
            return False
        result = await adapter.send_model_picker(
            chat_id=normalized.chat_id, providers=rows,
            current_model=settings.get("model", ""), current_provider=settings.get("provider", ""),
            session_key=session_key, on_model_selected=on_selected,
            metadata=runner._thread_metadata_for_source(normalized),
        )
        return bool(result.success)


def register(ctx):
    from pathlib import Path
    ctx.register_skill('selecting-free-models', Path(__file__).resolve().parent / "skills" / 'selecting-free-models' / "SKILL.md", description='Browse free-suffix models and safely guide session switching.')
    native = NativePicker()
    ctx.register_hook("pre_gateway_dispatch", native.observe)

    async def command(raw_args, *, source=None, session_key="", platform=None, **_):
        args = raw_args.split()
        # Explicit refresh/list and older adapters retain the original safe fallback.
        if len(args) <= 1 and not any(a.startswith("--") for a in args):
            try:
                outcome = await native.open(source, session_key, args[0] if args else None)
                if isinstance(outcome, str):
                    return outcome
                if outcome:
                    return None
            except Exception:
                LOG.exception("Native free model picker unavailable")
        runner = native._runner() if native._runner else None
        if source is not None and runner is not None and getattr(
                getattr(runner, "config", None), "multiplex_profiles", False):
            try:
                from gateway.run import _profile_runtime_scope
                home = runner._resolve_profile_home_for_source(source)
                if home is None:
                    return "Profile unavailable. Open /freemodel again."
                with _profile_runtime_scope(home):
                    return await asyncio.to_thread(handle, ctx, raw_args)
            except Exception:
                LOG.exception("Scoped free model catalog unavailable")
                return "Profile catalog unavailable. Try /freemodel --refresh."
        return await asyncio.to_thread(handle, ctx, raw_args)

    ctx.register_command("freemodel", handler=command,
                         description="Browse free models (:free / -free)",
                         args_hint="[provider] [--list] [--refresh]")
