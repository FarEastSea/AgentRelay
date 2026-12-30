"""Synthetic end-to-end API fixture. Use only with a disposable isolated test world."""
import ssl

import httpx


def exercise(origin,ca,owner):
    with httpx.Client(base_url=origin,verify=ssl.create_default_context(cafile=str(ca)),
                      trust_env=False,timeout=30) as client:
        def call(path,token,data=None,expected=200):
            response=client.request("GET" if data is None else "POST","/api/"+path,
                headers={"Authorization":"Bearer "+token},json=data)
            if response.status_code!=expected:
                raise AssertionError((path,response.status_code,expected))
            return response.json() if expected==200 else None
        assert call("health",owner)=={"ok":True}
        code=call("codes",owner,dict(name="Phone",mobile=True,rights=27))["code"]
        mobile=call("mobile",owner,dict(code=code))["token"]
        call("mobile",owner,dict(code=code),403)
        call("claim",mobile,{},403)
        call("state",mobile,expected=403)
        agents=[]
        for name,kind in [("Author","antigravity"),("Reviewer","codex")]:
            code=call("codes",owner,dict(name=name))["code"]
            agents.append(call("pair",owner,dict(code=code,members={name:kind}))["token"])
        def tasks():
            return call("mobile/tasks",mobile)
        ids={m["name"]:m["id"] for m in tasks()["members"]}
        submit=dict(key="first-task",people=[ids["Author"],ids["Reviewer"]],text="Review the fixture")
        wid=call("mobile/tasks",mobile,submit)["id"]
        assert call("mobile/tasks",mobile,submit)["id"]==wid
        url="mobile/tasks/"+wid
        for i in range(2):
            for step,worker in enumerate(agents):
                job=call("claim",worker,{})
                assert job["id"]==wid and job["step"]==step
                assert job["feedback"]==("more tests" if i else "")
                output=dict(id=wid,lease=job["lease"],result=f"round {i} step {step}")
                call("finish",worker,output)
                call("finish",worker,output)
            task=tasks()["tasks"][0]
            assert task["state"]=="delivered"
            decision=dict(action="accept",version=task["version"]) if i else dict(
                action="revise",version=task["version"],feedback="more tests")
            call(url,mobile,decision)
            call(url,mobile,decision,409)
        assert tasks()["tasks"][0]["state"]=="accepted"
        assert len(call(url,mobile))==5
        device=next(d for d in call("state",owner)["devices"] if d["mobile"])
        call("access/"+device["id"],owner,dict(rights=9,revision=device["revision"]))
        call("mobile/tasks",mobile,submit,403)
        call("revoke/"+device["id"],owner,{})
        call(url,mobile,expected=403)
        print("HTTPS: two synthetic workers, revision, duplicate delivery, acceptance and revocation OK")
