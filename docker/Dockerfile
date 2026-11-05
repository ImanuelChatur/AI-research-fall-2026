# Start from an official image that already has Python 3.14.7 installed
FROM python:3.14.7-slim
# Install git (the harness uses it to see the agent's changes)
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

# NEW: create a normal (non-admin) user called "agent"
RUN useradd --create-home --uid 1000 agent

# Everything after this happens inside the /app folder in the image
WORKDIR /app

# Copy just the requirements files in first, then install the packages
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

# Now copy the rest of the app in, owned by agent so it can edit the files
COPY --chown=agent:agent . .

# NEW: let agent create files in /app, and pre-make instance/ for the app
RUN mkdir -p instance && chown agent:agent /app /app/instance

# NEW: from here on, everything runs as agent instead of root
USER agent

# What the container does when it starts: run the tests
CMD ["python", "-m", "pytest", "-q"]