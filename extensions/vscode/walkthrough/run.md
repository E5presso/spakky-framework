## Run and debug

The **Dashboard** view lists each project of the workspace with what you do to it:

```text
shop               Python 3.12 · Spakky 16.0.0 · 3 plugins
  shop.main:api    Running · http://127.0.0.1:8000 · asgi
  Check            No problems in 12 files
  Tests            pytest
  Container image  shop:0.1.0
```

- The buttons of the application row start, stop, restart and debug it. **Run Application (Watch)** restarts it when a file changes.
- Debugging needs no `launch.json`: the editor asks `spakky run --print --json` how the project starts and hands that to the Python debugger.
- **Check** runs `spakky check` and lists what it found; **Tests** runs `spakky test` in a terminal.

The **Endpoints** view lists the HTTP routes, CLI commands, event handlers, tasks and schedules. A click opens the handler. While the application runs, a GET route opens in the browser and any HTTP route copies as a `curl` command.
