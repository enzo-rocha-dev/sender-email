# Sender Email

![Python](https://img.shields.io/badge/Python-555?logo=python&logoColor=white) ![Streamlit](https://img.shields.io/badge/Streamlit-555?logo=streamlit&logoColor=white) ![Gmail](https://img.shields.io/badge/Gmail%20SMTP-555?logo=gmail&logoColor=white)

## Objetivo

O Sender Email envia e-mails HTML personalizados em massa usando a conta Gmail de quem acessa. Não pede cadastro e não usa banco de dados. Envie apenas para quem aceitou receber: spam pode fazer o Gmail bloquear sua conta.

| Etapa | O que dá para fazer |
|---|---|
| 1. Destinatários | Enviar uma planilha CSV ou Excel, ou digitar a lista no app; cada coluna vira uma variável, como `{{nome}}`. |
| 2. Criar com IA (opcional) | Montar um prompt para copiar e colar em uma IA. |
| 3. Mensagem | Editar assunto e HTML, com pré-visualização por linha. |
| 4. Enviar | Enviar um teste, disparar, acompanhar enviados e erros e baixar o relatório em CSV. |

Privacidade:

- E-mail, nome de exibição, intervalo, assunto e HTML ficam no `localStorage` do navegador de quem usa.
- A senha só é guardada se a pessoa marcar **Lembrar a senha**.
- A lista de destinatários e a senha passam pelo servidor durante a sessão e não são gravadas.

## Tecnologias

Python 3.10+, Streamlit, pandas, openpyxl e xlrd (Excel), streamlit-js-eval (`localStorage`) e SMTP do Gmail.

## Começando

```bash
git clone https://github.com/enzo-rocha-dev/sender-email.git
cd sender-email
python -m venv .venv
```

Ative o ambiente com `.\.venv\Scripts\Activate.ps1` (PowerShell) ou `source .venv/bin/activate` (Linux e Mac) e instale as dependências:

```bash
pip install -r requirements.txt
```

Para enviar, cada pessoa usa a própria conta Gmail com uma senha de app, não a senha normal:

1. Ative a verificação em duas etapas na Conta Google.
2. Acesse https://myaccount.google.com/apppasswords.
3. Dê um nome à senha e copie os 16 caracteres.

Contas Gmail gratuitas enviam até cerca de 500 e-mails por dia.

## Rodando localmente

```bash
python -m streamlit run app.py
```

Abre em http://localhost:8501.

## Publicação

Para publicar no Streamlit Community Cloud:

1. Acesse https://share.streamlit.io e clique em **Create app**.
2. Escolha este repositório, a branch `main` e o arquivo `app.py`.
3. Clique em **Deploy**.

## Estrutura

```
app.py                      interface, lista de destinatários e envio
requirements.txt            dependências
.streamlit/config.toml      tema e configurações
exemplo_destinatarios.csv   planilha de exemplo
```

## Licença

MIT. Veja [LICENSE](LICENSE).
