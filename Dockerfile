FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY rag.py rag_api.py evaluate.py test_rag.py test_chain.py ./
COPY 0*.md ./
ENTRYPOINT ["python"]
CMD ["rag.py", "Open WebUI 模型列表为空，应该怎样排查？"]
