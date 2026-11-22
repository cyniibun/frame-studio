#!/bin/zsh
set -e
project_dir="${0:A:h}"
cd "$project_dir"
if [[ $# -eq 0 ]]; then
  printf '%s\n' 'Drag a reviewed scenes.json or batch.json file into this window, then press Return:'
  read -r scene_plan
  scene_plan="${(Q)scene_plan}"
else
  scene_plan="$1"
fi
clip_action=export
if [[ "${scene_plan:t}" == 'batch.json' ]]; then
  clip_action=export-batch
fi
"$project_dir/.venv/bin/python" "$project_dir/clipper.py" "$clip_action" "$scene_plan" --jobs 2
printf '\n%s\n' 'MP4 clips are ready in each source video’s export folder. The paths are shown above.'
