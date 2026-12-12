#!/usr/bin/env bash
# Print an export line for the SSH agent that already holds the GitHub key.
# Usage: eval "$(bash scripts/ssh_env.sh)"
if [[ -z "${SSH_AUTH_SOCK:-}" ]]; then
    while IFS= read -r line; do
        if [[ "$line" == *SSH_AUTH_SOCK* ]]; then
            SSH_AUTH_SOCK="${line##*=> }"
            break
        fi
    done < <(launchctl print "gui/$(id -u)" 2>/dev/null || true)
fi
if [[ -n "${SSH_AUTH_SOCK:-}" ]]; then
    echo "export SSH_AUTH_SOCK='$SSH_AUTH_SOCK'"
fi
