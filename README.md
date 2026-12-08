# sandro-claude-tooling

A curated [Claude Code](https://docs.claude.com/en/docs/claude-code) plugin
marketplace.

## About this project

I built this for myself, to my own specs, to solve problems I actually have.
You're welcome to use it, fork it, and bend it to your needs. Just know that
it's a personal project, not a supported product: I fix things as time permits,
and I may not get to issues or pull requests quickly unless something is
significantly broken and a critical blocker. Collaboration is very welcome,
though, especially if you're running it on a platform or OS I don't have access
to (ahem Windows & Linux), or want to add workflows, integrations, or patterns I
haven't thought of. If that's you, open an issue or a PR and let's chat.

## Add this marketplace

```bash
claude plugin marketplace add sandrop/sandro-claude-tooling
```

## Browse and install plugins

```bash
claude plugin marketplace list
claude plugin install <plugin>@sandro-claude-tooling
```

## Plugins

| Plugin | Summary | Usage |
|---|---|---|
| `context-window-manager` | Session context-window handoff and resume: save session state to a per-repo `CONTEXT-*.md` file and resume from it with git-drift and stale-reference checks. | `/context-window-manager:handoff` (save state), `/context-window-manager:resume` (restore state) |
| `ccu` | Weekly Claude Code quota forecast: projects a finish percentage, per-active-day burn-down rate, and exhaustion date, weighting elapsed time by configured active hours and blackout days. | `/ccu:ccu-forecast` |
| `test-pruner` | Maps a repo's test layers, finds redundant tests, and plans safe cuts. Installs from `sandrop/test-pruner`, which is private for now; installing needs read access to that repo. | `/test-pruner:test-pruner` |
| `quiver` | Picks a saved command from a curated TOML pool and inserts it into the Claude Code prompt. Installs from the public `sandrop/quiver` repo. | `/quiver` |
