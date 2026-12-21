-- 创建只读账号 bi_reader，设置密码
CREATE USER bi_reader WITH PASSWORD 'bi_reader_password';

-- 允许该用户连接数据库 text2sql2bi
GRANT CONNECT ON DATABASE text2sql2bi TO bi_reader;

-- 允许使用 public 模式
GRANT USAGE ON SCHEMA public TO bi_reader;

-- 存量表权限
--GRANT SELECT ON ALL TABLES IN SCHEMA public TO bi_reader;

-- 将来由 bi 新建的表自动授权
--ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO bi_reader;