#!/bin/bash
# Activate virtual environment and start the job bot
cd "$(dirname "$0")"

if [ ! -f ".env" ]; then
  echo "ERROR: .env file not found. Copy .env.example to .env and fill in your credentials."
  exit 1
fi

source venv/bin/activate
python main.py
