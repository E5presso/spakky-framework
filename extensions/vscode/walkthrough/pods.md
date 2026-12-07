## Find a pod

The **Pods** view in the Spakky side bar lists the pods of the workspace:

```text
billing            apps · 14 pods · 1 problem
  Controllers      2
  Use Cases        5 · 1 problem
    SendInvoiceUseCase     UseCase · 1 problem
      Dependencies         3
      Injected into        1
  Repositories     3
audit              apps · 9 pods
```

- A **service** is the nearest folder with a `pyproject.toml`.
- Under a pod, **Dependencies** are the pods it receives and **Injected into** are the constructors that receive it. A click opens the line.
- The beaker button in the view's title shows or hides the pods declared in tests and examples.

**Spakky: Find Pod...** opens a pod by its name, kind or service from anywhere.

The status bar shows the number of pods and of Spakky's errors and warnings; a click opens this view.
