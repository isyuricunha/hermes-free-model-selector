# Free Model Selector

A Hermes Agent plugin that browses configured/authenticated provider catalogs and displays only model IDs ending in `:free` or `-free` (case-insensitive). No inference, new credentials, dependencies, or core patches.

## Usage

- `/freemodel` opens a provider and model choice flow.
- `/freemodel kilocode` opens a particular provider (use the displayed slug).
- `/freemodel --list` shows provider counts.
- `/freemodel <provider> --list` shows exact native model-switch commands.
- `/freemodel --refresh` requests Hermes' native catalog refresh.

The final choice returns a ready-to-send native `/model ... --provider ... --session` command. It does not itself change a session model: the documented plugin API exposes choice prompts but not a session model setter. Native `/model` remains untouched. The plugin uses Hermes' current catalog caches by default; explicit refresh can take longer.

The suffix is a naming convention, not proof of price or entitlement. Models without these suffixes (including genuinely free models) are deliberately omitted. Some providers restrict free API access, and fallback policies are not changed.

## Compatibility

Tested against Hermes Agent's v0.23.3-era picker API. The only internal dependency is isolated in `load_rows`; plugin registration and choice prompts use the documented plugin API.

## Local install

Copy this repository's `plugin.yaml` and `__init__.py` into `~/.hermes/plugins/free-model-selector/`, then run `hermes plugins enable free-model-selector`. Follow Hermes' activation/restart report. To disable: `hermes plugins disable free-model-selector`.

Run `python3 -m unittest discover -s tests -v` from the repository root.

References: [Hermes plugin guide](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins), [slash commands](https://hermes-agent.nousresearch.com/docs/reference/slash-commands).
