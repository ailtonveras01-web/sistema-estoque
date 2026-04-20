-- 1. Tabela de Produtos (Com categoria e validade)
CREATE TABLE IF NOT EXISTS produtos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo_barras TEXT UNIQUE,
    nome TEXT NOT NULL,
    quantidade INTEGER NOT NULL DEFAULT 0,
    data_validade DATE,
    categoria TEXT -- Coluna essencial para as categorias fixas funcionarem
);

-- 2. Tabela de Usuários (Login/Cadastro)
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0
);

-- 3. Tabela de Movimentações (Histórico)
CREATE TABLE IF NOT EXISTS movimentacoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    produto_id INTEGER NOT NULL,
    tipo_mov TEXT NOT NULL, -- 'ENTRADA' ou 'SAIDA'
    quantidade INTEGER NOT NULL,
    usuario_id INTEGER NOT NULL,
    data_hora TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (produto_id) REFERENCES produtos(id),
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
);

-- 4. Tabela de Configuração (Para a Logo em BLOB)
CREATE TABLE IF NOT EXISTS configuracao (
    id INTEGER PRIMARY KEY,
    logo BLOB
);
