"""No account access. Two node profiles use real HTTPS sockets and a disposable CA."""
import datetime as dt
import ipaddress
import json
import socket
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import office


def certs(root,expired=False):
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    name=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,"AgentRelay local test")])
    now=dt.datetime.now(dt.timezone.utc)-dt.timedelta(days=int(expired))
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(minutes=1))
        .not_valid_after(now+dt.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),False)
        .add_extension(x509.BasicConstraints(ca=True,path_length=0),True)
        .sign(key,hashes.SHA256()))
    public=root/"test.crt"
    secret=root/"test.key"
    public.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    secret.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    return public,secret


def run(root):
    ca,key=certs(root)
    board=office.Board(root/"office.sqlite3")
    app=office.create_app(board,"private-local-test",world="office")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        url="https://127.0.0.1:"+str(sock.getsockname()[1])
        server=uvicorn.Server(uvicorn.Config(app,log_level="error",proxy_headers=False,
            ssl_certfile=str(ca),ssl_keyfile=str(key),ws="none"))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]})
        thread.start()
        try:
            for i in range(200):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            try:
                httpx.get(url,trust_env=False)
            except httpx.ConnectError:
                pass
            else:
                raise AssertionError("Untrusted certificate accepted")
            nodes=[]
            for alias in ("Alpha","Beta"):
                profile=root/alias/"device.json"
                members={alias:"codex"}
                office.worker(url,profile,members,0,10,board.pair_code(alias),ca=ca)
                nodes.append((profile,members))
            by_name={m["name"]:m["id"] for m in board.snapshot()["members"]}
            board.submit("first","test",[by_name["Alpha"],by_name["Beta"]])
            def answer(job):
                if job["member"]=="Alpha":
                    return "draft",False
                assert job["history"]==["draft"]
                return "reviewed",False
            with patch("office.execute",side_effect=answer) as fn:
                for profile,members in nodes:
                    assert office.worker(url,profile,members,1,15,ca=ca)==1
                assert fn.call_count==2
            assert board.snapshot()["tasks"][0]["state"]=="delivered"
            token=json.loads(nodes[0][0].read_text())["token"]
            board.submit("second","long",[by_name["Alpha"]])
            job=board.claim(token)
            with httpx.Client(base_url=url,trust_env=False,headers={"Authorization":"Bearer "+token},
                              **office.tls_options(url,ca)) as client:
                with board.tx() as db:
                    before=db.execute("SELECT until FROM work WHERE state='running'").fetchone()[0]
                with patch("office.execute",side_effect=lambda _:time.sleep(.4)):
                    office.with_heartbeat(client,job,.05)
                with board.tx() as db:
                    assert db.execute("SELECT until FROM work WHERE state='running'").fetchone()[0]>before
            print("TLS, trust rejection, two profiles, handoff and lease extension OK")
        finally:
            server.should_exit=True
            thread.join(8)
            assert not thread.is_alive()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder))
