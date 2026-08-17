"""
One-click switch from SQLite to XAMPP's MySQL.

    python setup_mysql.py

Does three things:
  1. Connects to your XAMPP MySQL server and creates the `acebot` database
     (so you never have to touch phpMyAdmin for this).
  2. Rewrites .env to point Django at MySQL.
  3. Tells you what to run next.

Nothing is deleted. Your old db.sqlite3 stays on disk, so switching back is
one line in .env if you ever need to.
"""

import os
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
ENV = BASE / ".env"

DB_NAME = "acebot"
DB_USER = "root"
DB_PASSWORD = ""          # XAMPP default: root with no password
DB_HOST = "127.0.0.1"
DB_PORT = 3306


def fail(msg, hint=""):
    print("\n" + "=" * 62)
    print("  COULD NOT CONNECT TO MYSQL")
    print("=" * 62)
    print(f"\n  {msg}\n")
    if hint:
        print(f"  {hint}\n")
    print("  Checklist:")
    print("    1. Open the XAMPP Control Panel")
    print("    2. Click Start next to MySQL")
    print("    3. Wait for it to turn green, then run this again\n")
    sys.exit(1)


def main():
    print("=" * 62)
    print("  ACE BOT - switching to MySQL")
    print("=" * 62)

    # --- 1. driver present? ---
    try:
        import MySQLdb
    except ImportError:
        try:
            import pymysql
            pymysql.install_as_MySQLdb()
            import MySQLdb
            print("\n  Using PyMySQL as the driver.")
        except ImportError:
            print("\n  The MySQL driver is missing. Run this first:\n")
            print("      pip install mysqlclient\n")
            print("  If that fails on Windows, use:\n")
            print("      pip install pymysql\n")
            sys.exit(1)

    # --- 2. connect and create the database ---
    print(f"\n  Connecting to MySQL at {DB_HOST}:{DB_PORT} ...")
    try:
        conn = MySQLdb.connect(
            host=DB_HOST, port=DB_PORT, user=DB_USER, passwd=DB_PASSWORD
        )
    except Exception as exc:
        text = str(exc)
        if "2002" in text or "2003" in text or "refused" in text.lower():
            fail("MySQL is not running.", "XAMPP's MySQL service appears to be stopped.")
        elif "1045" in text:
            fail(
                "MySQL rejected the username or password.",
                "This script assumes XAMPP's default: user 'root' with no password. "
                "If you set a password, edit DB_PASSWORD at the top of this file.",
            )
        else:
            fail(f"{type(exc).__name__}: {text[:180]}")

    cur = conn.cursor()
    cur.execute(
        f"CREATE DATABASE IF NOT EXISTS {DB_NAME} "
        f"CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
    )
    conn.commit()

    cur.execute(f"SELECT COUNT(*) FROM information_schema.tables "
                f"WHERE table_schema = '{DB_NAME}'")
    table_count = cur.fetchone()[0]
    cur.close()
    conn.close()

    print(f"  Database '{DB_NAME}' is ready ({table_count} tables so far).")

    # --- 3. point .env at MySQL ---
    if not ENV.exists():
        example = BASE / ".env.example"
        if example.exists():
            ENV.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
            print("  Created .env from .env.example")
        else:
            ENV.write_text("", encoding="utf-8")

    text = ENV.read_text(encoding="utf-8")
    updates = {
        "DB_ENGINE": "mysql",
        "DB_NAME": DB_NAME,
        "DB_USER": DB_USER,
        "DB_PASSWORD": DB_PASSWORD,
        "DB_HOST": DB_HOST,
        "DB_PORT": str(DB_PORT),
    }
    for key, value in updates.items():
        pattern = rf"^{key}=.*$"
        if re.search(pattern, text, re.M):
            text = re.sub(pattern, f"{key}={value}", text, flags=re.M)
        else:
            text += f"\n{key}={value}"
    ENV.write_text(text, encoding="utf-8")
    print("  .env now points Django at MySQL.")

    print("\n" + "=" * 62)
    print("  DONE. Next:")
    print("    python manage.py migrate")
    print("    python manage.py seed_data")
    print("    python manage.py fetch_images")
    print("    python manage.py createsuperuser")
    print("\n  View your tables at http://localhost/phpmyadmin")
    print("=" * 62 + "\n")


if __name__ == "__main__":
    main()
