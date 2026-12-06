FROM python:3.12-slim 
RUN pip install --no-cache-dir flask requests gunicorn pymongo 
WORKDIR /app 
RUN mkdir -p /app/templates /app/static /data 
VOLUME ["/app", "/data"] 
ENV FLASK_APP=app.py 
EXPOSE 5000 
CMD ["flask", "run", "--host=0.0.0.0", "--port=5000", "--debug"]