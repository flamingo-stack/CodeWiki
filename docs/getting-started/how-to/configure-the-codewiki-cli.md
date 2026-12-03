# How to Configure the CodeWiki CLI

This task shows a CodeWiki user how to set up the `codewiki` command-line tool's API credentials and model settings before generating documentation, using the `codewiki config set` command.

Before configuring, make sure you have read the overview in [Introduction](../introduction.md) and checked [Prerequisites](../prerequisites.md).

## Prerequisites

- You have the `codewiki` command installed and available on your `$PATH`. Running `codewiki version` should print a line like `CodeWiki CLI v1.0.1`.
- You have API keys ready for each model provider you plan to use. CodeWiki configures three provider roles separately: the **cluster** model (used for module clustering), the **main** model (used for primary documentation generation), and the **fallback** model (used when the main model fails). You can point all three at the same provider and model, or use different ones.
- You know the base URL for each provider's API (for example an OpenAI-compatible or Anthropic-compatible endpoint).
- Your operating system has a working credential store available to the CLI: macOS Keychain Access, Windows Credential Manager, or a Linux Secret Service (GNOME Keyring or KWallet). CodeWiki stores API keys there, never in the configuration file.
- If you previously configured an older version of CodeWiki, be aware that a single shared `--base-url`, `--api-path`, `--api-version`, `--max-token-field`, or `--max-tokens` option no longer exists — CodeWiki now expects separate `--cluster-*`, `--main-*`, and `--fallback-*` values for these settings.

## Steps

1. Open a terminal and confirm the CLI is installed by running `codewiki version`. Confirm it prints the CodeWiki CLI version.
2. Run `codewiki config set` with your per-provider API keys using the `--cluster-api-key`, `--main-api-key`, and `--fallback-api-key` options.
3. Add the `--cluster-model`, `--main-model`, and `--fallback-model` options to `codewiki config set` to name the model for each role (for example `claude-sonnet-4` or `glm-4p5`).
4. Add the `--cluster-base-url`, `--main-base-url`, and `--fallback-base-url` options to point each provider role at its API endpoint (for example `https://api.anthropic.com/v1`).
5. If a provider needs an explicit API version, add `--cluster-api-version`, `--main-api-version`, or `--fallback-api-version` for that provider.
6. If you need to change token limits, add `--cluster-max-tokens`, `--main-max-tokens`, or `--fallback-max-tokens` (defaults are 128000 for cluster and main, 64000 for fallback).
7. If you want to control how documentation is broken into modules, add `--max-token-per-module`, `--max-token-per-leaf-module`, or `--max-depth` to the same command.
8. If a provider's max-tokens parameter is named differently by its API, set it with `--cluster-max-token-field`, `--main-max-token-field`, or `--fallback-max-token-field` (value is either `max_tokens` or `max_completion_tokens`).
9. If a provider does not support a custom sampling temperature, turn it off with `--cluster-temperature-supported false`, `--main-temperature-supported false`, or `--fallback-temperature-supported false`; otherwise set a value with `--cluster-temperature`, `--main-temperature`, or `--fallback-temperature`.
10. Submit the `codewiki config set` command and watch the terminal for confirmation or a validation error.
11. To update only one value later, for example a rotated API key, re-run `codewiki config set` with just that single option, such as `--main-api-key`.

## Expected Result

When `codewiki config set` is run with at least one recognized option and the values pass validation, the command stores non-sensitive settings and no longer rejects the request as "No options provided." Settings you specified are available on subsequent CLI runs: the CLI loads them automatically the next time you generate documentation, without asking you to repeat `--main-model`, `--cluster-base-url`, and similar options. API keys are saved into your system's credential store (Keychain Access, Credential Manager, or Secret Service), and the remaining settings are saved in your home directory's CodeWiki configuration location.

If your existing configuration still has an old-style `base_url`, `api_path`, `api_version`, `max_token_field`, or `max_tokens` field in it, running `codewiki config set` prints a warning listing which deprecated fields were found, states that they will be ignored, and suggests deleting the old configuration file and re-running `codewiki config set` with the new per-provider options.

## Troubleshooting

- **"No options provided. Use --help for usage information."** — You ran `codewiki config set` without any recognized option. Add at least one option, such as `--main-model` or `--cluster-api-key`.
- **An error naming a removed option, for example about `--base-url`, `--api-path`, `--api-version`, `--max-token-field`, or `--max-tokens`** — These single-provider options were removed. The message tells you which per-provider options replace it (for example `--cluster-base-url`, `--main-base-url`, `--fallback-base-url` in place of `--base-url`). Re-run the command using the suggested per-provider options.
- **A message that `cluster_max_tokens`, `main_max_tokens`, `fallback_max_tokens`, `max_token_per_module`, or `max_token_per_leaf_module` "must be a positive integer"** — One of the numeric options was zero or negative. Re-enter it with a positive whole number.
- **A warning that your config file contains deprecated fields (`base_url`, `api_path`, `api_version`, `max_token_field`, or `max_tokens`)** — This appears when CodeWiki finds an old-format configuration file. Delete the existing configuration file and run `codewiki config set` again with the per-provider options for `--api-key`, `--cluster-base-url`, `--main-base-url`, `--cluster-model`, `--main-model`, and `--fallback-model`.
- **"System keychain unavailable" or a similar keychain-related failure while saving** — Your operating system's credential store could not be reached. Confirm Keychain Access, Credential Manager, or your Linux Secret Service is unlocked and accessible, then re-run `codewiki config set`.
- The material does not show a `codewiki config get` or `codewiki config show` command for displaying stored settings, so this document does not describe one.
