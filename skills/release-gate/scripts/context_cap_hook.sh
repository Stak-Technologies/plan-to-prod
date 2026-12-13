#!/bin/sh
# Registered for every tool call, so it must cost nothing when no gate run is armed:
# exit before starting python unless a marker exists or GATE_CONTEXT_CAP is set.
DIR="${CONTEXT_CAP_DIR:-$HOME/.claude/run-state/context-cap}"
[ -n "$GATE_CONTEXT_CAP" ] || [ -n "$(ls -A "$DIR" 2>/dev/null)" ] || exit 0
exec python3 "$(dirname "$0")/context_cap.py" hook
