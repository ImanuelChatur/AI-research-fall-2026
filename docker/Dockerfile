# Start from an official image that already has Python 3.14.7 installed
FROM python:3.14.7-slim

# Everything after this happens inside the /app folder in the image
WORKDIR /app

# Copy just the requirements files in first, then install the packages
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

# Now copy the rest of the app in
COPY . .

# What the container does when it starts: run the tests
CMD ["python", "-m", "pytest", "-q"]