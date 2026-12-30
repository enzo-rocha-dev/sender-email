"""Sender Email — envio de e-mails HTML personalizados em massa pelo Gmail.

Sem banco de dados: as configurações e o modelo ficam salvos no navegador de quem usa
(localStorage). A planilha e a senha passam pelo servidor só durante a sessão.

Rodar:  python -m streamlit run app.py
"""
import base64
import hashlib
import html
import json
import re
import smtplib
import ssl
import time
from collections import Counter
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr

import pandas as pd
import streamlit as st
from streamlit_js_eval import streamlit_js_eval

# Logo do projeto e dados do rodapé. Deixe vazio o que não se aplica.
LOGO = ""  # caminho do arquivo, ex.: "logo.svg"
AUTOR = "Enzo Rocha"
SOBRE_AUTOR = "Estudante de Ciência da Computação da USP"
LINKEDIN = "https://www.linkedin.com/in/enzoeliasrocha/"
GITHUB = "https://github.com/enzo-rocha-dev"
REPOSITORIO = "https://github.com/enzo-rocha-dev/sender-email"

st.set_page_config(page_title="Sender Email — envio de e-mails em massa", layout="wide")
if LOGO:
    st.logo(LOGO)

VAR_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SMTP_HOST, SMTP_PORT = "smtp.gmail.com", 465
LS_KEY = "sender_email_v1"  # chave no localStorage do navegador
CAMPOS_SALVOS = ["remetente", "nome_exib", "intervalo", "assunto", "corpo", "lembrar_senha"]

EXEMPLO_ASSUNTO = "{{nome}}, sua vaga no {{curso}} está garantida"
EXEMPLO_HTML = """<div style="display:none;max-height:0;overflow:hidden;">Confira data, horário e o link de acesso da sua turma.</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f5f7;padding:24px 0;">
  <tr><td align="center">
    <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#ffffff;border-radius:8px;font-family:Arial,Helvetica,sans-serif;color:#1f2933;">
      <tr><td style="background:#2563eb;padding:24px 32px;border-radius:8px 8px 0 0;color:#ffffff;font-size:20px;font-weight:bold;">
        Inscrição confirmada
      </td></tr>
      <tr><td style="padding:32px;font-size:16px;line-height:24px;">
        <p style="margin:0 0 16px;">Olá, {{nome}}!</p>
        <p style="margin:0 0 16px;">Sua inscrição no <strong>{{curso}}</strong> foi confirmada. As aulas começam em <strong>{{data}}</strong>.</p>
        <p style="margin:0 0 24px;">Guarde o link abaixo: é por ele que você vai entrar na turma.</p>
        <table role="presentation" cellpadding="0" cellspacing="0"><tr>
          <td style="background:#2563eb;border-radius:6px;">
            <a href="https://exemplo.com/turma" style="display:inline-block;padding:12px 24px;color:#ffffff;text-decoration:none;font-weight:bold;">Acessar a turma</a>
          </td>
        </tr></table>
      </td></tr>
      <tr><td style="padding:16px 32px 32px;font-size:12px;line-height:18px;color:#6b7280;">
        Equipe de Cursos · Este e-mail foi enviado para {{email}}.<br>
        Não quer mais receber? Responda com SAIR.
      </td></tr>
    </table>
  </td></tr>
</table>"""
EXEMPLO_CSV = "email,nome,curso,data\nana@exemplo.com,Ana,Curso de Python,10/11\nbruno@exemplo.com,Bruno,Curso de Excel,12/11\n"

PROMPT_BASE = """Você é especialista em e-mail marketing e em HTML para e-mail.

Escreva um e-mail com estas informações:
- Objetivo: [[objetivo]]
- Público: [[publico]]
- Tom de voz: [[tom]]
- Chamada para ação (botão): "[[cta_texto]]" levando para [[cta_link]]
- Quem assina: [[assinatura]]
- Detalhes importantes: [[detalhes]]

PERSONALIZAÇÃO
Use somente estas variáveis, exatamente neste formato (chaves duplas), onde fizer sentido:
[[variaveis]]
Não crie variáveis novas e não troque o nome delas.

REGRAS DO HTML (obrigatórias)
1. Compatível com Gmail e Outlook: layout em <table>, largura máxima de 600px, centralizado.
2. Todo o CSS inline (atributo style). Não use <style>, <script>, <head>, CSS externo, fontes externas nem JavaScript.
3. Fonte: Arial, Helvetica, sans-serif. Texto com no mínimo 14px e bom contraste.
4. Comece com um texto de pré-visualização oculto: <div style="display:none;max-height:0;overflow:hidden;">...</div>
5. Um único botão principal, feito com <a> estilizado dentro de uma <td>.
6. Imagens só com URL https absoluta e com alt. Se eu não passar imagem, não use nenhuma.
7. Parágrafos curtos (até 3 linhas), linguagem clara, sem palavras com cara de spam ("GRÁTIS!!!", "URGENTE").
8. Rodapé com quem envia e a frase: "Não quer mais receber? Responda com SAIR."

FORMATO DA RESPOSTA (exatamente assim, sem explicações):
ASSUNTO: <até 60 caracteres, pode usar variáveis>
HTML:
```html
<código completo, começando pela div de pré-visualização>
```"""

