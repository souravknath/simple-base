# BrowserCloud — Live Cross-Browser Testing Platform

A self-hosted, BrowserStack-like live interactive browser testing tool built with **FastAPI**, **React + TypeScript + noVNC**, **PostgreSQL**, **Redis**, and **Docker**.

## Quick Start

### 1. Build the Browser Container Images
```powershell
.\scripts\build-browsers.ps1
```

### 2. Start the Platform
```powershell
docker compose up --build
```

Open **http://localhost:3000**, create an account, choose **Google Chrome** or **Mozilla Firefox**, pick a viewport resolution, and launch a live interactive browser session.

## Architecture
- **Frontend (`frontend/`)**: React + Vite + Tailwind CSS + `@novnc/novnc` served via Nginx (with `/api` and `/ws` reverse proxy).
- **Control Plane (`backend/`)**: FastAPI + async SQLAlchemy + Redis + Docker Python SDK (`DockerOrchestrator`, `SessionReaper`, and authenticated WebSocket VNC proxy).
- **Browser Containers (`browser-images/`)**: Ephemeral Linux containers running TigerVNC (`Xvnc`), `openbox`, `websockify`, and Chrome/Firefox on an isolated Docker bridge network with strict CPU, memory, and capability limits.
