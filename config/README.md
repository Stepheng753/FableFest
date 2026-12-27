# Config

- `app.json`, `pricing.json`: non-secret settings, tracked in git.
- `credentials/`: secrets, gitignored. Containers mount this folder read-only.
- `examples/`: templates with fake values.

| Credential | Required | How to create |
| :--- | :--- | :--- |
| `access.json` | yes | copy the example, set `password`; changing it signs everyone out |
| `llm.json` | yes | copy the example, set `api_key` |
| `comfyui.json` | no | copy the example, set `api_key` |
| `session.json` | yes | created by `scripts/system.sh`; do not copy the example's all-zero value |

The containers run as user `1000:1000`, so that user must be able to read these files.
