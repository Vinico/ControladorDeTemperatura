#!/usr/bin/env bash
# Cria o ambiente virtual (na 1ª vez), instala dependências e inicia o servidor.
cd "$(dirname "$0")"
[ -d venv ] || python3 -m venv venv
source venv/bin/activate
pip install -q -r requirements.txt
echo "Servidor em http://localhost:5000"
python app.py
