# AE-MapViewer

A full-stack application for map visualization with robot tracking and analytics.

## Prerequisites

- Python 3.8+
- Node.js 14+
- npm or yarn

## Quick Start

### 1. Backend Setup

Navigate to the backend directory and install dependencies:

```bash
cd backend
pip install -r requirements.txt
```
Set MongoDB url in .env file

### 2. Frontend Setup

Navigate to the frontend directory and install dependencies:

```bash
cd frontend
npm install
```

### 3. Configure Frontend Environment

Create a `.env` file in the `frontend` directory:

```dotenv
REACT_APP_BACKEND_URL=http://localhost:8000
```

## Launching the Application

You need to run **two services** in parallel. Open two separate terminals:

### Terminal 1: Start the Backend

```bash
cd backend
python -m uvicorn server:app --host 0.0.0.0 --port 8000 --reload
```

The backend will be available at `http://localhost:8000`

### Terminal 2: Start the Frontend

```bash
cd frontend
npm start
```

The frontend will automatically open at `http://localhost:3000`
