"""Free model browser for Hermes Agent, with no inference calls."""
from __future__ import annotations

import logging
import re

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
        rows = load_rows(refresh="--refresh" in args)
    except Exception:
        LOG.exception("Unable to load Hermes model picker catalog")
        return "Free model catalog unavailable. Try /freemodel --refresh or /model."
    if positional:
        rows = [r for r in rows if r["slug"].casefold() == positional[0].casefold()]
    if not rows:
        return "No models ending in :free or -free were found. Try /freemodel --refresh."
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


def register(ctx):
    ctx.register_command("freemodel", handler=lambda raw_args: handle(ctx, raw_args),
                         description="Browse free models (:free / -free)",
                         args_hint="[provider] [--list] [--refresh]")
