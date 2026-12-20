"""一次性脚本：往 users 表灌三个测试账号（admin / engineer / viewer）。

密码不明文存库：随机生成盐 -> 盐+密码算哈希 -> 存 "盐$哈希"。
跑一次就行，重复跑会因为用户名唯一键冲突报错。
"""
import hashlib
import os
from pathlib import Path

import pymysql
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

# TODO ①：三个账号 (用户名, 密码, 角色)，角色只能填 admin / engineer / viewer
ACCOUNTS = [
    ("admin", "A@12345", "admin"),
    ("engineer", "E@12345", "engineer"),
    ("viewer", "V@12345", "viewer"),
    # 在这里填三行
]


def hash_password(password: str) -> str:
    """返回 "盐$哈希" 字符串。"""
    salt = os.urandom(16)                       # 16 字节随机盐
    digest = hashlib.pbkdf2_hmac(               # TODO ②：把 password 和 salt 正确传进去
        "sha256",
        password.encode("utf-8"),                # ← 这里要换成密码的字节
        salt,                                    # ← 这里要换成盐
        100_000,
    )
    return salt.hex() + "$" + digest.hex()      # 盐和哈希都转十六进制，用 $ 拼起来


def verify_password(password: str, stored: str) -> bool:
    """登录时用：拿输入的密码 + 库里的盐重算一遍，比对哈希。"""
    salt_hex, digest_hex = stored.split("$")
    salt = bytes.fromhex(salt_hex)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return digest.hex() == digest_hex


if __name__ == "__main__":
    conn = pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv("MYSQL_PASSWORD"),
        database=os.getenv("MYSQL_DB", "lab_ops"),
        charset="utf8mb4",
    )
    with conn.cursor() as cur:
        for username, password, role in ACCOUNTS:
            cur.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s)",
                (username, hash_password(password), role),
            )
    conn.commit()
    conn.close()
    print("三个账号已写入 users 表")