PADROES_PROMPT = {
    "objetivo": "Confirmar a inscrição e enviar o link de acesso à turma",
    "publico": "Alunos recém-inscritos em cursos livres",
    "tom": "Acolhedor e direto",
    "cta_texto": "Acessar a turma",
    "cta_link": "https://exemplo.com/turma",
    "assinatura": "Equipe de Cursos",
    "detalhes": "As aulas começam na data informada; guardar o link de acesso",
}

for _k, _v in {"remetente": "", "senha": "", "nome_exib": "", "intervalo": 1.0, "assunto": "",
               "corpo": "", "lembrar_senha": False, "resultados": {}, "ignorar_dup": True}.items():
    st.session_state.setdefault(_k, _v)


# ---------------------------------------------------------------- armazenamento no dispositivo
def carregar_do_dispositivo():
    """Lê o localStorage uma vez por sessão. O componente devolve None até o navegador responder."""
    if st.session_state.get("_local_ok"):
        return
    raw = streamlit_js_eval(js_expressions=f"JSON.stringify({{v: localStorage.getItem('{LS_KEY}')}})",
                            key="ls_get")
    if raw is None:
        return
    st.session_state._local_ok = True
    try:
        dados = json.loads(json.loads(raw)["v"] or "{}")
    except (ValueError, TypeError, KeyError):
        dados = {}
    for k in CAMPOS_SALVOS + ["senha"]:
        if k in dados:
            st.session_state[k] = dados[k]


def salvar_no_dispositivo():
    if not st.session_state.get("_local_ok"):
        return  # ainda não carregou: não sobrescrever o que está salvo
    dados = {k: st.session_state.get(k) for k in CAMPOS_SALVOS}
    if st.session_state.lembrar_senha:
        dados["senha"] = st.session_state.senha
    js = json.dumps(dados, ensure_ascii=False)
    h = hashlib.md5(js.encode()).hexdigest()[:12]
    streamlit_js_eval(js_expressions=f"localStorage.setItem('{LS_KEY}', {json.dumps(js)}); 1", key=f"ls_set_{h}")


def limpar_dispositivo():
    for k in ["remetente", "senha", "nome_exib", "assunto", "corpo"]:
        st.session_state[k] = ""
    st.session_state.intervalo = 1.0
    st.session_state.lembrar_senha = False


# ---------------------------------------------------------------- utilidades
def variaveis(texto: str) -> set[str]:
    return {v.strip() for v in VAR_RE.findall(texto or "")}


def preencher(texto: str, linha: dict, escapar: bool) -> str:
    """Troca {{coluna}} pelo valor da linha. No HTML, escapa o valor."""
    def troca(m):
        valor = linha.get(m.group(1).strip(), "")
        valor = "" if valor is None or (isinstance(valor, float) and pd.isna(valor)) else str(valor)
        return html.escape(valor) if escapar else valor
    return VAR_RE.sub(troca, texto or "")


def html_para_texto(h: str) -> str:
    h = re.sub(r"(?is)<(script|style).*?</\1>", "", h)
    h = re.sub(r'(?is)<div[^>]*display\s*:\s*none.*?</div>', "", h)  # pré-visualização oculta
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</h\d>", "\n", h)
    h = html.unescape(re.sub(r"<[^>]+>", "", h))
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", h)).strip()


def ler_base(arquivo) -> pd.DataFrame:
    nome = arquivo.name.lower()
    if nome.endswith((".xlsx", ".xls")):
        df = pd.read_excel(arquivo, dtype=str)
    else:
        df = None
        for enc in ("utf-8-sig", "latin-1"):
            try:
                arquivo.seek(0)
                df = pd.read_csv(arquivo, dtype=str, sep=None, engine="python", encoding=enc)
                break
            except UnicodeDecodeError:
                continue
        if df is None:
            raise ValueError("Não consegui ler o CSV (codificação desconhecida).")
    df.columns = [str(c).strip() for c in df.columns]
    return df.fillna("")


