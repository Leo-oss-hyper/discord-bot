FROM python:3.11-slim

# ffmpeg needed by discord.py voice; not strictly required for a silent
# "stay in voice" bot, but kept so voice features can be added later
# without rebuilding the image.
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py .

CMD ["python", "bot.py"]
