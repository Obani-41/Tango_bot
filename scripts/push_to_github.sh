#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT: PUSH TO GITHUB REPOSITORY (Obani-41/Tango_bot)
# ==============================================================================
set -euo pipefail

cd /home/user

if [ "${1:-}" != "" ]; then
    TOKEN="$1"
    echo "[INFO] Pushing to https://github.com/Obani-41/Tango_bot.git via Personal Access Token..."
    git push "https://${TOKEN}@github.com/Obani-41/Tango_bot.git" main --force
    echo "[SUCCESS] Successfully pushed all commits to https://github.com/Obani-41/Tango_bot (branch: main)!"
else
    echo "[INFO] Attempting push via SSH key..."
    git remote set-url origin git@github.com:Obani-41/Tango_bot.git
    git push -u origin main --force
    echo "[SUCCESS] Successfully pushed all commits to git@github.com:Obani-41/Tango_bot.git (branch: main)!"
fi
