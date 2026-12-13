# Hermes Free Model Selector

A Hermes Agent plugin that browses configured/authenticated provider catalogs and displays only model IDs ending in `:free` or `-free` (case-insensitive). No inference, new credentials, dependencies, or core patches.

## Purpose and use cases

Reduce friction when selecting models explicitly labeled with a free suffix. Reuse configured provider catalogs and Hermes model-switch validation without making inference requests or treating the suffix as a pricing guarantee.

Typical use cases:

- List free-suffix models available in an authenticated provider catalog.
- Switch the current session to an exact listed model on a compatible gateway.
- Refresh provider catalogs after a model is added or removed.

## Usage

- `/freemodel` opens a provider and model choice flow.
- `/freemodel kilocode` opens a particular provider. Hermes provider aliases are accepted (`opencode`, `opencode-zen`, `zen`; `opencode-go` remains distinct). Exact configured slugs take precedence; ambiguous aliases do not select an endpoint.
- `/freemodel --list` shows provider counts.
- `/freemodel <provider> --list` shows exact native model-switch commands.
- `/freemodel --refresh` requests Hermes' native catalog refresh.

On compatible gateway adapters, the default command uses Hermes' native inline model picker and immediately applies the selected model to the current session. The existing native model switch validates the route and applies its normal guards. The opener's authority, session route and exact displayed free model pair are checked. In multiplex mode the picker captures the routed profile home at open time and restores Hermes' native profile runtime scope for the deferred selection, including worker-thread credential resolution. A changed or unresolved profile cannot apply the selection; standalone gateways keep their original behavior. No credentials are copied or changed. Other surfaces, explicit refresh/list, or incompatible Hermes versions retain the original chooser/ready-to-send command fallback. Native `/model` remains untouched.

The suffix is a naming convention, not proof of price or entitlement. Models without these suffixes (including genuinely free models) are deliberately omitted. OpenCode Zen/Go rows additionally require exact membership in the live `/models` response from the runtime-resolved endpoint, checked at picker open and again at inline selection. The native chat catalog is intersected with this live list; curated-only or retired IDs are never used as fallback. If the endpoint cannot be verified, its row is omitted (a targeted request reports the unavailable catalog). Other providers retain their native catalogs. Listing does not prove inference entitlement or availability; no inference probes are sent. Native privacy/cost guards and fallback policies are unchanged.

## Compatibility

Targets Hermes Agent 1.0.0 and compatible later 1.x releases. Earlier picker validation used a pre-1.0 host; verify live selection on your installed release. Native integration is isolated in `NativePicker`: the ingress hook remembers the gateway, documented adapter accessors read session settings and catalog, and the adapter draws the native picker. The gateway's private `_handle_model_command` is used for model switching (the same approach documented for the Inline platform plugin). This is version-sensitive; feature detection and fallback avoid core monkeypatches. The hook does not consume or rewrite messages. No configuration or global model changes. See the [platform adapter guide](https://hermes-agent.nousresearch.com/docs/developer-guide/adding-platform-adapters).

## Local install

Install and manage the complete package in the intended Hermes profile:

```bash
hermes plugins install isyuricunha/hermes-free-model-selector --enable
hermes plugins show free-model-selector
hermes plugins doctor free-model-selector --ci
```

Follow Hermes' activation report. Check `/freemodel --list` in the target conversation before switching models. Update with `hermes plugins update free-model-selector`; disable with `hermes plugins disable free-model-selector`.

Run `python3 -m unittest discover -s tests -v` from the repository root. Regression coverage includes concurrent deferred selections across two profiles, context propagation into worker threads, rejection of changed or missing routes, and scope restoration on exceptions. See Hermes' [multiplexing gateway internals](https://hermes-agent.nousresearch.com/docs/developer-guide/multiplexing-gateway) for the native scope contract.

References: [Hermes plugin guide](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins), [slash commands](https://hermes-agent.nousresearch.com/docs/reference/slash-commands).

Native integration requires Hermes' in-process plugin mode (a locally installed in-process configuration). Isolated plugin hosts do not expose the live gateway runner; the original chooser remains available. No isolation settings are changed.

## Bundled Hermes skill

The plugin registers the read-only skill `free-model-selector:selecting-free-models` when enabled. Hermes exposes it in the skill catalog; load it with `skill_view` when relevant. No separate installation is required.

## Release automation

After the test jobs pass on `main`, the workflow runs `@semantic-release/core` with locked dependencies under `release/`. Conventional Commits determine the next stable version. A release updates the version stamps and changelog, then verifies the Git tag and GitHub release. CI and documentation changes alone do not require a version bump.

Run `node --test release/manifest.test.mjs` from the checkout root with Node.js 26 to check version handling without publishing. After a release, fast-forward a clean development checkout with `git pull --ff-only`. Update the installed plugin separately with `hermes plugins update free-model-selector`.

If publication stops after a version commit, compare the tested commit, changelog, tag, Git notes and GitHub release before retrying. Restore only missing artifacts from the verified release commit. Never move a published tag.
