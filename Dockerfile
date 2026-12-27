# Crucible's gate in a box: the same Python and the same result on any computer.
#   docker build -t crucible-ai .
#   docker run --rm crucible-ai                      compare the scores with the accepted ones
#   docker run --rm crucible-ai python -m pytest -q  run the tests
#   docker run --rm -p 8080:8080 crucible-ai python service.py   the web service
# No key and no internet are needed. Asking the agents and the models happens on the laptop, not in here.
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --no-create-home --uid 10001 crucible
USER 10001
ARG VERSION=dev
ENV CRUCIBLE_VERSION=$VERSION
CMD ["python", "gate.py"]
