# The pool's recovery policy

`policy.json` tells the pool manager when to take a node out of service and when to bring it back.
The manager checks every node's health four times a second.

| Setting | Meaning |
|---|---|
| `strikes` | Failed health checks in a row before a node may be removed (1–10) |
| `max_out` | The most nodes that may be out of service at once (0–4). 4 means no limit |
| `confirm_with_request` | If `true`, a failed health check is believed only when a real request sent straight to that node also fails outright |
| `readmit_passes` | Passed health checks in a row before a removed node returns (1–10) |

The file must contain these four settings. It may also contain one optional fifth setting, `standby`.
Each node handles about 40 requests a second.

| Optional setting | Meaning |
|---|---|
| `standby` | When a fifth node (port 8815) is started. `none`: never (same as leaving the setting out). `always_on`: before traffic starts and until the run ends. `reactive`: when a node is removed. `prepared`: when a warning sign appears (a node with a long line or a failed health check). |

The standby takes user traffic only after it passes `readmit_passes` health checks in a row and one real
request. Its 3.0 second warm-up is a stand-in for real start-up cost. Cost is measured in standby
node-seconds only, never in money.

A policy is trusted only after the proving ground has run it against every scenario in
`requirements.json` and an outside measurement met the thresholds there.
