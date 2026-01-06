import os
import json
import hashlib
import mysql.connector
from flask import Flask, request, send_file, jsonify, send_from_directory
from werkzeug.utils import secure_filename

app = Flask(__name__)

# Configurações
UPLOAD_FOLDER = 'storage'
DOLLY_FOLDER = 'dolly_files'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(DOLLY_FOLDER, exist_ok=True)

# --- CONFIGURAÇÃO DO TIDB ---
# Preencha com os dados do seu painel TiDB Cloud
DB_CONFIG = {
    'host': 'gateway01.us-west-2.prod.aws.tidbcloud.com', # Exemplo: troque pelo seu host
    'port': 4000,
    'user': '3jZGJoZm7yRDfbG.root',
    'password': 'zRbX8aXBISsk5Pft',
    'database': 'test'
}

def get_db_connection():
    """Conecta ao banco de dados TiDB."""
    try:
        return mysql.connector.connect(**DB_CONFIG)
    except mysql.connector.Error as err:
        print(f"Erro de conexão com TiDB: {err}")
        return None

def init_db():
    """Cria a tabela de metadados no TiDB se não existir."""
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS arquivos_dolly (
                hash VARCHAR(64) PRIMARY KEY,
                filename VARCHAR(255),
                size_bytes BIGINT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
        cursor.close()
        conn.close()
        print("Banco de dados TiDB conectado e inicializado!")

def calculate_sha256(file_path):
    """Gera um hash único para o arquivo para garantir integridade."""
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()

@app.route('/')
def index():
    return send_file('index.html')

@app.route('/criar_dolly', methods=['POST'])
def create_dolly():
    """
    1. Recebe o arquivo real.
    2. Salva no servidor.
    3. Cria o arquivo de metadados .dolly.
    4. Retorna o arquivo .dolly para o usuário.
    """
    if 'file' not in request.files:
        return jsonify({"error": "Nenhum arquivo enviado"}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "Nome de arquivo inválido"}), 400

    filename = secure_filename(file.filename)
    file_path = os.path.join(UPLOAD_FOLDER, filename)
    
    # Salva o arquivo original
    file.save(file_path)
    
    # Calcula metadados
    file_hash = calculate_sha256(file_path)
    file_size = os.path.getsize(file_path)

    # Salva o registro no TiDB
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        # INSERT IGNORE evita erro se o arquivo já foi cadastrado antes
        sql = "INSERT IGNORE INTO arquivos_dolly (hash, filename, size_bytes) VALUES (%s, %s, %s)"
        cursor.execute(sql, (file_hash, filename, file_size))
        conn.commit()
        cursor.close()
        conn.close()
    
    # Cria a estrutura do .dolly
    dolly_data = {
        "protocol": "dolly-v1",
        "original_name": filename,
        "size": file_size,
        "hash": file_hash,
        # Em um sistema P2P real, aqui iriam os IPs dos peers.
        # Neste exemplo centralizado, usamos a rota de download do nosso servidor.
        "download_endpoint": f"/baixar_conteudo/{filename}" 
    }
    
    # Salva o arquivo .dolly
    dolly_filename = f"{filename}.dolly"
    dolly_path = os.path.join(DOLLY_FOLDER, dolly_filename)
    
    with open(dolly_path, 'w') as f:
        json.dump(dolly_data, f, indent=4)
        
    return send_file(dolly_path, as_attachment=True)

@app.route('/ler_dolly', methods=['POST'])
def read_dolly():
    """
    Recebe um arquivo .dolly, lê onde está o arquivo real e inicia o download.
    """
    if 'dolly_file' not in request.files:
        return jsonify({"error": "Envie um arquivo .dolly"}), 400
        
    dolly_file = request.files['dolly_file']
    
    try:
        # Lê o conteúdo do JSON do arquivo .dolly enviado
        metadata = json.load(dolly_file)
        
        if metadata.get("protocol") != "dolly-v1":
            return jsonify({"error": "Arquivo .dolly inválido ou versão antiga"}), 400
            
        # Redireciona para a rota de download real
        # Nota: Na prática, o frontend usaria essa URL para baixar
        return jsonify({
            "message": "Arquivo localizado!",
            "file_info": metadata,
            "download_url": metadata['download_endpoint']
        })
        
    except Exception as e:
        return jsonify({"error": f"Erro ao processar .dolly: {str(e)}"}), 500

@app.route('/baixar_conteudo/<filename>')
def download_content(filename):
    """Rota que entrega o arquivo real (binário)."""
    return send_from_directory(UPLOAD_FOLDER, filename, as_attachment=True)

# Garante que o banco inicia mesmo usando Gunicorn (Render)
init_db()

if __name__ == '__main__':
    app.run(debug=True, port=5000)
