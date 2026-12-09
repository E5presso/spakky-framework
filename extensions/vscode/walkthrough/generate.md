## Generate code

Right-click a folder in the Explorer and open **Spakky: New...**:

```text
Entity               Use Case             API Controller
Aggregate Root       Command              gRPC Controller
Value Object         Query                CLI Controller
Domain Event         Event Handler        Repository
```

1. Choose what to create. The kinds are grouped by layer: domain, application, interfaces, infrastructure.
2. Type the name. While you type, `spakky generate --dry-run` lists the files it would write, or says why it cannot.
3. Press Enter. The class and its test are written, and the class opens.

The files go into the folder you clicked when it is inside the project's package, and into the folder of the kind otherwise.

When the kind needs a plugin the project does not have, the message has an **Add Plugin** button that adds it and continues.
