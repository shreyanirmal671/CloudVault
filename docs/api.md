# CloudVault API

Base path: `/api`. Interactive docs (OpenAPI): `http://localhost:8000/docs`.

## Authentication

| `AUTH_MODE` | How to authenticate |
| --- | --- |
| `dev` (local only) | Header `X-Dev-User: <name>` (letters, digits, `. _ @ -`). Without it you are `dev-user`. |
| `cognito` | Header `Authorization: Bearer <Cognito access token>`. The user id is the token's `sub`. |

`GET /api/health` and `GET /api/s/{token}` need no authentication.

Errors are JSON: `{"detail": "File not found"}`. Every response has an `X-Request-ID` header
(send your own to trace a request in the logs).

## Endpoints

| Method | Path | Purpose | Success | Errors |
| --- | --- | --- | --- | --- |
| GET | `/api/health` | Liveness/readiness check | 200 | |
| POST | `/api/files` | Register a file and get where to upload it | 201 | 413 too large, 415 type not allowed, 422 invalid body |
| POST | `/api/files/{file_id}/content` | Upload the bytes (**local mode only**) | 200 | 404, 409 already uploaded, 413 larger than declared |
| GET | `/api/files` | List your files, newest first | 200 | 401 |
| DELETE | `/api/files/{file_id}` | Delete a file, its blob and all its share links | 204 | 404 |
| POST | `/api/files/{file_id}/share` | Create a share link (`ready` files only) | 201 | 404, 409 not ready, 422 bad `ttl_hours` |
| GET | `/api/s/{token}` | Download by link (no login) | 200 (local) / 302 (AWS) | 404 unknown, 410 expired |

Files belonging to another user always return **404**, so ids cannot be probed.

Default limits: 25 MB (`MAX_UPLOAD_MB`), types PDF, PNG, JPEG, plain text, ZIP and DOCX
(`ALLOWED_CONTENT_TYPES`), link lifetime 24 h (`LINK_TTL_HOURS`, max 168).

## File status

| Status | Meaning |
| --- | --- |
| `pending` | Registered; bytes not uploaded or not checked yet |
| `ready` | Bytes checked: type, size and magic bytes match. Can be shared |
| `rejected` | Check failed; `reject_reason` says why. Cannot be shared |

In local mode the check runs during the upload request. On AWS the worker Lambda runs it
when S3 reports the new object, so the page polls until the status changes.

## Examples (local mode, `docker compose up`)

```bash
API=http://localhost:8000
U='X-Dev-User: alice'

# Health
curl $API/api/health
# {"status":"ok"}

# 1. Register the file
curl -X POST $API/api/files -H "$U" -H 'Content-Type: application/json' \
  -d '{"filename":"report.pdf","content_type":"application/pdf","size":48213}'
# 201 {"file_id":"3f2c...","upload":{"url":"http://localhost:8000/api/files/3f2c.../content",
#      "method":"POST","fields":{},"target":"api"}}

# 2. Upload the bytes to upload.url as multipart/form-data, file field "file"
curl -X POST "$API/api/files/<file_id>/content" -H "$U" -F 'file=@report.pdf;type=application/pdf'
# 200 {"id":"3f2c...","name":"report.pdf","size":48213,"content_type":"application/pdf",
#      "status":"ready","created_at":"2026-12-18T07:18:50Z","download_count":0,"reject_reason":null}

# List
curl $API/api/files -H "$U"
# {"files":[{...}]}

# Share for 24 hours (body optional; ttl_hours 1-168)
curl -X POST $API/api/files/<file_id>/share -H "$U" -H 'Content-Type: application/json' \
  -d '{"ttl_hours":24}'
# 201 {"token":"PtkxXa...","url":"http://localhost:8000/api/s/PtkxXa...","expires_at":"2026-12-19T07:18:51Z"}

# Download by link (anyone, no header)
curl -OJ http://localhost:8000/api/s/<token>

# Delete
curl -X DELETE $API/api/files/<file_id> -H "$U"
# 204
```

## Upload targets

`POST /api/files` returns `upload.target`:

- **`api`** (local mode): POST `multipart/form-data` to `upload.url` **with** your auth header.
- **`s3`** (AWS mode): POST `multipart/form-data` to the S3 URL **without** any auth header.
  Send every entry of `upload.fields` first, then the file as the last field, named `file`.
  The signed policy only accepts the exact key, the declared content type and a size between
  1 byte and the declared size. The URL expires after 15 minutes.

```bash
# AWS mode, using the fields from the response
curl -X POST "$S3_URL" -F key=... -F Content-Type=application/pdf -F policy=... \
  -F x-amz-algorithm=... -F x-amz-credential=... -F x-amz-date=... -F x-amz-signature=... \
  -F x-amz-security-token=... -F 'file=@report.pdf'
```

On AWS, `GET /api/s/{token}` answers `302` with a presigned S3 GET URL that is valid for
5 minutes, and the owner is notified through SNS.
