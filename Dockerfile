# Hugging Face Spaces (Docker SDK). Cloud Run would take the same image; it needs billing,
# which this prototype does not have - see DEVIATIONS.md.
FROM python:3.12-slim

# HF Spaces serves on 7860 and runs the container as a non-root user.
ENV PORT=7860 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY configs/ ./configs/
COPY console/ ./console/
COPY app.py ./
# The PRE-COMPUTED ranked list. The container never runs the pipeline: a cold Space plus a
# rate-limited free API is not something to discover during a demo.
COPY data/out/recommendations.json ./data/out/recommendations.json
COPY data/mplads/ ./data/mplads/
COPY schema/ ./schema/
COPY LICENSE README.md ./

EXPOSE 7860
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7860"]
