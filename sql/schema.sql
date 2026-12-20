-- 项目库与表结构（MySQL 8.4 / InnoDB）
-- 对应面试考点：主键/唯一索引、外键一对多、多对多复合主键、联合索引最左前缀
-- 字符集统一 utf8mb4，存储引擎统一 InnoDB（面试问 MVCC/事务/聚簇索引时才有实物可讲）

CREATE DATABASE IF NOT EXISTS lab_ops
  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE lab_ops;

-- 设备
CREATE TABLE IF NOT EXISTS device (
  device_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  device_code  VARCHAR(32)  NOT NULL,
  name         VARCHAR(64)  NOT NULL,
  model        VARCHAR(64)  DEFAULT NULL,
  location     VARCHAR(64)  DEFAULT NULL,
  status       ENUM('in_use','idle','maintenance','scrapped') NOT NULL DEFAULT 'in_use',
  installed_at DATE         DEFAULT NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (device_id),
  UNIQUE KEY uk_device_code (device_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 工单：一台设备对多张工单
-- 注意：联合索引先不建，留给索引练习做 EXPLAIN 前后对比
CREATE TABLE IF NOT EXISTS work_order (
  order_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  device_id   BIGINT UNSIGNED NOT NULL,
  title       VARCHAR(128) NOT NULL,
  fault_desc  TEXT,
  priority    TINYINT      NOT NULL DEFAULT 2,
  status      ENUM('open','processing','closed') NOT NULL DEFAULT 'open',
  reporter    VARCHAR(32)  DEFAULT NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  closed_at   DATETIME     DEFAULT NULL,
  PRIMARY KEY (order_id),
  KEY idx_device (device_id),
  CONSTRAINT fk_order_device FOREIGN KEY (device_id) REFERENCES device (device_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 处理记录：一张工单对多条处理动作
CREATE TABLE IF NOT EXISTS handle_record (
  record_id   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id    BIGINT UNSIGNED NOT NULL,
  handler     VARCHAR(32)  NOT NULL,
  action_desc VARCHAR(255) NOT NULL,
  result      VARCHAR(64)  DEFAULT NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (record_id),
  KEY idx_order (order_id),
  CONSTRAINT fk_record_order FOREIGN KEY (order_id) REFERENCES work_order (order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 备件
CREATE TABLE IF NOT EXISTS spare_part (
  part_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  part_code  VARCHAR(32) NOT NULL,
  name       VARCHAR(64) NOT NULL,
  stock_qty  INT         NOT NULL DEFAULT 0,
  PRIMARY KEY (part_id),
  UNIQUE KEY uk_part_code (part_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 工单与备件的多对多关联，复合主键
CREATE TABLE IF NOT EXISTS order_part (
  order_id  BIGINT UNSIGNED NOT NULL,
  part_id   BIGINT UNSIGNED NOT NULL,
  qty       INT NOT NULL DEFAULT 1,
  PRIMARY KEY (order_id, part_id),
  CONSTRAINT fk_op_order FOREIGN KEY (order_id) REFERENCES work_order (order_id),
  CONSTRAINT fk_op_part  FOREIGN KEY (part_id)  REFERENCES spare_part (part_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 用户：权限系统的地基。密码只存哈希，绝不存明文
CREATE TABLE IF NOT EXISTS users (
  user_id       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  username      VARCHAR(32)  NOT NULL,
  password_hash VARCHAR(255) NOT NULL,   -- 存 "盐$哈希" 拼成的串
  role          ENUM('admin','engineer','viewer') NOT NULL DEFAULT 'viewer',
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id),
  UNIQUE KEY uk_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
