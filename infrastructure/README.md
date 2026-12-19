# File Linker — Infrastructure

Docker Compose setup for shared infrastructure services used by File Linker. All services run on the `linker` Docker network.

## Setup

Create the shared network once:

```bash
make network
```

## Services

### File storage (SeaweedFS, S3-compatible)

```bash
cp storage/.env.example storage/.env   # choose logins
make startd_storage                     # start on port 9000 (S3 API)
```

Then create the bucket once, from the repo root:

```bash
make setup-storage
```

Use the same login in `backend/build/.env`: `STORAGE_PATH=http://storage:9000`, `STORAGE_BUCKET=files`, and
`STORAGE_USER` / `STORAGE_PASS` from below.

**Environment variables (`storage/.env`):**

| Variable | Description |
|---|---|
| `STORAGE_ROOT_USER` | Admin username |
| `STORAGE_ROOT_PASSWORD` | Admin password |
| `STORAGE_USER` | App username, limited to the `files` bucket |
| `STORAGE_PASSWORD` | App password |

**Coming from MinIO?** Reuse your old logins (run from the repo root), then start as above:

```bash
sed 's/^MINIO_/STORAGE_/' infrastructure/minio/.env > infrastructure/storage/.env
docker compose -p minio down
```

The backend's old `STORAGE_PATH=http://minio:9000` keeps working. Files uploaded to your local MinIO are not
copied; they stay in the `minio_minio_data` volume.

---

### MongoDB

```bash
cp mongodb/.env.example mongodb/.env   # fill in credentials
make startd_mongo                       # start on port 27017
```

**Environment variables (`mongodb/.env`):**

| Variable | Description |
|---|---|
| `MONGO_ROOT_USER` | Root admin username |
| `MONGO_ROOT_PASSWORD` | Root admin password |
| `MONGO_DB` | Database name (default: `file_linker`) |

**Connection string for the backend:**
```
mongodb://<MONGO_ROOT_USER>:<MONGO_ROOT_PASSWORD>@mongodb:27017/<MONGO_DB>?authSource=admin
```

---

### Prometheus

```bash
make startd_prometheus   # start on port 9090
```

Prometheus UI: `http://localhost:9090`

Prometheus scrapes the backend container at `file-linker:8080/api/metrics` on
the shared `linker` Docker network. Start the backend and Prometheus on the same
network before expecting the target to be healthy.

---

## All Make Targets

```bash
make network        # create the linker Docker network

make startd_storage   # start file storage (detached)
make down_storage     # stop file storage
make downv_storage    # stop file storage + delete volume
make logs_storage     # stream file storage logs

make startd_mongo   # start MongoDB (detached)
make down_mongo     # stop MongoDB
make downv_mongo    # stop MongoDB + delete volume
make logs_mongo     # stream MongoDB logs

make startd_redis   # start Redis (detached)
make down_redis     # stop Redis
make downv_redis    # stop Redis + delete volume
make logs_redis     # stream Redis logs

make startd_prometheus # start Prometheus (detached)
make down_prometheus   # stop Prometheus
make downv_prometheus  # stop Prometheus + delete volume
make logs_prometheus   # stream Prometheus logs
```
