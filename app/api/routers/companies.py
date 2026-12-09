from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.core.auth import hash_senha, nova_sessao
from app.core.database import get_db
from app.core.deps import somente_admin, somente_interno
from app.services.certificate_service import save_certificate
from app.services.audit_service import registrar_acao
from app.schemas.company import (
    CompanyAccessOut, CompanyAccessPasswordOut, CompanyAccessUpdate,
    CompanyCreate, CompanyCreatedOut, CompanyUpdate, CompanyOut,
)
from app.models.company import Company
from app.models.session import UserSession
from app.models.user import User
from typing import List

router = APIRouter(
    prefix="/companies", tags=["companies"], dependencies=[Depends(somente_interno)]
)


def _company_out(company: Company, usuario: User | None) -> CompanyOut:
    """Empresa + situação do login (sem expor hash/senha)."""
    return CompanyOut(
        **company.__dict__,
        validade_cert=company.certificate.validade if company.certificate else None,
        has_access=usuario is not None,
        access_active=usuario.is_active if usuario else None,
        access_must_change_password=usuario.must_change_password if usuario else None,
    )

@router.post("/", response_model=CompanyCreatedOut, status_code=status.HTTP_201_CREATED)
def create_company(
    company: CompanyCreate,
    request: Request,
    _admin: User = Depends(somente_admin),
    db: Session = Depends(get_db),
):
    existing = db.execute(select(Company).where(Company.cnpj == company.cnpj)).scalar_one_or_none()
    if existing:
        raise HTTPException(400, "CNPJ already registered")
    if db.query(User).filter(User.cnpj == company.cnpj).first():
        raise HTTPException(409, "Já existe conta de login para este CNPJ")

    db_company = Company(nome=company.nome, cnpj=company.cnpj, id_dominio=company.id_dominio)
    db.add(db_company)
    db.commit()
    db.refresh(db_company)

    try:
        cert = save_certificate(db, db_company.id, company.pfx_base64, company.password)
    except Exception as e:
        db.rollback()
        raise HTTPException(400, f"Certificate error: {str(e)}")

    temporaria = nova_sessao()[:16]
    acesso = User(
        role="empresa",
        nome=company.nome,
        cnpj=company.cnpj,
        company_id=db_company.id,
        password_hash=hash_senha(temporaria),
        must_change_password=True,
        is_active=True,
    )
    db.add(acesso)
    registrar_acao(
        db,
        "empresa_criada",
        "empresa",
        entidade_id=db_company.id,
        detalhes={"cnpj": company.cnpj},
        request=request,
        commit=False,
    )

    # Arquivos do cofre que estavam esperando esta empresa voltam para a fila
    # e sao relidos na proxima sincronizacao.
    from app.models import CofreArquivo

    db.query(CofreArquivo).filter(
        CofreArquivo.cnpj == company.cnpj,
        CofreArquivo.status == "empresa_nao_cadastrada",
    ).update({CofreArquivo.status: "pendente"}, synchronize_session=False)

    db.commit()

    return CompanyCreatedOut(
        **company.model_dump(),
        id=db_company.id,
        created_at=db_company.created_at,
        updated_at=db_company.updated_at,
        validade_cert=cert.validade,
        temporary_password=temporaria,
        has_access=True,
        access_active=True,
        access_must_change_password=True,
    )

@router.get("/", response_model=List[CompanyOut])
def list_companies(page: int = 1, limit: int = 20, search: str = "", db: Session = Depends(get_db)):
    query = select(Company).options(selectinload(Company.certificate)).order_by(Company.id)
    if search:
        query = query.where(Company.nome.icontains(search) | Company.cnpj.icontains(search))
    result = db.execute(query.offset((page-1)*limit).limit(limit))
    companies = result.scalars().all()
    ids = [c.id for c in companies]
    acessos = {
        usuario.company_id: usuario
        for usuario in db.query(User).filter(
            User.company_id.in_(ids), User.role == "empresa"
        ).all()
    } if ids else {}
    return [_company_out(c, acessos.get(c.id)) for c in companies]

@router.get("/{company_id}", response_model=CompanyOut)
def get_company(company_id: int, db: Session = Depends(get_db)):
    result = db.execute(select(Company).options(selectinload(Company.certificate)).where(Company.id == company_id))
    company = result.scalar_one_or_none()
    if not company:
        raise HTTPException(404, "Company not found")
    return _company_out(company, _acesso_empresa(db, company_id))

def _acesso_empresa(db: Session, company_id: int) -> User | None:
    return db.query(User).filter(
        User.company_id == company_id, User.role == "empresa"
    ).first()


def _acesso_out(company: Company, usuario: User | None) -> CompanyAccessOut:
    if not usuario:
        return CompanyAccessOut(has_access=False)
    return CompanyAccessOut(
        has_access=True,
        user_id=usuario.id,
        login=usuario.cnpj or company.cnpj,
        is_active=usuario.is_active,
        must_change_password=usuario.must_change_password,
        created_at=usuario.created_at,
    )


