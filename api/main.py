from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from database.db import init_db
from browser.manager import browser_manager
from api.routes import resume, agent


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield
    await browser_manager.stop()


app = FastAPI(
    title="Job Apply Bot",
    description="AI-powered job application agent for Naukri & Instahyre",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(resume.router)
app.include_router(agent.router)

app.mount("/static", StaticFiles(directory="frontend/static"), name="static")


@app.get("/")
async def index():
    return FileResponse("frontend/static/index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}