def conectar(usuario: str, senha: str) -> smtplib.SMTP_SSL:
    smtp = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ssl.create_default_context(), timeout=30)
    smtp.login(usuario.strip(), senha.replace(" ", ""))
    return smtp


def montar(remetente, nome, para, assunto, corpo_html) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((nome, remetente)) if nome else remetente
    msg["To"] = para
    msg["Subject"] = assunto.replace("\r", " ").replace("\n", " ")
    msg.set_content(html_para_texto(corpo_html) or " ")
    msg.add_alternative(corpo_html, subtype="html")
    return msg


def previa(corpo_html: str, altura: int = 520):
    """Mostra o HTML num iframe data: (origem isolada, sem acesso à página do app)."""
    b64 = base64.b64encode(corpo_html.encode("utf-8")).decode()
    st.iframe(f"data:text/html;charset=utf-8;base64,{b64}", height=altura)


def digitar_lista() -> pd.DataFrame | None:
    """Tabela editável. Devolve só as linhas preenchidas, ou None se não houver nenhuma."""
    extras = st.text_input("Outras colunas, separadas por vírgula (opcional)", key="colunas_extras",
                           placeholder="curso, data", help="Cada coluna vira uma variável, como {{curso}}.")
    colunas = list(dict.fromkeys(["email", "nome"] + [c.strip() for c in extras.split(",") if c.strip()]))
    # a base da tabela só muda quando as colunas mudam ou a tabela volta a ser exibida
    if "tabela" not in st.session_state or st.session_state.get("_colunas") != colunas:
        anterior = st.session_state.get("lista_digitada", pd.DataFrame())
        base = anterior.reindex(columns=colunas, fill_value="").astype(str)
        if base.empty:  # começa com linhas em branco, prontas para digitar
            base = pd.DataFrame("", index=range(3), columns=colunas)
        st.session_state._base = base
        st.session_state._colunas = colunas
        st.session_state.pop("tabela", None)
    st.caption("Clique em uma célula para digitar. Use a última linha para adicionar outra pessoa; "
               "também dá para colar várias linhas copiadas de uma planilha.")
    editada = st.data_editor(st.session_state._base, num_rows="dynamic", width="stretch", hide_index=True,
                             key="tabela", column_config={c: st.column_config.TextColumn(c, default="") for c in colunas})
    editada = editada.fillna("").astype(str)
    st.session_state.lista_digitada = editada
    preenchidas = editada[editada.apply(lambda linha: any(v.strip() for v in linha), axis=1)]
    return preenchidas.reset_index(drop=True) if not preenchidas.empty else None


ETAPAS = ["1. Destinatários", "2. Criar com IA (opcional)", "3. Mensagem", "4. Enviar"]


def ir_para(etapa: int):
    st.session_state.etapa = ETAPAS[etapa]


def usar_exemplo():
    st.session_state.assunto = EXEMPLO_ASSUNTO
    st.session_state.corpo = EXEMPLO_HTML


# ---------------------------------------------------------------- barra lateral
with st.sidebar:
    carregar_do_dispositivo()
    st.subheader("Sua conta Gmail")
    remetente = st.text_input("E-mail", key="remetente", placeholder="voce@gmail.com").strip()
    senha = st.text_input("Senha de app", key="senha", type="password",
                          help="16 caracteres, gerada em myaccount.google.com/apppasswords. Não é a senha da conta.")
    if st.button("Testar conexão", width="stretch"):
        try:
            conectar(remetente, senha).quit()
            st.success("Login feito com sucesso.")
        except smtplib.SMTPAuthenticationError:
            st.error("Login recusado. Confira o e-mail e a senha de app (não use a senha normal da conta).")
        except Exception as e:
            st.error(f"Não foi possível conectar: {e}")
    with st.expander("Como criar a senha de app"):
        st.markdown(
            "1. Ative a **verificação em duas etapas** na sua Conta Google.\n"
            "2. Acesse [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords).\n"
            "3. Dê um nome (ex.: *Sender Email*) e copie os 16 caracteres.\n\n"
            "Contas Gmail gratuitas enviam até cerca de **500 e-mails por dia**."
        )
    with st.expander("Opções de envio"):
        nome_exib = st.text_input("Nome de exibição", key="nome_exib")
        intervalo = st.number_input("Intervalo entre envios (segundos)", 0.0, 60.0, step=0.5, key="intervalo")
        st.checkbox("Lembrar a senha", key="lembrar_senha",
                    help="A senha fica guardada no navegador deste computador. Não marque em computador compartilhado.")
        st.button("Limpar dados deste dispositivo", on_click=limpar_dispositivo, type="tertiary")
    st.caption("Sem cadastro e sem banco de dados. Suas configurações ficam neste navegador; "
               "a planilha e a senha não são armazenadas no servidor.")

