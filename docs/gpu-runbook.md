# Runs that need a GPU

Run these in order. Steps 2 to 4 each write a JSON file to `results/`, with the commit, software versions and command inside it.

**Machine:** Linux, one NVIDIA GPU with 24 GB of memory (for example an L4, A10G, RTX 3090 or RTX 4090), NVIDIA driver 580 or later, 40 GB of free disk, Python 3.12. Kokoro does not support Python 3.13 yet. No microphone or speakers are needed. The speech models use CUDA 12.8 and current vLLM builds may use CUDA 13. Both come with the Python packages, and that driver runs both.

The run times below are estimates for that machine. The first run of each model also downloads it.

## 0. Set up, about 15 minutes

```
git clone https://github.com/Esoteriikos/screen-reader-agent-for-blind-users
cd screen-reader-agent-for-blind-users
sudo apt-get install -y espeak-ng libportaudio2
uv sync --locked --python 3.12 --extra speech
uv run playwright install --with-deps chromium
```

Serve the model from its own environment, so that vLLM's pinned packages do not clash with the speech ones. The memory limit leaves room for the speech models.

```
uv venv --python 3.12 ~/vllm && uv pip install --python ~/vllm vllm
~/vllm/bin/vllm serve Qwen/Qwen2.5-7B-Instruct --port 8000 --gpu-memory-utilization 0.75
```

In a second terminal, wait until this answers:

```
curl http://localhost:8000/v1/models
```

Then set these for every step below:

```
export SRA_MODEL_BASE_URL=http://localhost:8000/v1 SRA_MODEL_NAME=Qwen/Qwen2.5-7B-Instruct
```

## 1. Tests, about 5 minutes

```
uv run pytest -m gpu
```

Writes no file. It checks that the served model's summary names every control, and that spoken words are heard again. Do not go on if it fails.

## 2. The 20 tasks with model summaries, about 10 minutes

```
uv run python scripts/compare_with_readout.py
```

Writes `results/tasks-model.json`, with both wordings of every goal.

## 3. Listening time and speech, about 15 minutes

```
uv run python scripts/measure_voice.py --offline
```

Writes `results/voice-rules.json`.

## 4. The same with the model, about 20 minutes

```
uv run python scripts/measure_voice.py
```

Writes `results/voice-model.json`.

## Afterwards

Open a pull request with the three files in `results/`, and add their numbers to the results in `README.md` and `docs/writeup.md` with the GPU's name as the hardware.
