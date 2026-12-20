# HeartLine worker image (Hugging Face Spaces "Docker" SDK, Render, or any container host).
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY heartline_worker ./heartline_worker
ENV PORT=7860 PYTHONUNBUFFERED=1
EXPOSE 7860
# Set SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, TWILIO_* and APP_BASE_URL as host secrets.
CMD ["python", "-m", "heartline_worker.serve"]
