#!/usr/bin/env bash
# Invoked only by the public harness, against its just-created disposable DB.
set -Eeuo pipefail
pg="$1"
bm="$2"
client="$3"
network=cqp-real-0101-private
[[ "$pg" == cqp-real-postgres && "$bm" == cqp-real-bitmagnet && "$client" == cqp-searxng ]]
[[ "$(docker network inspect "$network" --format '{{.Internal}}')" == true ]]
for container in "$pg" "$bm" "$client"; do
  [[ "$(docker inspect "$container" --format '{{.HostConfig.NetworkMode}}')" == "$network" ]]
done
here="$(cd "$(dirname "$0")" && pwd)"
docker cp "$here/probe.py" "$client:/fixture/probe.py"
docker cp "$here/file_probe.py" "$client:/fixture/file_probe.py"
docker exec "$client" python3 /fixture/probe.py

docker exec -i "$pg" psql -X -v ON_ERROR_STOP=1 -U postgres -d bitmagnet <<'SQL'
BEGIN;
INSERT INTO torrent_files (info_hash, index, path, size, created_at, updated_at)
SELECT info_hash, n, 'fictional-' || n || '.txt', 128, now(), now()
FROM torrents CROSS JOIN generate_series(0, 1) AS n
WHERE info_hash = decode(repeat('11', 20), 'hex');
INSERT INTO torrent_tags (info_hash, name, created_at, updated_at)
VALUES (decode(repeat('11', 20), 'hex'), 'r03-fictional', now(), now());
UPDATE torrents SET files_status = 'multi', files_count = 2
WHERE info_hash = decode(repeat('11', 20), 'hex');
COMMIT;
SQL
docker exec "$client" python3 /fixture/file_probe.py 2
docker exec -i "$pg" psql -X -v ON_ERROR_STOP=1 -U postgres -d bitmagnet <<'SQL'
BEGIN;
DELETE FROM torrent_files
WHERE info_hash = decode(repeat('11', 20), 'hex') AND index = 1;
UPDATE torrents SET files_count = 1
WHERE info_hash = decode(repeat('11', 20), 'hex');
COMMIT;
SQL
docker restart "$bm" >/dev/null
docker exec "$client" python3 /fixture/file_probe.py 1
