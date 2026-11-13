# The pool's recovery policy

`policy.json` tells the pool manager when to take a node out of service and when to bring it back.
The manager checks every node's health four times a second.

| Setting | Meaning |
|---|---|
| `strikes` | Failed health checks in a row before a node may be removed (1–10) |
| `max_out` | The most nodes that may be out of service at once (0–4). 4 means no limit |
| `confirm_with_request` | If `true`, a failed health check is believed only when a real request sent straight to that node also fails outright |
| `readmit_passes` | Passed health checks in a row before a removed node returns (1–10) |

The file must contain exactly these four settings. Each node handles about 40 requests a second.

A policy is trusted only after the proving ground has run it against every scenario in
`requirements.json` and an outside measurement met the thresholds there.
