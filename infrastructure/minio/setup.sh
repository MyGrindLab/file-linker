# Runs in the `setup` service (`make setup-storage`). Safe to run again.
set -euo pipefail

# Create alias, waiting up to 30 seconds for the server to start
for attempt in $(seq 30); do
  if mc alias set minio http://minio:9000 "${MINIO_ROOT_USER}" "${MINIO_ROOT_PASSWORD}"; then break; fi
  if [ "$attempt" = 30 ]; then echo "MinIO did not accept the connection" >&2; exit 1; fi
  sleep 1
done

# Create user
mc admin user add minio "${MINIO_USER}" "${MINIO_PASSWORD}"

# Create bucket
mc mb --ignore-existing minio/files

# No anonymous access: files are only served by the backend, which checks
# passwords and expiry. Safe to re-run on a bucket that used to be public.
mc anonymous set none minio/files

# Create and attach the policy
mc admin policy create minio user-policy /minio/policy.json
# Some `mc` versions fail if it is already attached: only accept that case.
mc admin policy attach minio user-policy --user "${MINIO_USER}" ||
  mc admin user info minio "${MINIO_USER}" | grep -w user-policy
