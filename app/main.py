import sys
import asyncio

if sys.platform.startswith("win"):
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.core.config import settings
from app.core.database import engine
from app.api.routers.companies import router as companies_router
from app.api.routers.nfse import router as nfse_router
from app.api.routers.auditoria import router as auditoria_router
from app.api.routers.documentos import router as documentos_router
from app.api.routers.auth import router as auth_router
from app.api.routers.users import router as users_router
from app.api.routers.painel import router as painel_router
from app.api.routers.tickets import router as tickets_router
from app.api.routers.integrations import router as integrations_router
from app.api.routers.cofre import router as cofre_router
from app.api.routers.analise_fiscal import router as analise_fiscal_router
import structlog

structlog.configure(processors=[
    structlog.processors.TimeStamper(fmt="iso"),
    structlog.processors.JSONRenderer()
])

# Keepalive gerenciado pelo UptimeRobot (https://uptimerobot.com)
# O self-ping em localhost não conta como tráfego externo no Render free tier.

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Jobs de sincronizacao do cofre morrem junto com o processo. Sem isso um
    # reinicio deixaria o status "running" para sempre e bloquearia novos lotes.
    try:
        from sqlalchemy import text

        with engine.begin() as conexao:
            conexao.execute(
                text(
                    "UPDATE cofre_jobs SET status = 'error', "
                    "mensagem = 'Interrompido por reinicio do servidor', "
                    "finalizado_em = now() "
                    "WHERE status IN ('queued', 'running')"
                )
            )
    except Exception:  # tabela pode ainda nao existir em ambiente novo
        pass

    yield
    engine.dispose()  # dispose() is synchronous, not async

app = FastAPI(title="NFSe Backend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

@app.get("/health")
async def health():
    return {"status": "healthy"}

@app.head("/health")
async def health_head():
    return {"status": "healthy"}

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(painel_router)
app.include_router(tickets_router)
app.include_router(integrations_router)
app.include_router(companies_router)
app.include_router(nfse_router)
app.include_router(auditoria_router)
app.include_router(documentos_router)
app.include_router(cofre_router)
app.include_router(analise_fiscal_router)
