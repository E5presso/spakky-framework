## Create a project

**Spakky: New Project...** opens one page for everything `spakky init` asks:

```text
Project name     shop                  Preview
Template         web  cli  worker      Folder   ~/work/shop
Plugins          fastapi  sqlalchemy   Files    14
Python version   3.12                  Dependencies
Dockerfile       [x]                     spakky-fastapi
```

- The **template** decides what the project starts as: an HTTP API, a command line application, a Celery worker, or the container alone.
- A plugin with a lock comes with the template. A plugin with a server icon connects to that server when the application starts.
- The **preview** lists the files and dependencies before anything is written. It also says why a project cannot be created, in the words of `spakky init`.

**Create Project** writes the files and runs `uv` to install the dependencies. When it is done, open the project in a new window, in this window, or add it to the workspace.
