GEAGRESTE GESTÃO ONLINE — Render + Neon

1. Suba esta pasta inteira para um repositório GitHub.
2. No Render, crie um Web Service conectado ao repositório.
3. Build Command: pip install -r requirements.txt
4. Start Command: gunicorn app:app
5. Configure as variáveis:
   DATABASE_URL = URL de conexão do Neon (preferir o endpoint pooled / -pooler)
   SECRET_KEY = string aleatória longa
   APP_USERNAME = usuário de acesso
   APP_PASSWORD = senha forte
6. Deploy. Verifique /healthz (deve retornar status ok e database connected).

O primeiro boot cria a tabela geoagreste_app_state e insere o seed.json uma única vez.
Os lançamentos financeiros da planilha/base fornecida foram incluídos no seed.
Depois disso, os dados do banco são a fonte oficial. Não apague a tabela geoagreste_app_state.
O frontend usa a API /api/state para carregar e salvar os registros no Neon.

Importante: configure as quatro variáveis de ambiente antes de disponibilizar a URL.
