#!/usr/bin/env bash
# Push through the same SSH agent the desktop session uses.
#
# The GitHub key is passphrase protected and lives in the login keychain, so a
# plain shell cannot push until the agent has it. Prefer the launchd agent the
# GUI already unlocked; fall back to loading the key from the keychain.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -z "${SSH_AUTH_SOCK:-}" ]]; then
    while IFS= read -r line; do
        if [[ "$line" == *SSH_AUTH_SOCK* ]]; then
            export SSH_AUTH_SOCK="${line##*=> }"
            break
        fi
    done < <(launchctl print "gui/$(id -u)" 2>/dev/null || true)
fi

if ! ssh-add -l >/dev/null 2>&1; then
    if ! ssh-add --apple-load-keychain ~/.ssh/id_ed25519_github >/dev/null 2>&1; then
        echo "SSH key is locked. Run once in Terminal:" >&2
        echo "  ssh-add --apple-use-keychain ~/.ssh/id_ed25519_github" >&2
        exit 2
    fi
fi

git push origin "HEAD:${1:-main}"
