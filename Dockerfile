FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CLOUD=1 \
    DATA_DIR=/app/data

# Install Tesseract OCR + Simplified Chinese language pack for cloud screenshot parsing
RUN apt-get update && apt-get install -y --no-install-recommends \
      tesseract-ocr \
      tesseract-ocr-chi-sim \
      ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY app.py requirements.txt ./
COPY quant ./quant
COPY static ./static

RUN mkdir -p /app/data

EXPOSE 8765

CMD ["sh", "-c", "python app.py ${PORT:-8765}"]
