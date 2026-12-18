# Narration voice (Kokoro, runs locally and free)

Records the narrator's audio. Only the Minet API and worker talk to it (`KOKORO_URL`), so keep it on
127.0.0.1.

1. Create its own environment and install: `python -m venv .venv`, activate it, `pip install -r requirements.txt`
2. Download the two model files into this folder (about 350 MB, not stored in git):
   - https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
   - https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
3. Start it: `python -m uvicorn server:app --host 127.0.0.1 --port 8880`

FFmpeg must be on the PATH (it turns the audio into MP3). Check it is up: http://127.0.0.1:8880/health
