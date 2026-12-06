"""Servidor de monitoramento de temperaturas (Flask + SQLite) com alertas push (ntfy)."""
import csv
import hmac
import io
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime

import requests
from flask import Flask, Response, g, jsonify, redirect, render_template, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE_DIR, "temperaturas.db"))
API_KEY = os.environ.get("API_KEY", "troque-esta-chave")   # igual ao config.h
OFFLINE_APOS = int(os.environ.get("OFFLINE_APOS", 60))     # segundos sem dados => offline
PORTA = int(os.environ.get("PORTA", 5000))

# --- Notificações (ntfy) ---
NTFY_URL = os.environ.get("NTFY_URL", "https://ntfy.sh").rstrip("/")
NTFY_TOPICO = os.environ.get("NTFY_TOPICO", "")            # vazio => push desativado

# --- Opcionais ---
DASH_SENHA = os.environ.get("DASH_SENHA", "")              # se definida, protege a dashboard
RETENCAO_DIAS = int(os.environ.get("RETENCAO_DIAS", 30))   # apaga leituras mais antigas

app = Flask(__name__)


# ---------- Banco de dados ----------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, timeout=10)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS dispositivos (
                id   TEXT PRIMARY KEY,
                nome TEXT
            );
            CREATE TABLE IF NOT EXISTS leituras (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                dispositivo TEXT    NOT NULL,
                temperatura REAL    NOT NULL,
                ts          INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_disp_ts
                ON leituras (dispositivo, ts);

            CREATE TABLE IF NOT EXISTS alertas (
                dispositivo        TEXT PRIMARY KEY,
                minimo             REAL,
                maximo             REAL,
                histerese          REAL    NOT NULL DEFAULT 1.0,
                cooldown           INTEGER NOT NULL DEFAULT 600,
                ativo              INTEGER NOT NULL DEFAULT 1,
                estado             TEXT    NOT NULL DEFAULT 'normal',
                ultimo_envio       INTEGER NOT NULL DEFAULT 0,
                offline_notificado INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS eventos (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                dispositivo TEXT    NOT NULL,
                tipo        TEXT    NOT NULL,
                temperatura REAL,
                ts          INTEGER NOT NULL
            );
        """)
        # dispositivos que já existiam passam a ter uma linha de alertas
        conn.execute("INSERT OR IGNORE INTO alertas (dispositivo) "
                     "SELECT id FROM dispositivos")
        conn.commit()


init_db()   # roda também ao usar gunicorn


# ---------- Autenticação opcional da dashboard ----------
@app.before_request
def exigir_senha():
    if not DASH_SENHA:
        return None
    if request.path == "/api/leituras" and request.method == "POST":
        return None                      # o ESP32 usa X-API-Key
    auth = request.authorization
    if auth and hmac.compare_digest((auth.password or "").encode(), DASH_SENHA.encode()):
        return None
    return Response("Autenticação necessária", 401,
                    {"WWW-Authenticate": 'Basic realm="Monitor de Temperatura"'})


# ---------- Notificações ----------
def _enviar_push_sync(titulo, mensagem, prioridade=3, tags=None):
    """Envia via ntfy (publicação em JSON, aceita acentos/emoji). Retorna True/False."""
    if not NTFY_TOPICO:
        print(f"[push desativado] {titulo}: {mensagem}")
        return False
    try:
        r = requests.post(
            NTFY_URL,
            json={"topic": NTFY_TOPICO, "title": titulo, "message": mensagem,
                  "priority": prioridade, "tags": tags or []},
            timeout=5,
        )
        return r.ok
    except requests.RequestException as e:
        print(f"[push] falha ao enviar: {e}")
        return False


def enviar_push(titulo, mensagem, prioridade=3, tags=None):
    """Envia em segundo plano para não atrasar a resposta ao ESP32."""
    threading.Thread(target=_enviar_push_sync,
                     args=(titulo, mensagem, prioridade, tags), daemon=True).start()


def avaliar_alertas(db, disp_id, nome, temp, agora):
    r = db.execute("SELECT * FROM alertas WHERE dispositivo = ?", (disp_id,)).fetchone()
    if r is None or not r["ativo"]:
        return
    mn, mx, h, estado = r["minimo"], r["maximo"], r["histerese"], r["estado"]

    if mx is not None and temp > mx:
        novo = "alto"
    elif mn is not None and temp < mn:
        novo = "baixo"
    elif estado == "alto" and mx is not None and temp > mx - h:
        novo = "alto"            # ainda dentro da histerese: continua em alarme
    elif estado == "baixo" and mn is not None and temp < mn + h:
        novo = "baixo"
    else:
        novo = "normal"

    if novo == estado:
        return

    db.execute("UPDATE alertas SET estado = ? WHERE dispositivo = ?", (novo, disp_id))
    db.execute("INSERT INTO eventos (dispositivo, tipo, temperatura, ts) VALUES (?, ?, ?, ?)",
               (disp_id, novo, temp, agora))

    if novo == "normal":
        enviar_push(f"✅ {nome}", f"Voltou ao normal: {temp:.1f} °C", 3, ["white_check_mark"])
    elif agora - r["ultimo_envio"] >= r["cooldown"]:
        if novo == "alto":
            msg = f"{temp:.1f} °C — acima do máximo ({mx:g} °C)"
        else:
            msg = f"{temp:.1f} °C — abaixo do mínimo ({mn:g} °C)"
        enviar_push(f"🌡️ {nome}", msg, 5, ["rotating_light"])
        db.execute("UPDATE alertas SET ultimo_envio = ? WHERE dispositivo = ?",
                   (agora, disp_id))


# ---------- Monitor em segundo plano (offline + retenção) ----------
def monitor():
    ultima_limpeza = 0
    while True:
        try:
            agora = int(time.time())
            with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn:
                conn.row_factory = sqlite3.Row
                linhas = conn.execute("""
                    SELECT d.id, d.nome, a.offline_notificado AS notif, MAX(l.ts) AS ts
                    FROM dispositivos d
                    JOIN alertas a ON a.dispositivo = d.id
                    LEFT JOIN leituras l ON l.dispositivo = d.id
                    GROUP BY d.id
                """).fetchall()
                for r in linhas:
                    if r["ts"] is None:
                        continue
                    offline = (agora - r["ts"]) > OFFLINE_APOS
                    if offline and not r["notif"]:
                        enviar_push(f"📡 {r['nome']}", "Sensor parou de enviar dados.",
                                    4, ["warning"])
                        conn.execute("UPDATE alertas SET offline_notificado = 1 "
                                     "WHERE dispositivo = ?", (r["id"],))
                        conn.execute("INSERT INTO eventos (dispositivo, tipo, temperatura, ts) "
                                     "VALUES (?, 'offline', NULL, ?)", (r["id"], agora))
                    elif not offline and r["notif"]:
                        enviar_push(f"📶 {r['nome']}", "Sensor voltou a enviar dados.",
                                    3, ["white_check_mark"])
                        conn.execute("UPDATE alertas SET offline_notificado = 0 "
                                     "WHERE dispositivo = ?", (r["id"],))
                        conn.execute("INSERT INTO eventos (dispositivo, tipo, temperatura, ts) "
                                     "VALUES (?, 'online', NULL, ?)", (r["id"], agora))

                if agora - ultima_limpeza > 3600:
                    corte = agora - RETENCAO_DIAS * 86400
                    conn.execute("DELETE FROM leituras WHERE ts < ?", (corte,))
                    conn.execute("DELETE FROM eventos WHERE ts < ?", (corte,))
                    ultima_limpeza = agora
                conn.commit()
        except Exception as e:           # o monitor nunca pode morrer
            print(f"[monitor] erro: {e}")
        time.sleep(30)


_monitor_iniciado = False


def iniciar_monitor():
    global _monitor_iniciado
    if not _monitor_iniciado:
        _monitor_iniciado = True
        threading.Thread(target=monitor, daemon=True).start()


iniciar_monitor()


# ---------- API ----------
@app.post("/api/leituras")
def receber_leitura():
    if request.headers.get("X-API-Key") != API_KEY:
        return jsonify(ok=False, erro="não autorizado"), 401

    dados = request.get_json(silent=True) or {}
    disp_id = str(dados.get("id", "")).strip()
    nome = str(dados.get("nome", disp_id)).strip() or disp_id

    try:
        temperatura = float(dados.get("temperatura"))
    except (TypeError, ValueError):
        return jsonify(ok=False, erro="temperatura inválida"), 400

    if not disp_id or not (-55 <= temperatura <= 125):
        return jsonify(ok=False, erro="dados inválidos"), 400

    agora = int(time.time())
    db = get_db()
    db.execute(
        "INSERT INTO dispositivos (id, nome) VALUES (?, ?) "
        "ON CONFLICT(id) DO UPDATE SET nome = excluded.nome",
        (disp_id, nome),
    )
    db.execute("INSERT OR IGNORE INTO alertas (dispositivo) VALUES (?)", (disp_id,))
    db.execute(
        "INSERT INTO leituras (dispositivo, temperatura, ts) VALUES (?, ?, ?)",
        (disp_id, temperatura, agora),
    )
    try:
        avaliar_alertas(db, disp_id, nome, temperatura, agora)
    except Exception as e:               # falha no alerta não pode rejeitar a leitura
        print(f"[alertas] erro: {e}")
    db.commit()
    return jsonify(ok=True), 201


@app.get("/api/dispositivos")
def listar_dispositivos():
    agora = int(time.time())
    linhas = get_db().execute("""
        SELECT d.id, d.nome, l.temperatura, MAX(l.ts) AS ts,
               a.minimo, a.maximo, a.histerese, a.cooldown, a.ativo, a.estado
        FROM dispositivos d
        LEFT JOIN leituras l ON l.dispositivo = d.id
        LEFT JOIN alertas  a ON a.dispositivo = d.id
        GROUP BY d.id
        ORDER BY d.nome
    """).fetchall()

    resultado = []
    for r in linhas:
        ts = r["ts"]
        resultado.append({
            "id": r["id"],
            "nome": r["nome"],
            "temperatura": r["temperatura"],
            "ultima_leitura": ts,
            "online": ts is not None and (agora - ts) <= OFFLINE_APOS,
            "alerta": {
                "minimo": r["minimo"],
                "maximo": r["maximo"],
                "histerese": r["histerese"] if r["histerese"] is not None else 1.0,
                "cooldown": r["cooldown"] if r["cooldown"] is not None else 600,
                "ativo": bool(r["ativo"]) if r["ativo"] is not None else True,
                "estado": r["estado"] or "normal",
            },
        })
    return jsonify(resultado)


def _horas_arg(padrao=24):
    horas = request.args.get("horas", default=padrao, type=float)
    return min(max(horas, 0.01), 24 * 365)


@app.get("/api/dispositivos/<disp_id>/historico")
def historico(disp_id):
    horas = _horas_arg()
    desde = int(time.time() - horas * 3600)
    bucket = max(1, int(horas * 3600 / 400))      # ~400 pontos no gráfico
    db = get_db()
    linhas = db.execute(
        "SELECT (ts / ?) * ? AS t, AVG(temperatura) AS m FROM leituras "
        "WHERE dispositivo = ? AND ts >= ? GROUP BY t ORDER BY t",
        (bucket, bucket, disp_id, desde),
    ).fetchall()
    est = db.execute(
        "SELECT MIN(temperatura) AS mn, MAX(temperatura) AS mx, AVG(temperatura) AS md "
        "FROM leituras WHERE dispositivo = ? AND ts >= ?", (disp_id, desde),
    ).fetchone()
    return jsonify({
        "pontos": [{"ts": r["t"], "temperatura": round(r["m"], 2)} for r in linhas],
        "min": est["mn"], "max": est["mx"], "media": est["md"],
    })


@app.get("/api/dispositivos/<disp_id>/exportar.csv")
def exportar_csv(disp_id):
    horas = _horas_arg()
    desde = int(time.time() - horas * 3600)
    linhas = get_db().execute(
        "SELECT ts, temperatura FROM leituras WHERE dispositivo = ? AND ts >= ? ORDER BY ts",
        (disp_id, desde),
    ).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["data_hora", "temperatura_c"])
    for r in linhas:
        w.writerow([datetime.fromtimestamp(r["ts"]).strftime("%Y-%m-%d %H:%M:%S"),
                    str(r["temperatura"]).replace(".", ",")])
    nome_arq = re.sub(r"[^\w.-]", "_", disp_id)
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{nome_arq}.csv"'})


@app.put("/api/alertas/<disp_id>")
def salvar_alerta(disp_id):
    dados = request.get_json(silent=True) or {}

    def num(chave, padrao=None):
        v = dados.get(chave)
        if v is None or v == "":
            return padrao
        return float(v)

    try:
        minimo, maximo = num("minimo"), num("maximo")
        histerese = num("histerese", 1.0)
        cooldown = int(num("cooldown", 600))
    except (TypeError, ValueError):
        return jsonify(ok=False, erro="valores inválidos"), 400

    if minimo is not None and maximo is not None and minimo >= maximo:
        return jsonify(ok=False, erro="o mínimo deve ser menor que o máximo"), 400
    if histerese < 0 or cooldown < 0:
        return jsonify(ok=False, erro="histerese e intervalo não podem ser negativos"), 400

    db = get_db()
    if not db.execute("SELECT 1 FROM dispositivos WHERE id = ?", (disp_id,)).fetchone():
        return jsonify(ok=False, erro="dispositivo não encontrado"), 404
    db.execute("INSERT OR IGNORE INTO alertas (dispositivo) VALUES (?)", (disp_id,))
    db.execute(
        "UPDATE alertas SET minimo=?, maximo=?, histerese=?, cooldown=?, ativo=?, "
        "estado='normal' WHERE dispositivo=?",
        (minimo, maximo, histerese, cooldown, 1 if dados.get("ativo", True) else 0, disp_id),
    )
    db.commit()
    return jsonify(ok=True)


@app.post("/api/alertas/teste")
def testar_notificacao():
    ok = _enviar_push_sync("🔔 Teste", "Notificação de teste do Monitor de Temperatura.",
                           3, ["bell"])
    return jsonify(ok=ok, configurado=bool(NTFY_TOPICO))


@app.get("/api/eventos")
def listar_eventos():
    limite = min(max(request.args.get("limite", default=30, type=int), 1), 200)
    linhas = get_db().execute("""
        SELECT e.ts, e.tipo, e.temperatura, e.dispositivo, d.nome
        FROM eventos e LEFT JOIN dispositivos d ON d.id = e.dispositivo
        ORDER BY e.id DESC LIMIT ?
    """, (limite,)).fetchall()
    return jsonify([{"ts": r["ts"], "tipo": r["tipo"], "temperatura": r["temperatura"],
                     "id": r["dispositivo"], "nome": r["nome"] or r["dispositivo"]}
                    for r in linhas])


# ---------- Histórico multi-equipamento (painel) ----------
MAX_PONTOS = 2000                       # pontos por série (minuto/hora são ampliados se passar)
_BASE_UNIDADE = {"minuto": 60, "hora": 3600, "dia": 86400, "mes": 2678400}
_EXPR_DIA = ("CAST(strftime('%s', strftime('%Y-%m-%d', ts, 'unixepoch', 'localtime'), "
             "'utc') AS INTEGER)")
_EXPR_MES = ("CAST(strftime('%s', strftime('%Y-%m-01', ts, 'unixepoch', 'localtime'), "
             "'utc') AS INTEGER)")


def _unidade_auto(segundos):
    if segundos <= 24 * 3600:
        return "minuto"
    if segundos <= 10 * 86400:
        return "hora"
    if segundos <= 120 * 86400:
        return "dia"
    return "mes"


def _consulta_historico():
    """Lê os parâmetros (ids, de, ate, unidade) e devolve {id: [(t, med, min, max)]}."""
    ids = [i for i in request.args.get("ids", "").split(",") if i][:12]
    agora = int(time.time())
    ate = request.args.get("ate", default=agora, type=int)
    de = request.args.get("de", default=ate - 86400, type=int)
    if de >= ate:
        de = ate - 60
    unidade = request.args.get("unidade", "auto")
    if unidade not in _BASE_UNIDADE:
        unidade = _unidade_auto(ate - de)

    base = _BASE_UNIDADE[unidade]
    params = []
    if unidade in ("minuto", "hora"):
        mult = max(1, -(-((ate - de) // base) // MAX_PONTOS))     # teto da divisão
        bucket = base * mult
        expr = "(ts / ?) * ?"
        params += [bucket, bucket]
    else:
        bucket = base
        expr = _EXPR_DIA if unidade == "dia" else _EXPR_MES

    series = {i: [] for i in ids}
    if ids:
        marcas = ",".join("?" * len(ids))
        linhas = get_db().execute(
            f"SELECT dispositivo AS d, {expr} AS t, AVG(temperatura) AS m, "
            f"MIN(temperatura) AS mn, MAX(temperatura) AS mx FROM leituras "
            f"WHERE dispositivo IN ({marcas}) AND ts >= ? AND ts <= ? "
            f"GROUP BY d, t ORDER BY d, t",
            params + ids + [de, ate],
        ).fetchall()
        for r in linhas:
            series[r["d"]].append((r["t"], round(r["m"], 2), round(r["mn"], 2),
                                   round(r["mx"], 2)))
    return series, unidade, bucket, de, ate


@app.get("/api/historico")
def api_historico():
    series, unidade, bucket, de, ate = _consulta_historico()
    nomes = {r["id"]: r["nome"] for r in get_db().execute("SELECT id, nome FROM dispositivos")}
    return jsonify({
        "unidade": unidade, "bucket": bucket, "de": de, "ate": ate,
        "series": {i: {"nome": nomes.get(i, i), "pontos": p} for i, p in series.items()},
    })


@app.get("/api/historico.csv")
def api_historico_csv():
    series, unidade, _bucket, _de, _ate = _consulta_historico()
    nomes = {r["id"]: r["nome"] for r in get_db().execute("SELECT id, nome FROM dispositivos")}
    fmt = {"minuto": "%Y-%m-%d %H:%M", "hora": "%Y-%m-%d %H:00",
           "dia": "%Y-%m-%d", "mes": "%Y-%m"}[unidade]
    virgula = lambda v: str(v).replace(".", ",")
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["data_hora", "equipamento", "media_c", "minimo_c", "maximo_c"])
    for disp, pontos in series.items():
        for t, m, mn, mx in pontos:
            w.writerow([datetime.fromtimestamp(t).strftime(fmt), nomes.get(disp, disp),
                        virgula(m), virgula(mn), virgula(mx)])
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition":
                             f'attachment; filename="historico_{unidade}.csv"'})


@app.get("/api/intervalo")
def api_intervalo():
    r = get_db().execute("SELECT MIN(ts) AS mn, MAX(ts) AS mx FROM leituras").fetchone()
    return jsonify(min=r["mn"], max=r["mx"], agora=int(time.time()))


# ---------- Páginas ----------
@app.get("/")
def index():
    return render_template("painel.html")


@app.get("/painel")
def painel():
    return redirect("/#hist")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORTA)
