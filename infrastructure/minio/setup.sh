# Create alias 
mc alias set minio http://localhost:9000 ${MINIO_ROOT_USER} ${MINIO_ROOT_PASSWORD}

# Create user
mc admin user add minio ${MINIO_USER} ${MINIO_PASSWORD}

# Create bucket
mc mb --ignore-existing minio/files

# Create and policy
mc admin policy create minio user-policy /minio/policy.json
mc admin policy attach minio user-policy --user ${MINIO_USER}

# No anonymous access: files are served only through the API, which checks the
# link password and expiry. Explicit so that re-running this script also closes
# buckets created when it used to allow public downloads.
mc anonymous set none minio/files
