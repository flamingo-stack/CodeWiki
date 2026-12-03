# How to Generate Documentation for a Repository Using the CodeWiki CLI

This tutorial shows a developer or technical writer how to run the `codewiki generate` command against a code repository to produce hierarchical Markdown documentation, using the CodeWiki command-line tool.

## Prerequisites

- You have the `codewiki` command available on your path (installed from this project, which registers the `codewiki` console script).
- You have already configured CodeWiki: running `codewiki config set` has completed without error, and `codewiki config validate` reports a valid configuration. If you have not done this yet, follow [Configure the CodeWiki CLI](./configure-the-codewiki-cli.md) first.
- You are working inside the repository you want documented — the CLI documents only the repository it runs in (it no longer accepts an `--additional-paths` option; that option was removed).
- You have a terminal open with your current working directory set to the root of that repository.
- If you plan to use `--create-branch`, the repository is a Git repository with a clean working directory (no uncommitted changes).
- If you plan to use `--github-pages`, you understand that this produces an `index.html` viewer file in your output directory, as described in [View Generated Documentation Output](./view-generated-documentation-output.md).

## Steps

1. Open a terminal and change into the root directory of the repository you want to document.
2. Run `codewiki generate` with no options to start a basic documentation run, or add options to customize it, for example:
   ```bash
   codewiki generate
   ```
3. Watch the four progress stages printed to the terminal: "Validating configuration...", "Validating repository...", "Creating git branch..." (only shown when `--create-branch` is passed), and "Generating documentation...". Each stage prints a success line when it completes, such as "Configuration valid" or "Repository valid: `<repository name>`".
4. If you want generated documentation written somewhere other than the default `./docs` folder, add the `--output` (or `-o`) option, for example `--output my-docs`.
5. If you want Mermaid diagrams extracted into their own folder instead of staying embedded in the Markdown, add the `--diagrams-output` (or `-d`) option with a target directory.
6. If you want the documentation committed on a new branch, add the `--create-branch` flag. This requires a clean Git working directory; commit or stash your changes first if the command stops you.
7. If you want a static GitHub Pages viewer generated alongside the Markdown, add the `--github-pages` flag.
8. If you want to force a complete regeneration and ignore any cached results, add the `--no-cache` flag.
9. If you want to limit which files are analyzed, add `--include` (or `-i`) with a comma-separated list of patterns (for example `"*.cs,*.py"`) and/or `--exclude` (or `-e`) with patterns to skip (for example `"*Tests*,*Specs*,test_*"`).
10. If you want to concentrate documentation on particular areas, add `--focus` (or `-f`) with a comma-separated list of module paths (for example `"src/core,src/api"`).
11. If you want a particular documentation emphasis, add `--doc-type` (or `-t`) with one of `api`, `architecture`, `user-guide`, or `developer`.
12. If you want to steer the writing agent further, add `--instructions` with a free-text instruction string, for example `--instructions "Focus on public APIs and include usage examples"`.
13. If you need to see detailed progress and debug information while the run executes, add `--verbose` (or `-v`).
14. If the output directory already contains generated Markdown files from a previous run, respond to the confirmation prompt "`<output directory>` already contains documentation. Overwrite?", or pass `--force` ahead of time to skip the prompt and overwrite automatically (useful for CI/CD).
15. If you need to override token or depth limits for this run only, add any of `--max-tokens`, `--max-token-per-module`, `--max-token-per-leaf-module`, or `--max-depth` with an integer value.
16. Wait for the command to finish. When it completes successfully, it exits with status 0 and the generated files are present in your chosen output directory.
17. Open the output directory (`./docs` by default) to review the generated Markdown, or follow [View Generated Documentation Output](./view-generated-documentation-output.md) to browse it properly.

## Expected Result

A successful run prints the four progress steps in order — "Validating configuration...", "Validating repository...", "Creating git branch..." (if requested), "Generating documentation..." — each followed by a success line, for example:

```text
✓ Configuration valid
✓ Repository valid: <repository name>
✓ Output directory: <output directory path>
```

If `--create-branch` was used, you also see a line such as "Created branch: `docs/codewiki-<timestamp>`". The command finishes without printing an error, and the output directory you specified (or `./docs` by default) now contains generated Markdown documentation files and supporting JSON data. If `--github-pages` was passed, the output directory also contains an `index.html` viewer file. If `--diagrams-output` was passed, Mermaid diagram files are written to that separate directory instead of being embedded only in the Markdown.

## Troubleshooting

- **"Configuration not found or invalid."** — CodeWiki could not load `~/.codewiki/config.json`. Run `codewiki config set` with your API credentials as instructed in the message, then retry `codewiki generate`.
- **"Configuration is incomplete. Please run 'codewiki config validate'"** — Your configuration file exists but is missing required settings. Run `codewiki config validate` to see what is missing.
- **"Not a git repository."** (only when `--create-branch` was passed) — The `--create-branch` flag requires a Git repository. Initialize one with `git init`, or omit `--create-branch` and run `codewiki generate` without it.
- **"Working directory has uncommitted changes."** (only when `--create-branch` was passed) — CodeWiki will not create a documentation branch over uncommitted changes. Run `git status` to see what changed, then either commit (`git add -A && git commit -m "Your message"`) or stash (`git stash`) your changes before retrying.
- **"`<output directory>` already contains documentation. Overwrite?"** — A previous run already populated the output directory. Answer the prompt, or rerun the command with `--force` to overwrite without being asked.
- **`--additional-paths was removed...`** — If you or a script still passes `--additional-paths`, the CLI stops with this message. CodeWiki documents only the repository it runs in; remove that option from your command.
- **Unexpected error during generation** — Re-run the same command with `--verbose` to get detailed progress and debug information, which helps pinpoint which of the four stages failed.
