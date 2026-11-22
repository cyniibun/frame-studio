#!/bin/zsh
set -e
project_dir="${0:A:h}"
cd "$project_dir"
if [[ $# -eq 0 ]]; then
  printf '%s\n' 'Drag a source video into this window, then press Return:'
  read -r source_video
  source_video="${(Q)source_video}"
else
  source_video="$1"
fi
"$project_dir/.venv/bin/python" "$project_dir/clipper.py" analyze "$source_video"
printf '\n%s\n' 'Analysis finished. The review page location is shown above.'
