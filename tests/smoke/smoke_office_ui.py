import os, tempfile, subprocess,sys,time,json,secrets,threading,socket
import uvicorn
from office import create_app,write_private
from pathlib import Path
from office_store import Board
with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)
    jobs=[]
    stop=threading.Event()
    db=Board(folder/"office.sqlite3")
    if "--report" in sys.argv:
        from initiative import Studio
        report=json.loads(Path(sys.argv[sys.argv.index("--report")+1]).read_text("utf8"))
        assert report["status"]=="ended" and not report["busy"]
        studio=Studio(db)
        token=db.pair(db.pair_code("本机 CLI"),{n:n for n in report["clients"]})
        with db.tx() as conn:
            report["ids"]={x["client"]:x["id"] for x in conn.execute("SELECT * FROM members")}
            report["device"]=db.device(conn,token)
            report["ticket"]=None
            Studio.save(conn,report)
            for p in report["projects"]:
                conn.execute("INSERT INTO creations VALUES(?,?,?)",(p["id"],time.time(),json.dumps(p)))
    elif "--ten" in sys.argv:
        db.pair(db.pair_code("Desk"),{"M"+str(i):"codex" for i in range(10)})
    else:
        desk=db.pair(db.pair_code("Desk"),{"Alex":"codex","Luna":"antigravity","Nova":"workbuddy"})
        if "--circle" in sys.argv:
            from initiative import Studio
            studio=Studio(db)
            studio.change("start",desk,["codex","antigravity"],mode="living",social=True)
            for msg in [dict(message="去喝咖啡",place="cafe",pin="试试冷萃"),dict(message="我也来了",place="cafe",reply=1)]:
                with db.tx() as conn:
                    s=studio.read(conn)
                    s["due"]=0
                    studio.save(conn,s)
                ticket,p=studio.take()
                studio.finish(ticket,json.dumps(msg))
            studio.change("pause")
        if "--shared" in sys.argv:
            import threading
            def simulate_project():
                for _ in range(360):
                    if stop.wait(.3):return
                    if not db.path.exists():return
                    job=db.claim(desk,projects=True)
                    if job and job["project"]:
                        data=job["project"]
                        assert set(data["files"])=={"main.py","verify.py"}
                        review=bool(job["step"])
                        report=dict(base=data["head"],changes={} if review else {"main.py":"value = 42"},
                            decision="approve" if review else "submit",test=dict(code=0,output="OK"))
                        db.finish(desk,job["id"],job["lease"],"已完成测试",project=report)
                        if review:return
            jobs.append(threading.Thread(target=simulate_project,daemon=True))
        if "--phone" in sys.argv:
            import threading
            def simulate():
                for _ in range(480):
                    if stop.wait(.25):return
                    if not db.path.exists():
                        return
                    job=db.claim(desk)
                    if job and job["goal"]=="触屏派单测试":
                        revised=job["feedback"]=="补充回归测试"
                        db.finish(desk,job["id"],job["lease"],"已补充回归测试" if revised else "第一版交付")
                        if revised:
                            return
            jobs.append(threading.Thread(target=simulate,daemon=True))
    owner=secrets.token_urlsafe(32)
    write_private(folder/"owner.json",owner)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        address="http://127.0.0.1:"+str(sock.getsockname()[1])
        app=create_app(db,owner,local=True)
        server=uvicorn.Server(uvicorn.Config(app,log_level="error",proxy_headers=False))
        task=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        task.start()
        try:
            for _ in range(160):
                if not task.is_alive():raise RuntimeError("server unavailable")
                if server.started:break
                time.sleep(.2)
            else:raise RuntimeError("server timed out")
            for job in jobs:job.start()
            subprocess.run(["node","../tests/smoke/smoke.mjs",tmp,*sys.argv[1:]],cwd="studio",check=True,
                           env=dict(os.environ,OFFICE_TEST_ORIGIN=address),timeout=150)
        finally:
            stop.set()
            server.should_exit=True
            for job in jobs:
                if job.ident:job.join(10)
            task.join(30)
            assert not task.is_alive() and not any(job.is_alive() for job in jobs)
