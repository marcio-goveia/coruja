#!/usr/bin/env bash
# Run `<exe> --self-test` for a windowed (no console) build and show its report.
set -euo pipefail
exe="$1"
report="$(mktemp -d)/self-test.txt"
# Start-Process -Wait: wait for the GUI-subsystem program and get its exit code.
code="$(powershell -NoProfile -Command \
    "(Start-Process -FilePath '$(cygpath -w "$exe")' -ArgumentList '--self-test','$(cygpath -w "$report")' -Wait -PassThru).ExitCode" \
    | tr -d '\r')"
cat "$report" 2>/dev/null || echo "no self-test report" >&2
[ "$code" = 0 ] && grep -q "SELF-TEST PASSED" "$report"
