FROM python:3.11-slim

RUN useradd --create-home --shell /bin/false sandbox
USER sandbox
WORKDIR /workspace

CMD ["python", "-I"]
