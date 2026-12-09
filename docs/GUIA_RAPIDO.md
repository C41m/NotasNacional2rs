# Guia rápido de uso — 2RS Notas

## Quem acessa o quê

| Perfil | Como entra | O que pode fazer |
|---|---|---|
| **Cliente (empresa)** | CNPJ + senha | Ver o painel, baixar notas/DANFSe, abrir solicitações, pedir emissão de NFS-e |
| **Funcionário** | Usuário interno + senha | Atender solicitações, baixar notas, usar o cofre e a análise fiscal |
| **Administrador** | Usuário interno + senha | Tudo do funcionário + cadastrar empresas, gerenciar acessos e usuários, conectar o Drive |

---

## Cliente — primeiros passos

1. Acesse a tela de login.
2. Informe o **CNPJ** (com ou sem pontuação) e a senha provisória recebida.
3. O sistema vai pedir a troca da senha. Crie uma senha nova com pelo menos 8 caracteres.
4. No **Painel**, confira notas, valores, impostos e o gráfico por mês.
5. Em **Solicitações**, abra um chamado, anexe PDF/XML e acompanhe as respostas.
6. Para pedir uma NFS-e, use a opção de emissão e informe os dados do serviço e do tomador.
7. Para baixar uma nota, abra a lista de notas e use o botão de download do DANFSe.

## Funcionário — rotina

1. Entre pela tela de **login interno**.
2. Em **Solicitações**, veja a fila, filtre por status e responda com anexos.
3. Em **Download NFSe**, escolha as empresas e o período e acompanhe o progresso.
4. Em **Cofre de documentos**, clique em **Sincronizar** para buscar os PDFs novos do Drive.
5. Em **Análise por empresa**, escolha a empresa e o período para comparar PGDAS e NFS-e.

## Administrador — configurações

- **Cadastrar empresa:** informe razão social, CNPJ e o certificado A1 (arquivo e senha).
- **Gerar acesso do cliente:** na lista de empresas, use o botão de chave para criar o login ou redefinir a senha.
- **Criar funcionário:** em **Usuários**, cadastre nome, usuário e senha.
- **Conectar o Drive:** em **Configurações**, cole os dados da conta de serviço e teste a conexão.
- **Sincronizar o cofre:** em **Cofre de documentos**, use **Sincronizar** e acompanhe o progresso.

---

## Filtros e carregamento

- **Primeira abertura:** a tela mostra blocos cinza (esqueleto) enquanto os dados chegam.
- **Atualização:** aparece a faixa **“Atualizando dados…”** no topo e os filtros ficam travados até a consulta terminar. Não é preciso clicar de novo.
- **Telas de lista** (Notas, Documentos, Cofre, Empresas, Usuários e Solicitações): os filtros ficam dentro do card da tabela.
- **Visão geral** e **Análise por empresa**: os filtros ficam acima dos indicadores, porque mudam a página inteira.

---

## Problemas comuns

**“A ADN não devolveu notas para este lote.”**
A conexão com a ADN pode oscilar. Tente rodar o download novamente. Se continuar, confira se o certificado da empresa está válido.

**“Certificado vencido” ou erro ao baixar notas.**
Atualize o certificado A1 no cadastro da empresa.

**“Empresa não cadastrada” no cofre.**
O PDF tem um CNPJ que ainda não existe no sistema. Cadastre a empresa com esse CNPJ; os arquivos voltam para a fila automaticamente.

**PDF “protegido” ou “sem texto”.**
O arquivo tem senha ou é uma imagem sem texto. Esses casos ficam para conferência manual.

**Cliente esqueceu a senha.**
O administrador gera uma nova senha provisória no botão de acesso do cliente.

**Solicitação não aparece para o cliente.**
Confirme se o acesso do cliente está ativo e se a solicitação foi aberta pela empresa correta.

---

## Regras importantes

- Não compartilhe login e senha.
- Cada cliente vê somente os dados da própria empresa.
- A exclusão de uma empresa é definitiva.
- Anexos aceitos: PDF, XML e alguns formatos de imagem/documento, até **3 MB**.
- Login e ações críticas ficam registrados na auditoria.
