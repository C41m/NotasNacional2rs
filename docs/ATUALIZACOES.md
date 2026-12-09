# Atualizações do 2RS Notas

**Atualizado em:** 09/12/2026

Este documento resume, em linguagem simples, o que mudou no sistema. Ele é para quem usa o 2RS Notas no dia a dia — não é necessário conhecimento técnico.

---

## 1. Portal do cliente

O cliente agora tem uma área própria, separada da área da equipe.

- Entra com **CNPJ e senha** (não usa e-mail).
- No primeiro acesso, é obrigado a trocar a senha provisória.
- Vê um painel com notas emitidas, valores, impostos e gráfico por competência.
- Consulta a lista de notas e baixa o **DANFSe** (PDF oficial).
- Abre solicitações para a equipe e anexa arquivos (PDF ou XML).
- Pede a **emissão de uma NFS-e** e acompanha o andamento.
- Só enxerga os dados da própria empresa.

## 2. Área da equipe

- Login com **usuário interno** (não e-mail).
- Fila de solicitações com filtros por status e tipo.
- Respostas com anexos e histórico completo.
- Contador de solicitações não lidas.
- Emissão de NFS-e vinculada à solicitação, com a nota (PDF/XML) anexada na entrega.

## 3. Cofre de documentos

O cofre guarda documentos fiscais que antes ficavam espalhados no Google Drive.

- A conexão com o Drive é **somente leitura**. O Drive é a origem; o cofre é a cópia segura no banco.
- Reconhece, por enquanto, **PGDAS-D** e **DAS** do Simples Nacional.
- Guarda o PDF original e os dados extraídos (competência, valores, tributos etc.).
- Mostra o status de cada arquivo:
  - **Pendente:** ainda não processado.
  - **Classificado:** lido e reconhecido.
  - **Sem texto:** PDF só de imagem, precisa de revisão.
  - **Protegido:** PDF com senha.
  - **Layout desconhecido:** não é um modelo reconhecido.
  - **Empresa não cadastrada:** o CNPJ do documento ainda não existe no sistema.
- A sincronização mostra o progresso em duas etapas: **mapeando** os arquivos e **lendo** o conteúdo.
- Quando uma empresa é cadastrada depois, os arquivos dela voltam automaticamente para a fila.
- O cofre **não usa inteligência artificial** em nenhuma etapa.

## 4. Análise fiscal

A tela de análise compara o que a empresa **declarou** no PGDAS com o que ela **emitiu** em NFS-e.

- **Conforme:** diferença de até 5%.
- **Atenção:** diferença de até 20%.
- **Divergente:** diferença acima de 20%.
- **Sem PGDAS / Sem NFS-e:** falta uma das duas informações.
- Mostra gráficos, indicadores e uma lista de pontos de atenção.
- O anexo do Simples (I a V) é preenchido quando o próprio documento permite identificar. Quando há dúvida entre III e V, o campo fica em branco e o sistema avisa.

## 5. Melhorias de uso

- Menu com seções fixas: Principal, Downloads, Atendimento, Documentos e Administração. Os badges mostram solicitações não lidas e downloads em andamento.
- **Carregamento previsível:** na primeira abertura a tela mostra blocos de carregamento (esqueleto); ao atualizar, aparece uma faixa única **“Atualizando dados…”** e os filtros ficam travados até a consulta terminar. Botões de ação mostram o próprio progresso, sem indicador duplicado.
- **Filtros no lugar certo:** nas telas de lista (Notas, Documentos, Cofre, Empresas, Usuários e Solicitações) os filtros ficam dentro do card da tabela. Em **Visão geral** e **Análise por empresa**, ficam acima dos indicadores, porque mudam a página inteira.
- **Totais corrigidos:** notas canceladas e eventos de cancelamento não entram mais nos indicadores da **Análise por empresa** e da **Visão geral**. Eles continuam visíveis na lista de notas, para histórico.
- Os filtros não ficam mais aparecendo na URL.
- Telas com tema claro e escuro, com foco em acessibilidade.
- Download de notas em lote com barra de progresso mais honesta.
- Correção do erro **“A ADN não devolveu notas para este lote”**: agora o sistema tenta novamente quando a conexão cai e mostra o motivo real quando há falha.

## 6. Segurança e privacidade

- Senhas são guardadas com hash (não ficam visíveis no banco).
- A sessão expira em 12 horas.
- Cada cliente só acessa a própria empresa.
- Funcionários não podem criar, editar ou excluir empresas; isso é exclusivo do administrador.
- Login e ações críticas ficam registrados em auditoria.
- A credencial do Google Drive é criptografada e nunca é devolvida pela API.
- Anexos têm limite de 3 MB e só aceitam tipos permitidos.

## 7. O que ainda merece atenção

- Ainda não há um **DAS real** para validar a leitura desse modelo; o PGDAS já foi testado.
- PDFs protegidos por senha ou com layout desconhecido ficam para análise manual.
- Melhorias de segurança planejadas: chave de máquina separada da chave de IA, limite de tentativas de login compartilhado entre servidores e cabeçalhos de segurança adicionais.
- O download de notas depende da disponibilidade da ADN. Se o órgão estiver instável, pode ser necessário tentar novamente.

## 8. Onde ficam os dados

- **Cadastros, notas, cofre e auditoria:** banco PostgreSQL (Supabase).
- **PDFs originais:** Google Drive (origem) e cópia no banco (cofre).
- **XMLs e dados das notas:** banco de dados.

## 9. Para a equipe técnica

- Backend: FastAPI + SQLAlchemy/Alembic. Migrações **010 a 016**.
- Frontend: Angular 22.
- Novos módulos de API: `/auth`, `/users`, `/painel`, `/tickets`, `/integrations`, `/cofre` e `/nfse/analise/fiscal`.
- Testes disponíveis em `tests/` e todos passando.
- Deploy atual: backend no Render e frontend na Vercel.
- `structlog` restaurado no `requirements.txt`: sem ele o container falhava no boot e o deploy automático do Render ficava preso na última versão boa.
