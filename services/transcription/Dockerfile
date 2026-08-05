FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
RUN pip install --no-cache-dir -e .
# Bake the whisper model into the image so the service transcribes OFFLINE at runtime.
ENV WHISPER_MODEL=base.en WHISPER_MODEL_DIR=/models
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('base.en', download_root='/models', device='cpu', compute_type='int8')"
# From here on, no network: the model is cached in the image.
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
COPY . .
EXPOSE 8200
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8200"]
