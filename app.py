# app.py
import sqlite3
import os 
import webbrowser 
import threading
import sys 
import time
from datetime import datetime
from datetime import timedelta 
import pytz 
from io import BytesIO

# Importações do Flask
from flask import (
    Flask, 
    render_template, 
    request, 
    redirect, 
    url_for, 
    g, 
    session, 
    flash, 
    send_file # CORREÇÃO: Importado para servir o BLOB da logo
)

# Importações de Segurança
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps 

# --- Configuração do Flask e do Banco de Dados ---
# Determina o caminho base (seja rodando o script ou o .exe)
if getattr(sys, 'frozen', False):
    template_folder = os.path.join(sys._MEIPASS, 'templates')
    static_folder = os.path.join(sys._MEIPASS, 'static')
    app = Flask(__name__, template_folder=template_folder, static_folder=static_folder)
else:
    app = Flask(__name__)
                
# Configuração
app.config['SECRET_KEY'] = 'uma_chave_secreta_muito_forte_e_aleatoria' 
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(minutes=30)
app.config['SESSION_PERMANENT'] = True

# Definição de Caminhos
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# Caminho COMPLETO para o arquivo do banco de dados
DATABASE = os.path.join(BASE_DIR, 'estoque.db')

# Variável usada nas funções de BLOB (para manter a compatibilidade)
DB_NOME = os.path.join(BASE_DIR, 'estoque.db') 

# Função para conectar ao banco de dados (reutilizável)
def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE) 
        db.row_factory = sqlite3.Row 
    return db

