---
name: selecting-free-models
description: Browse free-suffix models and safely guide session switching.
---

# Selecting free-suffix models

Use this skill when the user asks which configured providers advertise free-suffix chat models or wants to switch the current session. The plugin exposes a user-facing slash command, not an agent inference tool.

- /freemodel opens the native chooser where supported.
- /freemodel --list lists provider counts.
- /freemodel PROVIDER --list lists native session-scoped model switch commands for exact advertised IDs.
- /freemodel --refresh requests a refreshed provider catalog.
- /freemodel PROVIDER opens a provider-specific picker.

A model ID ending in :free or -free is a naming convention, not proof of price, entitlement, quota, quality, or working inference. Models without these suffixes are omitted even if they are free. OpenCode Zen and Go require exact live catalog membership; unavailable endpoints are omitted, never replaced by guessed IDs. Provider aliases are resolved by Hermes, with exact configured slugs taking precedence.

Present the exact command returned by the selector. Do not invent a model ID or endpoint, perform an inference probe without authorization, or change global defaults or fallback chains. The native picker may change the current session after the user's selection; incompatible adapters return a native /model command for the user to send. Do not claim the model works merely because it was listed.
