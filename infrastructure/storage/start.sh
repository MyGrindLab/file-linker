#!/bin/sh
# Starts SeaweedFS with an S3 API. Logins come from .env.
set -eu

# Without any login configured, SeaweedFS would let everyone in.
: "${STORAGE_ROOT_USER:?is not set in infrastructure/storage/.env}"
: "${STORAGE_ROOT_PASSWORD:?is not set in infrastructure/storage/.env}"
: "${STORAGE_USER:?is not set in infrastructure/storage/.env}"
: "${STORAGE_PASSWORD:?is not set in infrastructure/storage/.env}"
case "$STORAGE_ROOT_USER$STORAGE_ROOT_PASSWORD$STORAGE_USER$STORAGE_PASSWORD" in
  *[\"\\]*) echo 'Storage logins must not contain " or \' >&2; exit 1 ;;
esac

umask 077
cat > /etc/s3.json <<JSON
{"identities": [
  {"name": "admin", "actions": ["Admin"],
   "credentials": [{"accessKey": "$STORAGE_ROOT_USER", "secretKey": "$STORAGE_ROOT_PASSWORD"}]},
  {"name": "app", "actions": ["Read:files", "Write:files", "List:files"],
   "credentials": [{"accessKey": "$STORAGE_USER", "secretKey": "$STORAGE_PASSWORD"}]}
]}
JSON

# Only the S3 API is open: the internal services don't ask for a login.
exec weed server -dir=/data -ip=127.0.0.1 -ip.bind=127.0.0.1 \
  -master.telemetry=false -master.volumeSizeLimitMB=1024 -volume.max=0 \
  -s3 -s3.port=9000 -s3.ip.bind=0.0.0.0 -s3.config=/etc/s3.json \
  -s3.port.iceberg=0 -s3.port.lance=0
