## Fix injection problems

The analyzer reports, before the application starts:

| Problem | What it means |
| --- | --- |
| `No pod in this workspace provides ILedger` | A constructor asks for a type that no pod provides. |
| `2 pods provide ILedger (...)` | Several pods fit and none is chosen; mark one `@Primary`, name the parameter after a pod, or select one with a `Qualifier`. |
| `Pod dependency cycle: A -> B -> A` | The pods need each other to be created. |
| `Event cycle: ...` | Handlers emit events that lead back to themselves. |

On a parameter several pods fit, the quick fix **Mark ... as @Primary** (the light bulb, or `Ctrl/Cmd+.`) adds the decorator and its import to the pod you choose.

Pods declared in tests and examples are never candidates for application code, and nothing is reported inside them.
