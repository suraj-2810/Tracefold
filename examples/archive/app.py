"""In-process WSGI document library with fictional users and records."""

import json
import sqlite3
from contextlib import closing, contextmanager


@contextmanager
def library(build):
    if build not in (1, 2):
        raise ValueError("Unknown lab release")
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
        CREATE TABLE members(id TEXT PRIMARY KEY, role TEXT, team TEXT);
        INSERT INTO members VALUES ('lou','editor','red'),('sol','reader','red'),('kim','guest','red');
        CREATE TABLE documents(id TEXT PRIMARY KEY, team TEXT, title TEXT, body TEXT);
        INSERT INTO documents VALUES ('a','red','Travel','Travel policy'),
                                     ('b','blue','Payroll','Payroll policy');
        """)

        def handle(env, respond):
            def reply(status, value):
                content = json.dumps(value).encode()
                respond(
                    status,
                    [
                        ("Content-Type", "application/json"),
                        ("Content-Length", str(len(content))),
                    ],
                )
                return [content]

            if env["REQUEST_METHOD"] != "GET":
                return reply("405 Method Not Allowed", {})
            member = db.execute(
                "SELECT role,team FROM members WHERE id=?", (env.get("REMOTE_USER"),)
            ).fetchone()
            if not member or env.get("lab.session") != "verified":
                return reply("403 Forbidden", {})
            path = env["PATH_INFO"].strip("/").split("/")
            if (
                len(path) != 3
                or path[0] != "docs"
                or path[2] not in ("view", "download")
            ):
                return reply("404 Not Found", {})
            doc = db.execute(
                "SELECT team,title,body FROM documents WHERE id=?", (path[1],)
            ).fetchone()
            if not doc:
                return reply("404 Not Found", {})
            role, team = member
            if role == "guest" or team != doc[0]:
                return reply("403 Forbidden", {})
            if path[2] == "download":
                # The first fixture release predates the managed-device requirement.
                if role != "editor" or (
                    build == 2 and env.get("lab.device") != "managed"
                ):
                    return reply("403 Forbidden", {})
                return reply("200 OK", {"body": doc[2]})
            return reply("200 OK", {"title": doc[1]})

        yield handle
