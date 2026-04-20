# blunder-buster

A Flask web app that reviews your chess games move-by-move using the Stockfish engine. Paste a PGN and get per-move classifications (best / excellent / good / inaccuracy / mistake / blunder), evaluations, the engine's preferred move, and a plain-English explanation of why the best move is better.

## Features

- Upload any PGN and get a full game review
- Per-move classification with color-coded highlights
- Centipawn evaluation before and after each move
- Engine's best move alongside the played move
- Human-readable explanations (captures, checks, mates, material loss)
- Per-side accuracy stats (White vs Black)

## Requirements

- Python 3.9+
- A Stockfish binary. Download from [stockfishchess.org/download](https://stockfishchess.org/download/) and place it at `stockfish/stockfish-ubuntu-x86-64-avx2` (or update `STOCKFISH_PATH` in `app.py` to point at your binary).

## Install

```bash
pip install flask python-chess
```

Download Stockfish:

```bash
mkdir -p stockfish
# Grab the appropriate build for your platform from stockfishchess.org/download
# and place it at stockfish/stockfish-ubuntu-x86-64-avx2 (or update STOCKFISH_PATH)
chmod +x stockfish/stockfish-ubuntu-x86-64-avx2
```

## Run

```bash
python app.py
```

Then open http://localhost:5000 and paste a PGN.

## How it works

For each move in the PGN, the app asks Stockfish for the best move in the current position (depth 18, 0.5s per position), compares it against what was actually played, and classifies the difference by centipawn loss:

| Loss (cp) | Classification |
|-----------|----------------|
| ≤ 0       | best           |
| ≤ 10      | excellent      |
| ≤ 30      | good           |
| ≤ 80      | inaccuracy     |
| ≤ 150     | mistake        |
| > 150     | blunder        |

## Project layout

```
app.py               Flask app + analysis logic
templates/index.html UI
stockfish/           Bundled Stockfish engine
```

## License

Stockfish is distributed under the GPLv3 (see `stockfish/Copying.txt`). The rest of this project is provided as-is for personal use.
