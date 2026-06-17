FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN addgroup --system siglum \
    && adduser --system --ingroup siglum --home /home/siglum siglum \
    && mkdir -p /home/siglum/.siglum \
    && chown -R siglum:siglum /home/siglum

COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN python -m pip install --upgrade pip \
    && python -m pip install .

USER siglum
WORKDIR /home/siglum

CMD ["siglum", "status", "--json"]
