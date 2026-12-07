## Install the analyzer

Run this in the project, next to its `pyproject.toml`:

```bash
uv add --dev spakky-analyzer
```

The extension looks for `spakky-analyzer` in this order:

1. the setting `spakky.languageServer.command`
2. the workspace folder's virtualenv, `.venv/bin/spakky-analyzer`
3. the executable packaged with the extension
4. `PATH`

The language status of a Python file (the `{}` next to the language name in the status bar) says whether the server is running. When it is not, **Spakky: Show Output** has the reason.
