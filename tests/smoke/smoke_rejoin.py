"""Three independent TLS node credentials, disconnect, server restart and receipt retry."""
import json
import sys
import socket
import secrets
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
import httpx
import uvicorn
import office
from tests.smoke.smoke_nodes import certs


@contextmanager
def server(root,owner,expired=False):
    ca,key=certs(root,expired)
    app=office.create_app(office.Board(root/"test.db"),owner)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        url="https://127.0.0.1:"+str(sock.getsockname()[1])
        srv=uvicorn.Server(uvicorn.Config(app,log_level="error",proxy_headers=False,
             ssl_certfile=str(ca),ssl_keyfile=str(key),ws="none"))
        thread=threading.Thread(target=srv.run,kwargs=dict(sockets=[sock]))
        thread.start()
        try:
            for _ in range(250):
                if srv.started:break
                time.sleep(.05)
            assert srv.started
            with httpx.Client(base_url=url,trust_env=False,**office.tls_options(url,ca)) as c:
                yield c
        finally:
            srv.should_exit=True
            thread.join(10)
            assert not thread.is_alive()


def run(root,live):
    owner=secrets.token_hex(24)
    def headers(token):
        return {"Authorization":"Bearer "+token}
    def post(path,token,data,**extra):
        return c.post("/api/"+path,headers={**headers(token),**extra},json=data).raise_for_status().json()
    def state():
        return c.get("/api/state",headers=headers(owner)).raise_for_status().json()
    with server(root,owner,True) as c:
        try:
            state()
        except httpx.ConnectError as exc:
            assert "expired" in str(exc).lower(),str(exc)
        else:
            raise AssertionError("Expired certificate accepted")
    tokens=[]
    doc="起草三条中文离线阅读器使用说明，依次包含导入、添加书签、导出。不得要求上传数据。审阅者请核对这三个步骤和离线约束，合格时明确写出通过。无需工具。"
    with server(root,owner) as c:
        for alias in ["codex","antigravity","workbuddy"]:
            code=post("codes",owner,dict(name=alias,rights=7))["code"]
            tokens.append(post("pair",owner,dict(code=code,members={alias:alias}))["token"])
        ids={m["name"]:m["id"] for m in state()["members"]}
        data=dict(text=doc,key="three-agent-doc",people=[ids[a] for a in ["codex","antigravity","workbuddy"]])
        wid=post("submit",owner,data)["id"]
        key={"Idempotency-Key":secrets.token_hex(14)}
        first=post("claim",tokens[0],{},**key)
    answers=[]
    for i,token in enumerate(tokens):
        with server(root,owner) as c:
            job=post("claim",token,{},**(key if i==0 else {}))
            if i==0:
                assert first["lease"]==job["lease"]
            assert job["history"]==answers
            assert job["id"]==wid
            if live:
                result,failed=office.execute(job)
                assert not failed,result
            else:
                result="step"+str(i)
            answers.append(result)
            body=dict(id=wid,lease=job["lease"],result=result)
            post("finish",token,body)
        with server(root,owner) as c:
            post("finish",token,body)
            assert post("claim",token,{}) is None
    with server(root,owner) as c:
        assert post("submit",owner,data)["id"]==wid
        s=state()
        assert len(s["tasks"])==1 and s["tasks"][0]["state"]=="delivered"
        assert len([e for e in s["events"] if e["kind"]=="deliver"])==3
        did=next(d["id"] for d in s["devices"] if d["name"]=="codex")
        post("revoke/"+did,owner,{})
        assert c.post("/api/claim",headers=headers(tokens[0]),json={}).status_code==403
    if live:
        assert all(word in answers[0] for word in ["导入","书签","导出","离线"])
        assert all("通过" in review for review in answers[1:])
        print(json.dumps(answers,ensure_ascii=False))
        Path("artifacts/lab/doc-handoff.json").write_text(json.dumps(answers,ensure_ascii=False,indent=2),"utf8")
    print("Three credentials, restart, repeated claim/receipt, expired TLS and revocation passed")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp),sys.argv[1:]==["--live"])