# ---------------------------------------------------------------- cabeçalho
st.title("Sender Email")
st.caption("E-mails personalizados em massa pelo seu Gmail. Envie apenas para quem aceitou receber.")

aba_lista, aba_ia, aba_msg, aba_envio = st.tabs(ETAPAS, key="etapa", on_change="rerun")

# ---------------------------------------------------------------- 1. lista
with aba_lista:
    origem = st.radio("Como inserir os destinatários", ["Enviar planilha", "Digitar no app"],
                      horizontal=True, key="origem")
    if origem == "Enviar planilha":
        arq = st.file_uploader("Planilha de destinatários (CSV ou Excel)", type=["csv", "xlsx", "xls"])
        if arq:
            assinatura_arq = (arq.name, arq.size)
            if st.session_state.get("_arq") != assinatura_arq:
                try:
                    st.session_state.df = ler_base(arq)
                    st.session_state._arq = assinatura_arq
                    st.session_state.resultados = {}  # nova lista, painel novo
                except Exception as e:
                    st.error(f"Erro ao ler a planilha: {e}")
        else:
            st.session_state.pop("df", None)
            st.session_state.pop("_arq", None)
        df: pd.DataFrame | None = st.session_state.get("df")
    else:
        st.session_state.pop("_arq", None)
        df = digitar_lista()
    col_email = None
    if df is not None and not df.empty:
        cols = list(df.columns)
        palpite = next((i for i, c in enumerate(cols) if "mail" in c.lower()), 0)
        col_email = st.selectbox("Coluna com o e-mail", cols, index=palpite)
        emails = df[col_email].str.strip()
        validos = emails.str.match(EMAIL_RE)
        c1, c2 = st.columns(2)
        c1.metric("Linhas", len(df))
        c2.metric("E-mails inválidos", int((~validos).sum()))
        st.metric("E-mails repetidos", int(emails.str.lower().duplicated().sum()))
        st.caption("Variáveis disponíveis: " + ", ".join(f"`{{{{{c}}}}}`" for c in cols))
        if origem == "Enviar planilha":
            st.dataframe(df, width="stretch", height=300)
    elif origem == "Enviar planilha":
        st.info("Envie uma planilha com uma coluna de e-mail. As outras colunas viram variáveis, como `{{nome}}`.")
        st.download_button("Baixar planilha de exemplo (CSV)", EXEMPLO_CSV.encode("utf-8-sig"),
                           "exemplo_destinatarios.csv", "text/csv")
    st.button("Próximo: criar com IA", on_click=ir_para, args=(1,), type="primary",
              disabled=df is None or df.empty)

# ---------------------------------------------------------------- 2. IA
with aba_ia:
    st.caption("Preencha, copie o prompt (ícone no canto do quadro) e cole em qualquer IA. "
               "Depois cole o assunto e o HTML na etapa 3.")
    p = {}
    c1, c2 = st.columns(2)
    p["objetivo"] = c1.text_input("Objetivo do e-mail", PADROES_PROMPT["objetivo"])
    p["publico"] = c2.text_input("Público", PADROES_PROMPT["publico"])
    p["tom"] = c1.selectbox("Tom de voz", ["Acolhedor e direto", "Formal", "Descontraído", "Urgente, sem exageros",
                                           "Institucional"])
    p["assinatura"] = c2.text_input("Quem assina", PADROES_PROMPT["assinatura"])
    p["cta_texto"] = c1.text_input("Texto do botão", PADROES_PROMPT["cta_texto"])
    p["cta_link"] = c2.text_input("Link do botão", PADROES_PROMPT["cta_link"])
    p["detalhes"] = st.text_area("Detalhes importantes (datas, valores, regras…)", PADROES_PROMPT["detalhes"], height=80)

    colunas_var = list(df.columns) if df is not None and not df.empty else ["email", "nome", "curso", "data"]
    p["variaveis"] = ", ".join("{{" + c + "}}" for c in colunas_var)
    if df is None:
        st.caption("Sem destinatários: o prompt usa as variáveis da planilha de exemplo. "
                   "Insira os seus na etapa 1 para usar as colunas reais.")

    prompt = PROMPT_BASE
    for k, v in p.items():
        prompt = prompt.replace(f"[[{k}]]", v.strip() or "(não informado)")
    st.code(prompt, language="markdown", wrap_lines=True, height=260)

    with st.popover("Ver exemplo de resultado"):
        st.markdown("É assim que a IA deve responder ao prompt acima. Você pode usar este modelo como ponto de partida.")
        st.code(f"ASSUNTO: {EXEMPLO_ASSUNTO}\nHTML:\n{EXEMPLO_HTML}", language="html", wrap_lines=True)
        previa(preencher(EXEMPLO_HTML, {"nome": "Ana", "curso": "Curso de Python", "data": "10/11",
                                                 "email": "ana@exemplo.com"}, True), 460)
        st.button("Usar este exemplo na mensagem", on_click=usar_exemplo)
    st.button("Próximo: escrever a mensagem", on_click=ir_para, args=(2,), type="primary")

