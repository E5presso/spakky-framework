## Add plugins

The **Plugins** view in the Spakky side bar lists the packages of the project:

```text
Installed          3
  Web              1
    fastapi        16.0.0 · FastAPI controllers
Available          28
  Data             2
    sqlalchemy     SQLAlchemy repositories and transactions
```

- The **+** button of a row under **Available** runs `spakky add` for it. The trash button of an installed plugin runs `spakky remove`.
- **Spakky: Add Plugins...** adds several at once.
- Removing a plugin changes `pyproject.toml` and `.env.example`. The imports of the plugin in your source stay, and the message offers to find them.

A core package that came with a plugin stays when the plugin is removed; the message names it.