# Função para criar a tabela de logo (configuracao)
def criar_tabela_logo():
    conn = sqlite3.connect(DATABASE) 
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS configuracao (
            id INTEGER PRIMARY KEY,
            logo BLOB  
        );
    """)

    conn.commit()
    conn.close()
    print("Tabela 'configuracao' verificada/criada.")


# --- Funções de Inicialização do Banco ---

def init_db():
    """Inicializa o banco de dados dentro do contexto do app."""
    with app.app_context():
        db = get_db()
        
        # Cria tabela de configuração/logo
        db.execute("""
            CREATE TABLE IF NOT EXISTS configuracao (
                id INTEGER PRIMARY KEY,
                logo BLOB  
            );
        """)
        
        # Verifica se as tabelas do schema existem
        schema_path = os.path.join(BASE_DIR, 'schema.sql')
        if os.path.exists(schema_path):
            try:
                with open(schema_path, mode='r') as f:
                    db.cursor().executescript(f.read())
                db.commit()
                print("INFO: Tabelas do schema verificadas/criadas.")
            except sqlite3.Error as e:
                print(f"ERRO SQLITE no schema: {e}")
        
        # Chama a atualização de colunas se necessário
        atualizar_banco_adicionar_categoria()

def atualizar_banco_adicionar_categoria():
    db = get_db()
    try:
        db.execute("ALTER TABLE produtos ADD COLUMN categoria TEXT DEFAULT 'GERAL'")
        db.commit()
    except sqlite3.OperationalError:
        pass # Coluna já existe

def atualizar_banco_validade():
    db = get_db()
    try:
        # Adiciona a coluna validade se ela não existir
        db.execute("ALTER TABLE produtos ADD COLUMN validade TEXT")
        db.commit()
    except sqlite3.OperationalError:
        pass # Coluna já existe   

def registrar_movimentacao(produto_id, tipo, qtd):
    db = get_db()
    # Removido o campo 'data', pois o schema usa 'data_hora' com DEFAULT
    db.execute("""
        INSERT INTO movimentacoes (produto_id, tipo_mov, quantidade, usuario_id)
        VALUES (?, ?, ?, ?)
    """, (produto_id, tipo, qtd, session.get('user_id')))
    db.commit()


# Função que é executada automaticamente ao fechar a aplicação Flask
@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

# --- Funções de Manipulação da Logo (BLOB) ---

def converter_para_binario(caminho_arquivo):
    """Converte um arquivo para array de bytes."""
    with open(caminho_arquivo, 'rb') as arquivo:
        return arquivo.read()

def salvar_logo(caminho_imagem):
    """Insere ou atualiza a logo no banco de dados."""
    if not os.path.exists(caminho_imagem):
        print(f"Erro: Arquivo não encontrado em {caminho_imagem}")
        return

    dados_logo = converter_para_binario(caminho_imagem)
    conn = sqlite3.connect(DATABASE) 
    cursor = conn.cursor()

    cursor.execute("UPDATE configuracao SET logo = ? WHERE id = 1", (dados_logo,))
    
    if cursor.rowcount == 0:
        cursor.execute("INSERT INTO configuracao (id, logo) VALUES (1, ?)", (dados_logo,))

    conn.commit()
    conn.close()
    print(f"Logo '{caminho_imagem}' salva/atualizada com sucesso.")

def buscar_logo_blob():
    """Busca o BLOB da logo usando a conexão gerenciada pelo Flask."""
    try:
        db = get_db()
        cursor = db.execute("SELECT logo FROM configuracao WHERE id = 1")
        row = cursor.fetchone()
        return row['logo'] if row and row['logo'] else None
    except sqlite3.Error:
        return None
    
@app.route('/logo_dinamica')
def logo_dinamica():
    logo_bytes = buscar_logo_blob()
    if logo_bytes:
        # Certifique-se de que logo_bytes seja tratado como bytes puro
        return send_file(
            BytesIO(logo_bytes),
            mimetype='image/png',
            as_attachment=False
        )
    # Opcional: retornar uma imagem padrão caso não tenha logo
    return "Logo não encontrada", 404


# --- Filtro de Data Robusto ---
@app.template_filter()
def formatar_data_br(value, format="%d/%m/%Y"):
    if not value:
        return ""
    # Se já for um objeto datetime
    if isinstance(value, datetime):
        return value.strftime(format)
    
    try:
        # Tenta converter string AAAA-MM-DD para objeto data
        data_obj = datetime.strptime(str(value).split(' ')[0], "%Y-%m-%d")
        return data_obj.strftime(format)
    except (ValueError, TypeError):
        return value

# --- Decoradores de Acesso ---

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            # flash('Você precisa estar logado para acessar esta página.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        
        db = get_db()
        cursor = db.execute("SELECT is_admin FROM usuarios WHERE id = ?", (session['user_id'],))
        user = cursor.fetchone()

        if not user or user['is_admin'] != 1:
            # flash('Acesso negado: Somente administradores podem acessar esta página.', 'danger')
            return redirect(url_for('lista_estoque')) 
            
        return f(*args, **kwargs)
    return decorated_function

# --- Rotas de Autenticação (Login, Cadastro, Logout) ---

@app.route('/cadastro', methods=['GET', 'POST'])
def cadastro():
    """Rota para cadastrar novos usuários."""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        db = get_db()
        cursor = db.cursor()

        # 1. Verifica quantos usuários existem para definir o primeiro como Admin
        cursor.execute("SELECT COUNT(id) FROM usuarios")
        total_usuarios = cursor.fetchone()[0]
        
        is_admin_flag = 0
        if total_usuarios == 0:
            is_admin_flag = 1
            print(f"INFO: O usuário '{username}' foi definido como Administrador.")
        
        hashed_password = generate_password_hash(password)
        
        try:
            cursor.execute(
                "INSERT INTO usuarios (username, password, is_admin) VALUES (?, ?, ?)",
                (username, hashed_password, is_admin_flag)
            )
            db.commit()
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            return render_template('cadastro.html', error='Nome de usuário já existe.')

    return render_template('cadastro.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    """Rota para realizar o login do usuário."""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        db = get_db()
        cursor = db.execute("SELECT id, username, password FROM usuarios WHERE username = ?", (username,))
        user = cursor.fetchone()
        
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id'] 
            session['username'] = user['username'] 
            session.permanent = True # Aplica o tempo de expiração
            return redirect(url_for('lista_estoque'))
        else:
            return render_template('login.html', error='Login inválido.')

    return render_template('login.html')

@app.route('/logout')
def logout():
    """Rota para encerrar a sessão do usuário."""
    session.pop('user_id', None)
    session.pop('username', None)
    # flash('Você foi desconectado.', 'info')
    return render_template('logout_and_shutdown.html')


# --- Rotas de Administração (Gerenciar Usuários) ---

@app.route('/admin/usuarios')
@admin_required 
def gerenciar_usuarios():
    db = get_db()
    
    query = "SELECT id, username, is_admin FROM usuarios WHERE id != ? ORDER BY username"
    cursor = db.execute(query, (session['user_id'],))
    usuarios = cursor.fetchall()
    
    return render_template(
        'admin_usuarios.html',
        username=session.get('username'),
        usuarios=usuarios
    )

@app.route('/admin/usuarios/remover/<int:user_id>', methods=['POST'])
@admin_required 
def remover_usuario(user_id):
    db = get_db()
    
    if user_id == session['user_id']:
        # flash('Você não pode remover sua própria conta de administrador.', 'danger')
        return redirect(url_for('gerenciar_usuarios'))

    db.execute("DELETE FROM usuarios WHERE id = ?", (user_id,))
    db.commit()
    # flash(f'Usuário com ID {user_id} removido com sucesso.', 'success')
    return redirect(url_for('gerenciar_usuarios'))

@app.route('/admin/usuarios/reset_senha/<int:user_id>', methods=['POST'])
@admin_required 
def reset_senha_usuario(user_id):
    db = get_db()
    
    if user_id == session['user_id']:
        # flash('Use a página de perfil para alterar sua própria senha.', 'warning')
        return redirect(url_for('gerenciar_usuarios'))

    nova_senha = request.form['nova_senha']
    
    if not nova_senha or len(nova_senha) < 4:
        # flash('A nova senha deve ter pelo menos 4 caracteres.', 'danger')
        return redirect(url_for('gerenciar_usuarios'))

    hashed_password = generate_password_hash(nova_senha)
    
    db.execute(
        "UPDATE usuarios SET password = ? WHERE id = ?",
        (hashed_password, user_id)
    )
    db.commit()
    return redirect(url_for('gerenciar_usuarios'))

@app.route('/admin/mudar_status/<int:user_id>', methods=['POST'])
@admin_required 
def mudar_admin_status(user_id):
    db = get_db()
    action = request.form.get('action') 

    if action == 'tornar':
        db.execute("UPDATE usuarios SET is_admin = 1 WHERE id = ?", (user_id,))
    elif action == 'remover':
        db.execute("UPDATE usuarios SET is_admin = 0 WHERE id = ?", (user_id,))
    
    db.commit()
    return redirect(url_for('gerenciar_usuarios'))

# Lista de categorias fixa para o sistema todo
CATEGORIAS_FIXAS = ["ALMOXARIFADO - ALGCA (CAMPANHAS)", "OPERAÇÕES ESPECIAIS - OPE", "DEPARTAMENTO PESSOAL - DPS", "RIO GALEÃO - RGL", "Outros"]

# --- Rotas de Estoque (CRUD) ---
@app.route('/')
@login_required
def lista_estoque():
    db = get_db()
    
      # Pegar filtros
    categoria_ativa = request.args.get('categoria', '')
    busca = request.args.get('busca', '')

    # Consulta ao Banco
    query = "SELECT * FROM produtos WHERE 1=1"
    params = []
    
    if busca:
        query += " AND (nome LIKE ? OR codigo_barras LIKE ?)"
        params.append(f'%{busca}%')
        params.append(f'%{busca}%')
    
    if categoria_ativa:
        query += " AND categoria = ?"
        params.append(categoria_ativa)

    produtos = db.execute(query, params).fetchall()

     # --- DEBUG: Verifique se isso aparece no seu terminal preto (Prompt) ---
    #print(f"DEBUG: Total de produtos encontrados no banco: {len(produtos)}")
    #for p in produtos:
    #    print(f"DEBUG: Produto: {p['nome']} | Categoria no Banco: '{p['categoria']}'")
    # -----------------------------------------------------------------------

    # Variáveis de data para o template
    hoje = datetime.now().date().isoformat()
    alerta = (datetime.now() + timedelta(days=7)).date().isoformat()

    return render_template(
        'estoque.html', 
        produtos=produtos, 
        categorias_lista=CATEGORIAS_FIXAS, 
        cat_ativa=categoria_ativa,
        busca_ativa=busca,
        hoje=hoje,
        alerta=alerta
    )


@app.route('/produto/novo', methods=['GET', 'POST'])
@login_required
def cadastrar_produto():
    if request.method == 'POST':
        nome = request.form['nome']
        data_validade = request.form['data_validade']
        quantidade = request.form['quantidade']
        codigo_barras = request.form['codigo_barras']
        categoria = request.form['categoria'] # NOVO CAMPO

        db = get_db()
        # Verificação inteligente: 
        # Só bloqueia se o MESMO código de barras já existir NO MESMO setor.
        existente = db.execute(
            "SELECT id FROM produtos WHERE codigo_barras = ? AND categoria = ?", 
            (codigo_barras, categoria)
        ).fetchone()

        if existente:
            flash("Este produto já está cadastrado neste setor!", "danger")
            return redirect(url_for('cadastrar_produto'))

        # Se não existir nesse setor, permite cadastrar (mesmo que exista em outro)
        db.execute("INSERT INTO produtos (nome, codigo_barras, categoria, data_validade, quantidade) VALUES (?, ?, ?, ?, ?)",
                (nome, codigo_barras, categoria, data_validade, quantidade))
        db.commit()
        return redirect(url_for('lista_estoque'))


    return render_template('cadastrar_produto.html')

@app.route('/buscar/<codigo>')
@login_required
def buscar_produto(codigo):
    db = get_db()
    # Busca todos os produtos com esse código, independente do setor
    produtos = db.execute("SELECT * FROM produtos WHERE codigo_barras = ?", (codigo,)).fetchall()

    if not produtos:
        flash(f"Produto com código {codigo} não encontrado.", "warning")
        return redirect(url_for('lista_estoque'))

    # Se houver apenas 1 produto, vai direto para ele (ou abre o acordeão)
    if len(produtos) == 1:
        # Aqui você redireciona para a lista principal focando na categoria dele
        return redirect(url_for('lista_estoque', categoria=produtos[0]['categoria'], busca=codigo))

    # Se houver MAIS DE UM, envia para a página de escolha
    return render_template('escolher_setor.html', produtos=produtos, codigo=codigo)

# Adicione methods=['GET', 'POST']
@app.route('/produto/editar/<int:id>', methods=['GET', 'POST'])
@login_required
def editar_produto(id):
    db = get_db()
    
    if request.method == 'POST':
        nome = request.form.get('nome')
        data_validade = request.form.get('data_validade')
        quantidade = request.form.get('quantidade')
        categoria = request.form.get('categoria')
        codigo_barras = request.form.get('codigo_barras')

        # CORREÇÃO: Não use "produtos.nome", use apenas o nome da coluna
        db.execute("""
            UPDATE produtos 
            SET nome = ?, data_validade = ?, quantidade = ?, categoria = ?, codigo_barras = ?
            WHERE id = ?
        """, (nome, data_validade, quantidade, categoria, codigo_barras, id))
        
        db.commit()
        flash('Produto atualizado com sucesso!', 'success')
        return redirect(url_for('lista_estoque'))

    # Parte do GET (carregar a página)
    produto = db.execute("SELECT * FROM produtos WHERE id = ?", (id,)).fetchone()
    return render_template('editar.html', produto=produto)

@app.route('/transferir_produto/<int:produto_origem_id>', methods=['POST'])
@login_required
def transferir_produto(produto_origem_id):
    db = get_db()
    qtd_transferir = int(request.form.get('quantidade_transferir', 0))
    id_destino = request.form.get('produto_destino_id')

    if not id_destino or qtd_transferir <= 0:
        flash("Selecione um destino e uma quantidade válida.", "warning")
        return redirect(url_for('lista_estoque'))

    # Busca produto de origem
    origem = db.execute("SELECT * FROM produtos WHERE id = ?", (produto_origem_id,)).fetchone()
    
    if origem['quantidade'] < qtd_transferir:
        flash(f"Saldo insuficiente na {origem['categoria']}. Disponível: {origem['quantidade']}", "danger")
    else:
        # 1. Subtrai da origem
        db.execute("UPDATE produtos SET quantidade = quantidade - ? WHERE id = ?", (qtd_transferir, produto_origem_id))
        # 2. Soma no destino
        db.execute("UPDATE produtos SET quantidade = quantidade + ? WHERE id = ?", (qtd_transferir, id_destino))
        
        # 3. Registra as duas movimentações no histórico
        registrar_movimentacao(produto_origem_id, 'saida_transferencia', qtd_transferir)
        registrar_movimentacao(id_destino, 'entrada_transferencia', qtd_transferir)
        
        db.commit()
        flash("Transferência realizada com sucesso!", "success")

    return redirect(url_for('lista_estoque'))

@app.route('/remover/<int:id>', methods=['POST'])
@login_required
def remover_produto(id):
    db = get_db()
    db.execute("DELETE FROM produtos WHERE id = ?", (id,))
    db.commit()
    return redirect(url_for('lista_estoque'))

@app.route('/excluir_produto/<int:id>', methods=['POST'])
@login_required
def excluir_produto(id):
    db = get_db()
    try:
        # 1. Busca o nome do produto para o histórico antes de excluir
        produto = db.execute("SELECT nome, quantidade FROM produtos WHERE id = ?", (id,)).fetchone()
        
        if produto:
            # 2. Registra a movimentação de exclusão (tipo 'SAÍDA' ou 'EXCLUSÃO')
            # Usando sua função existente registrar_movimentacao
            # Vamos registrar a quantidade que tinha no momento como uma saída total
            db.execute("""
                INSERT INTO movimentacoes (produto_id, tipo_mov, quantidade, usuario_id)
                VALUES (?, ?, ?, ?)
            """, (id, f"EXCLUSÃO: {produto['nome']}", produto['quantidade'], session.get('user_id')))

            # 3. Agora exclui o produto
            db.execute("DELETE FROM produtos WHERE id = ?", (id,))
            db.commit()
            flash(f'Produto "{produto["nome"]}" excluído e registrado no histórico.', 'success')
        else:
            flash('Produto não encontrado.', 'danger')

    except sqlite3.Error as e:
        db.rollback()
        flash(f'Erro ao excluir: {e}', 'danger')
    
    return redirect(url_for('lista_estoque'))


@app.route('/atualizar_quantidade/<int:produto_id>', methods=['POST'])
@login_required
def atualizar_quantidade(produto_id):
    db = get_db()
    
    try:
        operacao = request.form['operacao']
        valor = int(request.form['valor'])
        usuario_id = session['user_id']
        
        timezone = pytz.timezone('America/Sao_Paulo') 
        data_hora_atual = datetime.now(timezone).strftime('%d/%m/%Y %H:%M:%S') 
        
    except (ValueError, KeyError):
        return redirect(url_for('lista_estoque'))

    
    cursor = db.execute("SELECT quantidade FROM produtos WHERE id = ?", (produto_id,))
    produto = cursor.fetchone()

    if produto:
        quantidade_atual = produto['quantidade']
        nova_quantidade = quantidade_atual

        if operacao == 'entrada':
            nova_quantidade = quantidade_atual + valor
        elif operacao == 'saida':
            nova_quantidade = quantidade_atual - valor
            if nova_quantidade < 0:
                print("AVISO: Tentativa de saída maior que o estoque.")
                return redirect(url_for('lista_estoque')) 
        else:
            return redirect(url_for('lista_estoque'))

        # 1. Atualiza a quantidade na tabela produtos
        db.execute(
            "UPDATE produtos SET quantidade = ? WHERE id = ?",
            (nova_quantidade, produto_id)
        )
        
        # 2. Registra a movimentação na tabela movimentacoes
        db.execute(
            "INSERT INTO movimentacoes (produto_id, tipo_mov, quantidade, usuario_id) VALUES (?, ?, ?, ?)",
            (produto_id, operacao.upper(), valor, usuario_id)
        )
        
        db.commit()

    return redirect(url_for('lista_estoque'))


# --- Rotas de Relatório e Histórico ---

@app.route('/historico')
@login_required
def historico():
    db = get_db()
    # Buscamos 'data_hora' em vez de 'data'
    movimentacoes = db.execute("""
        SELECT m.*, p.nome AS produto_nome,  u.username
        FROM movimentacoes AS m 
        JOIN produtos AS p ON m.produto_id = p.id
        JOIN usuarios AS u ON m.usuario_id = u.id 
        ORDER BY m.data_hora DESC
    """).fetchall()
    return render_template('historico.html', movimentacoes=movimentacoes)



@app.route('/relatorio_baixo')
@login_required
def relatorio_baixo():
    db = get_db()
    
    ESTOQUE_BAIXO_LIMITE = 10 
    
    query = """
    SELECT id, nome, categoria, quantidade, data_validade 
    FROM produtos
    WHERE quantidade <= ?
    ORDER BY nome ASC;
    """
    
    cursor = db.execute(query, (ESTOQUE_BAIXO_LIMITE,))
    produtos_baixos = cursor.fetchall()
    
    timezone = pytz.timezone('America/Sao_Paulo') 
    data_relatorio = datetime.now(timezone).strftime('%d/%m/%Y %H:%M:%S') 
    
    return render_template(
        'relatorio_baixo.html',
        produtos=produtos_baixos,
        limite=ESTOQUE_BAIXO_LIMITE,
        data_relatorio=data_relatorio
    )

@app.route('/relatorio_validade')
@login_required
def relatorio_validade():
    db = get_db()
    
    DIAS_LIMITE_VALIDADE = 30
    
    data_hoje = datetime.now().date()
    data_limite = data_hoje + timedelta(days=DIAS_LIMITE_VALIDADE)
    
    cursor = db.execute("""
        SELECT id, nome, categoria, quantidade, data_validade 
        FROM produtos 
        WHERE data_validade <= ? 
        ORDER BY data_validade ASC
    """, (data_limite,))
    
    produtos = cursor.fetchall()
    
    produtos_alerta = []
    
    for produto in produtos:
        # A data_validade no DB está como string AAAA-MM-DD
        data_validade_obj = datetime.strptime(produto['data_validade'], "%Y-%m-%d").date() 
        
        status = 'OK'
        
        if data_validade_obj < data_hoje:
            status = 'VENCIDO'
        elif data_validade_obj <= data_limite:
            status = 'PROXIMO'
            
        produto_com_status = dict(produto)
        produto_com_status['status_validade'] = status
        produtos_alerta.append(produto_com_status)

    return render_template(
        'relatorio_validade.html',
        produtos=produtos_alerta,
        dias_limite=DIAS_LIMITE_VALIDADE,
        data_relatorio=data_hoje.strftime('%d/%m/%Y'), 
        username=session.get('username')
    )


# --- Rota do Dashboard ---

@app.route('/dashboard')
@login_required
def dashboard():
    db = get_db()
    
    LIMITE_BAIXO = 10 
    
    total_produtos = db.execute("SELECT COUNT(id) FROM produtos").fetchone()[0]

    valor_total_estoque_query = db.execute("""
        SELECT SUM(quantidade) 
        FROM produtos
    """).fetchone()[0]
    #valor_total_estoque = valor_total_estoque_query if valor_total_estoque_query is not None else 0

    produtos_baixo_estoque_count = db.execute("""
        SELECT COUNT(id) 
        FROM produtos 
        WHERE quantidade <= ?
    """, (LIMITE_BAIXO,)).fetchone()[0]
    
    total_movimentacoes = db.execute("SELECT COUNT(id) FROM movimentacoes").fetchone()[0]

    recentes_movimentacoes = db.execute("""
        SELECT 
            m.data_hora, 
            p.nome AS produto_nome, 
            m.tipo_mov, 
            m.quantidade
        FROM movimentacoes m
        JOIN produtos p ON m.produto_id = p.id
        ORDER BY m.data_hora DESC
        LIMIT 5
    """).fetchall()

    context = {
        'total_produtos': total_produtos,
        #'valor_total_estoque': valor_total_estoque,
        'total_movimentacoes': total_movimentacoes,
        'limite_baixo_estoque': LIMITE_BAIXO,
        'produtos_baixo_estoque_count': produtos_baixo_estoque_count, 
        'recentes_movimentacoes': recentes_movimentacoes,
        'username': session.get('username')
    }
    
    return render_template('dashboard.html', **context)


# --- Rota de Desligamento ---

@app.route('/shutdown', methods=['POST'])
def shutdown():
    """Desliga o servidor Flask."""
    func = request.environ.get('werkzeug.server.shutdown')
    if func is None:
        return "Servidor não é Werkzeug", 501 
    
    func()
    return "Servidor desligado.", 200

# --- Execução da Aplicação ---

if __name__ == '__main__':
    
    if os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        
        # 1. Inicializa o Banco de Dados (Roda apenas uma vez)
        try:
            init_db()
            print("INFO: Banco de dados inicializado/verificado com sucesso.")
            
            # EXEMPLO: Insira ou atualize a logo inicial (Descomente e ajuste o caminho)
            salvar_logo(os.path.join(BASE_DIR, "logo.png")) 
            
        except Exception as e:
            print(f"ERRO: Falha ao inicializar o DB (verifique schema.sql): {e}")

        # 2. Abre o Navegador (Roda apenas uma vez)
        url = "http://127.0.0.1:5000/"

        def open_browser():
            time.sleep(1.5) 
            webbrowser.open(url) 

        threading.Thread(target=open_browser).start()
    
    # O servidor Flask será iniciado.
    app.run(debug=True)