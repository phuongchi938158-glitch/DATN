set -Eeuo pipefail
cd "$HOME/DATN/mec-sdn-research"
base="$PWD/infrastructure/open5gs"
evidence="$PWD/phase1-runtime.6Yc26yhE"

core() {
  docker compose --project-name mec-core --env-file "$base/generated/core.env" \
    -f "$base/compose.yaml" -f "$base/compose.snap.yaml" "$@"
}

exec > >(tee "$evidence/phase1-persistence.log") 2>&1
test -s "$evidence/phase1-subscribers-before.json"
core down
docker volume inspect mec-core_mongodb --format 'name={{.Name}} driver={{.Driver}}'
core up -d --no-build --wait --wait-timeout 150 mongo
core exec -T mongo mongosh --quiet mongodb://127.0.0.1/open5gs --eval '
  const ping = db.runCommand({ping: 1}).ok;
  const rows = db.subscribers.find({}, {_id: 1, "slice.sst": 1, "slice.sd": 1, "slice.session.name": 1, "slice.session.type": 1}).sort({_id: 1}).toArray();
  print(EJSON.stringify({ok: ping, count: rows.length, subscribers: rows}));
  if (ping !== 1 || rows.length === 0) quit(1);
' | tee "$evidence/phase1-subscribers-after.json"
diff -u "$evidence/phase1-subscribers-before.json" "$evidence/phase1-subscribers-after.json"
echo "Subscriber snapshot diff exit=0"
core up -d --no-build --wait --wait-timeout 150
core ps --all
