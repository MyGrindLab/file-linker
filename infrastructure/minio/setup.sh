# Create alias 
mc alias set minio http://localhost:9000 ${MINIO_ROOT_USER} ${MINIO_ROOT_PASSWORD}

# Create user
mc admin user add minio ${MINIO_USER} ${MINIO_PASSWORD}

# Create bucket
mc mb --ignore-existing minio/files

# Create and policy
mc admin policy create minio user-policy /minio/policy.json
mc admin policy attach minio user-policy --user ${MINIO_USER}

# No anonymous access: files are only served by the backend, which checks
# passwords and expiry. Safe to re-run on a bucket that used to be public.
mc anonymous set none minio/files
