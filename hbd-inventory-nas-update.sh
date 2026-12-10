#!/bin/sh
set -eu
umask 022
PATH=/var/packages/ContainerManager/target/usr/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
export PATH
project=hbd-inventory-watcher
repo=takachlaszlo/hbd-inventory-watcher
image=hbd-inventory-watcher-watcher:latest
candidate=hbd-inventory-watcher-watcher:candidate
release=.hbd-release
cd "/volume1/docker/$project"
exec 9>/var/run/hbd-inventory-update.lock
flock -n 9 || exit 0

if docker compose version >/dev/null 2>&1; then
    compose() { docker compose -p "$project" -f docker-compose.yml "$@"; }
else
    compose() { docker-compose -p "$project" -f docker-compose.yml "$@"; }
fi

replace_watcher() {
    # Create directly under the final name so DSM never indexes a temporary name.
    compose rm --stop --force watcher &&
        compose up -d --no-deps --no-build watcher
}

status() {
    line="$(date '+%Y-%m-%d %H:%M:%S %z') $*"
    printf '%s\n' "$line"
    report=$(mktemp .hbd-status.XXXXXX)
    printf '%s\n' "$line" > "$report"
    chmod 644 "$report"
    mv -f "$report" .hbd-update.status
}

work=$(mktemp -d .hbd-stage.XXXXXX)
step=initialization
cleanup() {
    result=$?
    trap - 0
    if [ "$result" -ne 0 ]; then
        if [ -d "$work/previous" ]; then
            [ ! -e "$release" ] || mv "$release" "$work/rejected"
            mv "$work/previous" "$release"
            if ! docker tag "$old_image" "$image" || ! replace_watcher; then
                status "ERROR: $step; rollback needs attention"
                exit "$result"
            fi
        fi
        status "ERROR: $step"
    fi
    rm -rf -- "$work"
    exit "$result"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM

step=GitHub-branch
curl -fsSL --retry 2 --max-time 30 -o "$work/ref" \
    "https://api.github.com/repos/$repo/git/ref/heads/main"
sha=$(sed -n 's/^[[:space:]]*"sha":[[:space:]]*"\([a-f0-9]\{40\}\)".*/\1/p' "$work/ref")
[ "$(printf '%s' "$sha" | wc -c)" -eq 40 ]
if [ ! -f .hbd-repair-request ] && [ -f "$release/.revision" ] &&
        [ "$(cat "$release/.revision")" = "$sha" ]; then
    status "Up to date $sha"
    exit 0
fi

step=running-project
compose config --quiet
old_container=$(compose ps -q watcher)
if [ -z "$old_container" ]; then
    status "Skipped: watcher is stopped"
    exit 0
fi
old_image=$(docker inspect -f '{{.Image}}' "$old_container")
mount=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/state"}}{{.Name}}{{end}}{{end}}' "$old_container")
[ "$mount" = "$project"_state ]
docker volume inspect "$mount" >/dev/null

step=download
mkdir "$work/source"
curl -fsSL --retry 2 --max-time 90 -o "$work/source.tar.gz" \
    "https://codeload.github.com/$repo/tar.gz/$sha"
tar -xzf "$work/source.tar.gz" -C "$work/source" --strip-components=1
[ -f "$work/source/Dockerfile" ] && [ -f "$work/source/watcher.py" ]

step=build
docker build --label "org.opencontainers.image.revision=$sha" -t "$candidate" "$work/source"
step=stock-check
docker run --rm --init --shm-size=256m --cap-drop=ALL \
    --security-opt=no-new-privileges:true "$candidate" --check

step=deploy
printf '%s\n' "$sha" > "$work/source/.revision"
mv "$release" "$work/previous"
mv "$work/source" "$release"
docker tag "$candidate" "$image"
replace_watcher

step=verify
sleep 5
new_container=$(compose ps -q watcher)
[ "$(docker inspect -f '{{.State.Running}} {{.RestartCount}}' "$new_container")" = "true 0" ]
[ "$(docker inspect -f '{{.Name}}' "$new_container")" = "/$project-watcher-1" ]
[ "$(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$new_container")" = "$sha" ]
[ "$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/state"}}{{.Name}}{{end}}{{end}}' "$new_container")" = "$mount" ]
status "Deployed $sha"
rm -f -- .hbd-repair-request
