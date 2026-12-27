#!/usr/bin/env bash
# Starts a throwaway Kubernetes cluster (kind), runs Crucible on it, then tries to replace it with a broken version.
# Needs docker, kind and kubectl. Run it from the project folder:  bash k8s/try.sh
set -euo pipefail
cluster=crucible-try
k() { kubectl --context "kind-$cluster" --namespace crucible "$@"; }
step() { printf '\n=== %s\n' "$*"; }
ask() { k run "ask-$RANDOM" --rm -i --restart=Never --quiet --image=crucible-ai:good --image-pull-policy=IfNotPresent --command -- \
  python -c 'import json,urllib.request as u
e=json.load(u.urlopen("http://crucible/",timeout=10))["example"]
r=json.load(u.urlopen(u.Request("http://crucible/check",json.dumps(e).encode()),timeout=10))
assert r["flagged"] and r["version"]=="good", r
print("version:",r["version"],"| found:",r["findings"][0]["name"],"|",r["findings"][0]["detail"])'; }
trap 'code=$?; [ $code = 0 ] || { k get pods -o wide; k get events --sort-by=.lastTimestamp | tail -20; } || true; kind delete cluster --name $cluster; exit $code' EXIT

step "Building the good version and one with a detector switched off"
export BUILDX_NO_DEFAULT_ATTESTATIONS=1  # kind can't load images that carry them
docker build -q -t crucible-ai:good --build-arg VERSION=good .
docker build -q -t crucible-ai:broken -f k8s/Dockerfile.broken .

step "Starting a Kubernetes cluster"
kind create cluster --name "$cluster" --wait 120s
kind load docker-image crucible-ai:good crucible-ai:broken --name "$cluster"

step "Running the good version: the gate has to pass before each copy starts"
kubectl --context "kind-$cluster" apply -f k8s/crucible.yaml
k rollout status deployment/crucible --timeout=120s
ask

step "Stopping one copy: Kubernetes has to replace it by itself"
k delete "$(k get pods -l app=crucible -o name | head -1)" --wait=true
k rollout status deployment/crucible --timeout=120s
ask

step "Trying to replace it with the broken version: this has to fail"
# Meanwhile another pod keeps asking, five times a second, and counts every answer that doesn't come from the good version
k run watcher --restart=Never --image=crucible-ai:good --image-pull-policy=IfNotPresent --command -- python -uc 'import json,time,urllib.request as u
asked=bad=0
while True:
    asked+=1
    try: bad+=json.load(u.urlopen("http://crucible/healthz",timeout=3))["version"]!="good"
    except Exception: bad+=1
    print(f"asked {asked} times, {bad} without a good answer",flush=True)
    time.sleep(0.2)'
k wait --for=condition=Ready pod/watcher --timeout=60s
k set image deployment/crucible gate=crucible-ai:broken service=crucible-ai:broken
if k rollout status deployment/crucible --timeout=120s; then
  echo "The broken version got in. The gate doesn't work."; exit 1
fi
pod=$(k get pods -l app=crucible -o jsonpath='{range .items[?(@.spec.initContainers[0].image=="crucible-ai:broken")]}{.metadata.name}{"\n"}{end}' | head -1)
# Kubernetes keeps the log of the last attempt only, and it can be read while the next one is just starting: try a few times
log=""
for _ in $(seq 20); do
  log=$(k logs "$pod" -c gate 2>&1) || true
  case "$log" in *BLOCKED*) break ;; esac
  sleep 3
done
case "$log" in
  *BLOCKED*) sed -n '/^BLOCKED/,$p' <<< "$log" ;;
  *) echo "It failed for another reason than the gate. The gate of $pod said: $log"; exit 1 ;;
esac

step "The good version is still answering"
ask
seen=$(k logs watcher --tail=1)
echo "While the broken version was trying to get in: $seen"
echo "$seen" | grep -q ', 0 without' || { echo "The service was interrupted."; exit 1; }
k rollout undo deployment/crucible
k rollout status deployment/crucible --timeout=120s

step "Done: the broken version was refused and the good one never stopped"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  { echo "## Kubernetes refused the broken version"; echo; echo '```'; sed -n '/^BLOCKED/,$p' <<< "$log"; echo '```'; echo; echo "The good version kept answering the whole time: $seen."; } >> "$GITHUB_STEP_SUMMARY"
fi