# ---------------------------------------------------------------- 3. mensagem
with aba_msg:
    editor, visual = st.columns(2, gap="large")
    with editor:
        assunto = st.text_input("Assunto", key="assunto", placeholder="Olá, {{nome}}")
        corpo = st.text_area("HTML da mensagem", key="corpo", height=420, placeholder="<p>Olá, {{nome}}!</p>",
                             help="Assunto e HTML ficam salvos automaticamente neste navegador.")
        if not corpo:
            st.button("Começar com o modelo de exemplo", on_click=usar_exemplo)
        faltando = set()
        if df is not None:
            faltando = (variaveis(assunto) | variaveis(corpo)) - set(df.columns)
            if faltando:
                st.warning("Variáveis sem coluna correspondente na lista: " + ", ".join(sorted(faltando)))
    with visual:
        if df is not None and not df.empty and corpo:
            i = st.number_input("Pré-visualizar linha", 1, len(df), 1) - 1
            linha = df.iloc[i].to_dict()
            st.markdown(f"**Para:** {linha.get(col_email, '')}  \n**Assunto:** {preencher(assunto, linha, False)}")
            previa(preencher(corpo, linha, True), 420)
        elif corpo:
            previa(corpo, 500)
        else:
            st.caption("A pré-visualização aparece aqui.")
    st.button("Próximo: revisar e enviar", on_click=ir_para, args=(3,), type="primary",
              disabled=not (assunto and corpo) or bool(faltando))


# ---------------------------------------------------------------- 4. envio
def pendentes(so_erros: bool = False) -> list[tuple[int, dict]]:
    """Linhas ainda não enviadas. Pula e-mails repetidos se a opção estiver marcada."""
    res, vistos, fila = st.session_state.resultados, set(), []
    enviados = Counter(r["email"].lower() for r in res.values() if r["status"] == "Enviado")
    for i, linha in enumerate(df.to_dict("records")):
        email = str(linha.get(col_email, "")).strip().lower()
        if st.session_state.ignorar_dup and email in vistos:
            continue
        vistos.add(email)
        if enviados[email]:  # já recebeu, mesmo que a linha tenha mudado de lugar
            enviados[email] -= 1
            continue
        reg = res.get((i + 2, email))
        if so_erros and not (reg and reg["status"] == "Erro"):
            continue
        fila.append((i, linha))
    return fila


def disparar(linhas: list[tuple[int, dict]]):
    try:
        smtp = conectar(remetente, senha)
    except Exception as e:
        st.error(f"Falha no login: {e}")
        return
    st.warning("Enviando… não feche nem clique em nada nesta página até terminar.")
    prog, total = st.progress(0.0), len(linhas)
    for n, (idx, linha) in enumerate(linhas, 1):
        para = str(linha.get(col_email, "")).strip()
        reg = {"linha_planilha": idx + 2, "email": para, "status": "Erro", "detalhe": "",
               "horario": datetime.now().strftime("%d/%m/%Y %H:%M:%S")}
        if not EMAIL_RE.match(para):
            reg["detalhe"] = "Endereço inválido"
        else:
            try:
                msg = montar(remetente, nome_exib, para, preencher(assunto, linha, False), preencher(corpo, linha, True))
                try:
                    smtp.send_message(msg)
                except smtplib.SMTPServerDisconnected:
                    smtp = conectar(remetente, senha)
                    smtp.send_message(msg)
                reg.update(status="Enviado")
            except smtplib.SMTPRecipientsRefused:
                reg["detalhe"] = "Destinatário recusado pelo servidor"
            except Exception as e:
                reg["detalhe"] = f"{type(e).__name__}: {e}"
        st.session_state.resultados[(idx + 2, para.lower())] = reg
        prog.progress(n / total, text=f"{n}/{total} · {para}")
        if "5.4.5" in reg["detalhe"]:  # limite diário do Gmail
            st.error("Limite diário de envio do Gmail atingido. O restante ficou pendente; tente amanhã.")
            break
        if intervalo and n < total:
            time.sleep(intervalo)
    try:
        smtp.quit()
    except Exception:
        pass


