#!/bin/sh
# Creates the bucket. Runs in the storage container (`make setup-storage`).
# Safe to run again.
set -eu
BUCKET=files

# `weed shell` exits 0 even when a command fails, so look at the result instead.
has_bucket() {
  echo "s3.bucket.list" | weed shell -master=127.0.0.1:9333 2>/dev/null |
    awk -v b="$BUCKET" '$1 == b { found = 1 } END { exit !found }'
}

for attempt in $(seq 30); do
  has_bucket && { echo "Bucket '$BUCKET' is ready"; exit 0; }
  echo "s3.bucket.create -name $BUCKET" | weed shell -master=127.0.0.1:9333 >/dev/null 2>&1 || true
  sleep 1
done
echo "Could not create the bucket '$BUCKET'" >&2
exit 1
