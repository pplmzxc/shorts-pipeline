#!/usr/bin/env bash
# 새 세션에서 한 번 실행: TTS·렌더링 환경 준비
set -e
pip install -q --break-system-packages onnxruntime huggingface_hub soundfile librosa pyyaml numpy pillow yt-dlp faster-whisper 2>&1 | grep -v WARNING || true
[ -d /home/claude/supertonic ] || git clone -q --depth 1 https://github.com/supertone-inc/supertonic.git /home/claude/supertonic
[ -f /home/claude/st3/onnx/tts.json ] || [ -d /home/claude/st3/onnx ] || python3 -c "from huggingface_hub import snapshot_download; snapshot_download('Supertone/supertonic-3', local_dir='/home/claude/st3')"
fc-list :lang=ko | grep -q NotoSansCJK || echo "WARN: Noto Sans CJK 폰트 없음"
which ffmpeg >/dev/null || echo "WARN: ffmpeg 없음"
echo "setup ok"
