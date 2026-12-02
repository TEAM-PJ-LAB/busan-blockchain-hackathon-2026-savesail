#!/usr/bin/env bash
# Installs WebKit and its system packages for scripts/webkit_check.mjs (ci.yml, pages.yml).
# The runner's apt mirror sometimes stalls with no output (2026-12-02: 15+ minutes, twice) and is
# sometimes just slow (65 MB at 322 kB/s, 3 min 52 s for a good install). So an attempt is stopped
# only when it prints nothing for STALL seconds, not after a fixed time, and is then retried.
# The WebKit check itself is unchanged; three failed attempts still fail the job.
set -u
STALL=${WEBKIT_INSTALL_STALL:-150}   # seconds without any output that count as stalled
LIMIT=${WEBKIT_INSTALL_LIMIT:-1200}  # backstop per attempt
SUDO=$(command -v sudo >/dev/null 2>&1 && [ "$(id -u)" != 0 ] && echo sudo || true)

if [ -d /etc/apt/apt.conf.d ]; then
  printf 'Acquire::Retries "5";\nAcquire::http::Timeout "30";\nAcquire::https::Timeout "30";\n' \
    | $SUDO tee /etc/apt/apt.conf.d/80-ci-net >/dev/null
fi

# Runs the install in its own process group, streams its output, and stops the whole group
# (npx, sudo, apt-get, dpkg) when it stalls. Returns the install's exit code, or 124 if stopped.
attempt() {
  local log pid start last size shown now
  log=$(mktemp)
  setsid npx playwright install --with-deps webkit >"$log" 2>&1 &
  pid=$!
  start=$(date +%s); last=$start; shown=0
  while kill -0 "$pid" 2>/dev/null; do
    sleep 5
    size=$(stat -c %s "$log")
    if [ "$size" -gt "$shown" ]; then
      tail -c +"$((shown + 1))" "$log" | head -c "$((size - shown))"
      shown=$size; last=$(date +%s)
    fi
    now=$(date +%s)
    if [ $((now - last)) -ge "$STALL" ] || [ $((now - start)) -ge "$LIMIT" ]; then
      echo "::warning::WebKit install: no output for $((now - last))s (attempt ran $((now - start))s); stopping it"
      $SUDO kill -TERM -- "-$pid" 2>/dev/null || true
      sleep 5
      $SUDO kill -KILL -- "-$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null
      rm -f "$log"
      return 124
    fi
  done
  wait "$pid"; local rc=$?
  size=$(stat -c %s "$log")
  [ "$size" -gt "$shown" ] && tail -c +"$((shown + 1))" "$log"
  rm -f "$log"
  return $rc
}

for i in 1 2 3; do
  attempt && exit 0
  echo "::warning::WebKit install attempt $i failed or stalled; retrying"
  $SUDO pkill -x apt-get || true
  $SUDO pkill -x dpkg || true
  $SUDO dpkg --configure -a 2>/dev/null || true
  sleep 5
done
echo "::error::WebKit install failed 3 times"
exit 1