with aba_envio:
    pronto = all([remetente, senha, assunto, corpo]) and df is not None and not df.empty and not faltando
    if not pronto:
        pendencias = []
        if not (remetente and senha):
            pendencias.append("Preencha o e-mail e a senha de app na barra lateral (no celular, botão » no topo).")
        if df is None or df.empty:
            pendencias.append("Insira os destinatários na etapa 1.")
        if not (assunto and corpo):
            pendencias.append("Escreva o assunto e o HTML na etapa 3.")
        if faltando:
            pendencias.append("Corrija na etapa 3 as variáveis sem coluna na lista.")
        st.info("Falta para liberar o envio:\n\n" + "\n".join(f"- {p}" for p in pendencias))
    else:
        st.checkbox("Ignorar e-mails repetidos (envia só uma vez para cada endereço)", key="ignorar_dup")
        fila = pendentes()
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Enviar teste para mim", width="stretch"):
                linha = df.iloc[0].to_dict()
                try:
                    s = conectar(remetente, senha)
                    s.send_message(montar(remetente, nome_exib, remetente,
                                          "[TESTE] " + preencher(assunto, linha, False), preencher(corpo, linha, True)))
                    s.quit()
                    st.success(f"Teste enviado para {remetente} com os dados do primeiro destinatário da lista.")
                except Exception as e:
                    st.error(f"Falha no teste: {e}")
        with c2:
            if fila:
                ok = st.checkbox(f"Confirmo o envio para {len(fila)} destinatário(s) pendente(s)")
                if st.button("Disparar", type="primary", disabled=not ok, width="stretch"):
                    disparar(fila)
                    st.rerun()
            else:
                st.success("Todos os destinatários desta lista já receberam.")

    # painel
    res = st.session_state.resultados
    if res:
        st.divider()
        st.subheader("Painel")
        tab = pd.DataFrame(res.values()).sort_values("linha_planilha")
        enviados, erros = (tab.status == "Enviado").sum(), (tab.status == "Erro").sum()
        m1, m2 = st.columns(2)
        m1.metric("Processados", len(tab))
        m2.metric("Enviados", int(enviados))
        st.metric("Com erro", int(erros))
        filtro = st.radio("Mostrar", ["Todos", "Enviados", "Erros"], horizontal=True)
        vis = tab if filtro == "Todos" else tab[tab.status == ("Enviado" if filtro == "Enviados" else "Erro")]
        st.dataframe(vis, width="stretch", hide_index=True)
        b1, b2 = st.columns(2)
        b1.download_button("Baixar relatório (CSV)", tab.to_csv(index=False).encode("utf-8-sig"),
                           f"relatorio_envio_{datetime.now():%Y%m%d_%H%M}.csv", "text/csv", width="stretch")
        # sem erros para reenviar, "Limpar painel" faz par com o download
        area_limpar = b2
        if erros and pronto:
            area_limpar = st
            if b2.button("Reenviar só os erros", width="stretch"):
                disparar(pendentes(so_erros=True))
                st.rerun()
        if area_limpar.button("Limpar painel", width="stretch"):
            st.session_state.resultados = {}
            st.rerun()

# ---------------------------------------------------------------- rodapé
st.divider()
links = [("LinkedIn", LINKEDIN), ("GitHub", GITHUB), ("Colabore no projeto", REPOSITORIO)]
partes = [f"Desenvolvido por: {AUTOR}" + (f", {SOBRE_AUTOR}" if SOBRE_AUTOR else "")] if AUTOR else []
partes += [f"[{nome}]({url})" for nome, url in links if url]
if partes:
    st.caption(" · ".join(partes))

salvar_no_dispositivo()
