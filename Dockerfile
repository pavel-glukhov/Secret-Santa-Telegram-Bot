FROM python:3.14.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /code
COPY requirements.txt /code/
RUN pip install -r requirements.txt

COPY . /code

# the application does not need root
RUN useradd --system --no-create-home santa && chown -R santa /code
USER santa

CMD ["python", "-m", "app.runtimes.polling"]
