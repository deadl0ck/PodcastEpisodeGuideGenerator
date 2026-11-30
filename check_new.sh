#!/usr/bin/env bash
# Cron entry point: check for new episodes, generate guides and upload them.
# Example crontab (twice a day):  30 10,0 * * * /mnt/ssd/git/PodcastEpisodeGuideGenerator/check_new.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p .cache/_STATE
exec 9>.cache/_STATE/check.lock
flock -n 9 || { echo "check_new already running"; exit 0; }
source .venv/bin/activate
python check_new_episodes.py --upload "$@" >> .cache/_STATE/check.log 2>&1
