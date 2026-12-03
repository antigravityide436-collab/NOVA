#!/usr/bin/env bash
# AURA :: full verification suite
set -eo pipefail
cd "$(dirname "$0")/.."

# Only stop the server we started; never kill an existing user's server.
SERVER_PID=''
cleanup() {
  if [[ -n "$SERVER_PID" ]]; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT

# Preserve the complete diagnostic output if a test fails, rather than hiding
# it behind grep/tail. A summary is shown only after the test exits cleanly.
run_summary() {
  local output
  output=$(mktemp)
  if "$@" >"$output" 2>&1; then
    grep -oE 'PASS [0-9]+|PASSED [0-9]+|[0-9]+ passed' "$output" | tail -1 || true
  else
    cat "$output" >&2
    rm -f "$output"
    return 1
  fi
  rm -f "$output"
}

echo "════ NODE (no browser needed) ════"
for t in test-architecture test-core test-providers test-actions \
         test-live test-desktop test-router test-models test-voice-loop \
         test-gesture-wave test-multi-wake test-local-wake test-local-actions-auth test-db-client-auth test-db-integration test-persistence test-master-matrix test-desktop-tools test-vision-embeddings test-screen-agent \
         test-gestures-cursor test-task-agent test-runtime test-privacy-guard test-dwell test-doc-agent test-sphere; do
  printf "  %-20s " "$t"
  run_summary node "tests/$t.mjs"
done

echo ""
echo "════ HOST / VOICE SECURITY ════"
python3 tests/test-host-voice-security.py
python3 tests/test-database.py
python3 tests/test-history-order.py

PORT=8000
if ! curl -s -o /dev/null --max-time 2 "http://localhost:$PORT/"; then
  echo ""
  echo "  starting server on :$PORT"
  python3 serve.py $PORT --allow-actions > /tmp/aura_test.log 2>&1 &
  SERVER_PID=$!
  sleep 4
  if ! kill -0 "$SERVER_PID" 2>/dev/null; then
    echo "Server failed to start; see /tmp/aura_test.log" >&2
    exit 1
  fi
else
  echo "  using existing server on :$PORT (its configuration is not controlled by this script)"
fi

echo ""
echo "════ SERVER (concurrency + ollama proxy) ════"
printf "  %-20s " "test-search-automation"
run_summary python3 tests/test-search-automation.py
printf "  %-20s " "test-server-resilience"
run_summary python3 tests/test-server-resilience.py
printf "  %-20s " "test-windows-console"
run_summary python3 tests/test-windows-console.py
printf "  %-20s " "test-bridge-security"
run_summary python3 tests/test-bridge-security.py
printf "  %-20s " "test-server-concurrency"
run_summary python3 tests/test-server-concurrency.py
printf "  %-20s " "test-docgen"
run_summary python3 tests/test-docgen.py
printf "  %-20s " "test-devices"
run_summary python3 tests/test-devices.py
printf "  %-20s " "test-overlay-vdesk"
run_summary python3 tests/test-overlay-vdesk.py
printf "  %-20s " "test-capabilities"
run_summary python3 tests/test-capabilities.py
printf "  %-20s " "test-ollama-live"
run_summary python3 tests/test-ollama-live.py

echo ""
echo "════ BROWSER (needs playwright) ════"
for t in test-integration test-command-center test-guide test-desktop-ui test-body \
         test-new-features test-avatar-providers test-theming-memory test-vrm-mtoon test-face-recognition \
         test-vision-capabilities test-automation-ui test-screen-ui test-screen-panel \
         test-planner-height test-do-pipeline test-devconsole test-live-page test-privacy-ui \
         test-owner-live test-phone-page test-dwell-ui test-user-bugs-v2 test-sphere-ui; do
  printf "  %-20s " "$t"
  run_summary python3 "tests/$t.py" "$PORT"
done
printf "  %-20s " "browser-test"
run_summary python3 tests/browser-test.py "$PORT"

echo ""
echo "════ LAYOUT (no overlapping text anywhere) ════"
printf "  %-20s " "find-overlaps"
run_summary python3 tests/find-overlaps.py "$PORT"

# NOTE ON FIXTURES — each browser suite needs its own Ollama stand-in, and a
# stale stub on 11434 causes phantom failures. Kill stubs between groups:
#   pkill -f "fake-.*ollama"
#     test-screen-ui / test-live-page / test-screen-panel  -> fake-screen-ollama.py
#     test-task-e2e                                        -> fake-agent-ollama.py
#     test-do-pipeline / test-do-e2e / test-planner-height -> fake-real-ollama.py
#     test-guide / test-desktop-ui                         -> NO stub at all
#     test-do-e2e / test-task-e2e   also need: cp tests/fake-pyautogui.py /tmp/pyautogui.py
#                                             and PYTHONPATH=/tmp on serve.py
# test-setup is standalone: it starts its own server and its own stub on 11599.