@router.get("/{company_id}/access", response_model=CompanyAccessOut)
def obter_acesso_empresa(
    company_id: int,
    admin: User = Depends(somente_admin),
    db: Session = Depends(get_db),
):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(404, "Empresa não encontrada")
    return _acesso_out(company, _acesso_empresa(db, company_id))


@router.post(
    "/{company_id}/access",
    response_model=CompanyAccessPasswordOut,
    status_code=status.HTTP_201_CREATED,
)
def criar_acesso_empresa(
    company_id: int,
    request: Request,
    admin: User = Depends(somente_admin),
    db: Session = Depends(get_db),
):
    """Cria o login da empresa para cadastros antigos que ainda não têm conta."""
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(404, "Empresa não encontrada")
    if _acesso_empresa(db, company_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Empresa já possui acesso")
    if db.query(User).filter(User.cnpj == company.cnpj).first():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Já existe uma conta de login com este CNPJ",
        )

    temporaria = nova_sessao()[:16]
    usuario = User(
        role="empresa",
        nome=company.nome,
        cnpj=company.cnpj,
        company_id=company.id,
        password_hash=hash_senha(temporaria),
        must_change_password=True,
        is_active=True,
    )
    db.add(usuario)
    db.flush()
    registrar_acao(
        db, "acesso_empresa_criado", "empresa", entidade_id=company.id,
        detalhes={"user_id": usuario.id, "cnpj": company.cnpj},
        usuario=admin, request=request, commit=False,
    )
    db.commit()
    db.refresh(usuario)
    return CompanyAccessPasswordOut(
        user_id=usuario.id, login=usuario.cnpj or company.cnpj,
        temporary_password=temporaria,
    )


@router.post(
    "/{company_id}/access/reset-password",
    response_model=CompanyAccessPasswordOut,
)
def gerar_senha_acesso_empresa(
    company_id: int,
    request: Request,
    admin: User = Depends(somente_admin),
    db: Session = Depends(get_db),
):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(404, "Empresa não encontrada")
    usuario = _acesso_empresa(db, company_id)
    if not usuario:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Empresa ainda não possui acesso; crie o acesso primeiro",
        )

    temporaria = nova_sessao()[:16]
    usuario.password_hash = hash_senha(temporaria)
    usuario.must_change_password = True
    db.query(UserSession).filter(UserSession.user_id == usuario.id).delete()
    registrar_acao(
        db, "senha_provisoria_gerada", "usuario", entidade_id=usuario.id,
        detalhes={"role": "empresa", "company_id": company_id},
        usuario=admin, request=request, commit=False,
    )
    db.commit()
    return CompanyAccessPasswordOut(
        user_id=usuario.id, login=usuario.cnpj or company.cnpj,
        temporary_password=temporaria,
    )


@router.patch("/{company_id}/access", response_model=CompanyAccessOut)
def atualizar_acesso_empresa(
    company_id: int,
    body: CompanyAccessUpdate,
    request: Request,
    admin: User = Depends(somente_admin),
    db: Session = Depends(get_db),
):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(404, "Empresa não encontrada")
    usuario = _acesso_empresa(db, company_id)
    if not usuario:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Empresa ainda não possui acesso; crie o acesso primeiro",
        )

    if usuario.is_active != body.is_active:
        if not body.is_active:
            db.query(UserSession).filter(UserSession.user_id == usuario.id).delete()
        usuario.is_active = body.is_active
        registrar_acao(
            db, "acesso_empresa_alterado", "usuario", entidade_id=usuario.id,
            detalhes={"is_active": body.is_active, "company_id": company_id},
            usuario=admin, request=request, commit=False,
        )
        db.commit()
        db.refresh(usuario)

    return _acesso_out(company, usuario)


@router.patch("/{company_id}", response_model=CompanyOut)
def update_company(
    company_id: int,
    update: CompanyUpdate,
    _admin: User = Depends(somente_admin),
    db: Session = Depends(get_db),
):
    result = db.execute(select(Company).options(selectinload(Company.certificate)).where(Company.id == company_id))
    company = result.scalar_one_or_none()
    if not company:
        raise HTTPException(404, "Company not found")

    if update.nome:
        company.nome = update.nome
    if update.id_dominio is not None:
        company.id_dominio = update.id_dominio

    if update.pfx_base64 or update.password:
        if not update.pfx_base64 or not update.password:
            raise HTTPException(400, "Both PFX and password required for certificate update")
        if company.certificate:
            db.delete(company.certificate)
            db.flush()
        save_certificate(db, company.id, update.pfx_base64, update.password)

    db.commit()
    db.refresh(company)
    return _company_out(company, _acesso_empresa(db, company_id))

@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_company(
    company_id: int,
    _admin: User = Depends(somente_admin),
    db: Session = Depends(get_db),
):
    result = db.execute(select(Company).where(Company.id == company_id))
    company = result.scalar_one_or_none()
    if not company:
        raise HTTPException(404, "Company not found")
    db.delete(company)
    db.commit()
