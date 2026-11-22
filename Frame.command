#!/bin/zsh
# Opens Frame. Run setup.command once first.
project_dir="${0:A:h}"
cd "$project_dir"
if [[ ! -x "$project_dir/.venv/bin/python" ]]; then
  echo "Frame is not set up yet. Double-click setup.command first."; exit 1
fi
caffeinate -i "$project_dir/.venv/bin/python" "$project_dir/clipping_app.py"
