#!/bin/zsh
# One-time setup for Frame on a Mac. Double-click it, or run ./setup.command in Terminal.
# Installs what is missing (Homebrew packages, the Python environment, the local AI model) and
# writes frame.json with your library folder. Safe to run again: finished steps are skipped.
set -e
project_dir="${0:A:h}"
cd "$project_dir"
say() { printf '\n\033[1m%s\033[0m\n' "$1"; }

say "1/6 · Apple command line tools (builds Frame's window)"
if ! xcode-select -p >/dev/null 2>&1; then
  xcode-select --install || true
  echo "Finish the Command Line Tools installer, then run setup again."; exit 1
fi
echo "OK"

say "2/6 · Homebrew"
if ! command -v brew >/dev/null 2>&1; then
  for candidate in /opt/homebrew/bin/brew /usr/local/bin/brew; do [[ -x $candidate ]] && eval "$($candidate shellenv)"; done
fi
if ! command -v brew >/dev/null 2>&1; then
  echo "Install Homebrew from https://brew.sh, then run setup again."; exit 1
fi
echo "OK"

say "3/6 · FFmpeg, Python 3.13 and yt-dlp"
brew list ffmpeg >/dev/null 2>&1 || brew install ffmpeg
brew list python@3.13 >/dev/null 2>&1 || command -v python3.13 >/dev/null 2>&1 || brew install python@3.13
brew list yt-dlp >/dev/null 2>&1 || brew install yt-dlp || echo "yt-dlp is optional (YouTube import); skipped."
python_bin=$(command -v python3.13 || echo "$(brew --prefix python@3.13)/bin/python3.13")
echo "Using $python_bin"

say "4/6 · Python environment (.venv)"
[[ -x .venv/bin/python ]] || "$python_bin" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.lock.txt
echo "OK"

say "5/6 · Local AI model (Ollama + qwen3.5)"
if ! command -v ollama >/dev/null 2>&1; then
  brew install --cask ollama || { echo "Install Ollama from https://ollama.com, then run setup again."; exit 1; }
fi
if ! curl -s --max-time 2 http://127.0.0.1:11434/api/tags >/dev/null; then
  open -a Ollama 2>/dev/null || (ollama serve >/dev/null 2>&1 &)
  for _ in {1..30}; do curl -s --max-time 1 http://127.0.0.1:11434/api/tags >/dev/null && break; sleep 1; done
fi
ollama list 2>/dev/null | grep -q '^qwen3.5:latest' || ollama pull qwen3.5:latest
# Shot grouping sends every shot as an image, so the model must be able to see.
if ! curl -s http://127.0.0.1:11434/api/show -d '{"model":"qwen3.5:latest"}' | grep -q '"vision"'; then
  echo "qwen3.5:latest is installed but Ollama does not report image (vision) support."
  echo "Update Ollama (brew upgrade --cask ollama), then: ollama rm qwen3.5:latest && ollama pull qwen3.5:latest"
  exit 1
fi
echo "OK (vision model ready)"

say "6/6 · Library folder"
if [[ ! -f frame.json ]]; then
  default_library="$HOME/Movies/Frame Library"
  printf 'Where should Frame keep your clips and exports?\nPress Return for %s, or type/drag a folder: ' "$default_library"
  read -r library || true
  library="${(Q)library}"
  library="${library:-$default_library}"
  mkdir -p "$library/Frame Exports"
  .venv/bin/python -c 'import json,sys; json.dump({"library": sys.argv[1], "tiktok_account": ""}, open("frame.json", "w"), indent=2)' "$library"
  echo "Saved frame.json → $library"
else
  echo "frame.json already exists; leaving it as is."
fi

chmod +x "Frame.command" 2>/dev/null || true
say "Done. Double-click Frame.command to open Frame."
