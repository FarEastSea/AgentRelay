"""Health check over loopback with the deployed server certificate and real DNS name."""
import argparse
import http.client
import json
import os
import socket
import ssl
from pathlib import Path


def check(name,ca,port=8765):
    ctx=ssl.create_default_context(cafile=str(ca))
    ctx.verify_flags|=ssl.VERIFY_X509_PARTIAL_CHAIN
    client=http.client.HTTPSConnection(name,port,context=ctx,timeout=5)
    with socket.create_connection(("127.0.0.1",port),timeout=5) as raw:
        client.sock=ctx.wrap_socket(raw,server_hostname=name)
        try:
            client.request("GET","/api/health")
            response=client.getresponse()
            if response.status!=200 or json.loads(response.read(1024))!={"ok":True}:
                raise RuntimeError("Unhealthy coordinator")
        finally:
            client.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--ca",type=Path,default=Path("/tls/cert.pem"))
    parser.add_argument("--name",default=os.getenv("OFFICE_TLS_NAME","localhost"))
    parser.add_argument("--port",type=int,default=8765)
    args=parser.parse_args()
    check(args.name,args.ca,args.port)
