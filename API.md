| `DELETE` | `/api/files/{file_id}` | host | files |
| `GET` | `/api/files/{file_id}/download` | any | files |
| `HEAD` | `/api/files/{file_id}/download` | any | files |
| `GET` | `/api/files/{file_id}/metadata` | any | files |
| `GET` | `/api/files/{file_id}/stream` | any | files |
| `HEAD` | `/api/files/{file_id}/stream` | any | files |
| `GET` | `/api/files/{file_id}/subtitle.vtt` | any | files |
| `GET` | `/api/files/{file_id}/thumbnail` | any | files |
| `GET` | `/api/devices` | host | network |
| `GET` | `/api/network/addresses` | host | network |
| `GET` | `/api/network/link` | host | network |
| `GET` | `/api/network/qr` | host | network |
| `GET` | `/api/sessions` | host | network |
| `WS` | `/api/ws` | any | network |
| `POST` | `/api/auth/invite/regenerate` | host | server |
| `POST` | `/api/auth/login` | any | server |
| `POST` | `/api/auth/logout` | any | server |
| `POST` | `/api/auth/redeem` | any | server |
| `GET` | `/api/health` | any | server |
| `GET` | `/api/me` | any | server |
| `GET` | `/api/server/network` | host | server |
| `POST` | `/api/server/restart` | host | server |
| `POST` | `/api/server/start` | host | server |
| `GET` | `/api/server/status` | host | server |
| `POST` | `/api/server/stop` | host | server |
| `GET` | `/api/settings` | host | server |
| `PUT` | `/api/settings` | host | server |
| `GET` | `/api/folders/{folder_id}/contents` | any | shares |
| `GET` | `/api/host/browse` | host | shares |
| `POST` | `/api/host/pick` | host | shares |
| `DELETE` | `/api/shares` | host | shares |
| `GET` | `/api/shares` | any | shares |
| `POST` | `/api/shares/files` | host | shares |
| `POST` | `/api/shares/folders` | host | shares |
| `POST` | `/api/shares/refresh` | host | shares |
| `DELETE` | `/api/shares/{share_id}` | host | shares |
| `GET` | `/api/shares/{share_id}` | any | shares |

## Key behaviours

**Library** — `GET /api/folders/{id}/contents?q=&type=&sort=&order=&page=&page_size=&recursive=` (`id` = `root` or a folder id; `type` ∈ all|video|audio|image|document|archive|other|folder; `sort` ∈ name|size|modified|type; `page_size` ≤ 500). Items are `{type:"file"|"folder", id, name, ext, mime, size, mtime, category, status, error}`; there is never a path.

**Streaming** — `GET|HEAD /api/files/{id}/stream` (inline for audio/video/image/PDF/plain text, attachment for everything else) and `/download` (always attachment, RFC 6266 UTF‑8 names). Range: `bytes=a-b`, `a-`, `-n` → `206`; unsatisfiable → `416` + `Content-Range: bytes */size`; multi-range → full `200`; `If-Range` honoured; `ETag`/`304`.

**Availability errors** — `file_missing` (404), `permission_denied` (403), `file_inaccessible` (503), `outside_share` (403). The item is marked `unavailable`, a `file_unavailable` WebSocket event is pushed, and the server keeps running. Restoring the file makes it available again on the next request.

**Auth** — `POST /api/auth/login {password}` → cookie + token; `POST /api/auth/redeem {invite}` (QR token); `POST /api/auth/logout`; `429 too_many_attempts` after 5 failures/min/IP.

**Settings** — `PUT /api/settings` accepts: `port, bind_mode (lan|all|local), interface, auth_enabled, password, clear_password, session_timeout_minutes, auto_start_sharing, allow_symlinks, include_hidden, default_download (inline|download), allow_public_bind`. Network changes return `restart_required: true` while sharing.

**QR** — `GET /api/network/qr?file=<id>|folder=<id>&format=png|svg&download=true`. The encoded URL is built server-side (host:port from current state, plus the invite token when a password is on). Opening it lands on the web UI, deep-linked (`/#/v/<fileId>`, `/#/f/<folderId>`).

## WebSocket `/api/ws`

Server → client JSON `{type, ...}`: `hello`, `pong` (reply to text `ping`), `file_added`, `file_removed`, `folder_added`, `folder_removed`, `folder_refreshed`, `file_unavailable`, `server_started`, `server_stopped`, `server_updated`, `network_changed`.
Host only: `device_connected`, `device_disconnected`, `session_started`, `session_ended` (they contain client IPs). Close codes: `4401` password needed, `4403` refused / sharing stopped.
