import copy
import http.client
import json
import socket
import threading
import unittest
from unittest.mock import patch
import preflight
import server
from test_pilot import sample

class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.http = server.BoundedServer(("127.0.0.1",0),server.Handler,max_workers=4,rate_limit=60)
        self.port = self.http.server_address[1]
        self.thread = threading.Thread(target=self.http.serve_forever,daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()

    def raw(self, lines, body=b""):
        with socket.create_connection(("127.0.0.1",self.port),timeout=3) as sock:
            sock.sendall(("\r\n".join(lines)+"\r\n\r\n").encode()+body)
            sock.shutdown(socket.SHUT_WR)
            output=b""
            while True:
                block=sock.recv(8192)
                if not block: break
                output+=block
            return output

    def request(self, raw, extra=(), host=True, origin=True):
        headers=["POST /api/feedback HTTP/1.1"]
        if host: headers.append(f"Host: 127.0.0.1:{self.port}")
        if origin: headers.append(f"Origin: http://127.0.0.1:{self.port}")
        headers+=["Content-Type: application/json",f"Content-Length: {len(raw)}",*extra]
        return self.raw(headers,raw)

    def test_strict_json(self):
        for raw in (b'{"rating":1,"rating":5}',b'{"x":NaN}',b'{"x":Infinity}',b'[]',b'{"x":"\xff"}',b'{"x":'+b'['*2000+b']'*2000+b'}'):
            with self.subTest(raw=raw[:20]):
                with self.assertRaises(ValueError):
                    server.strict_json(raw)

    def test_duplicate_headers_and_forwarding(self):
        data=json.dumps(sample()).encode()
        extra_cases=([f"Host: 127.0.0.1:{self.port}"],[f"Origin: http://127.0.0.1:{self.port}"],["X-Forwarded-For: 127.0.0.1"],["Forwarded: for=127.0.0.1"],["Sec-Fetch-Site: same-origin","Sec-Fetch-Site: cross-site"])
        for extra in extra_cases:
            self.assertIn(b" 403 ",self.request(data,extra).split(b"\r\n")[0])
        self.assertIn(b" 403 ",self.request(data,host=False).split(b"\r\n")[0])
        self.assertIn(b" 403 ",self.request(data,origin=False).split(b"\r\n")[0])

    def test_ambiguous_framing(self):
        data=json.dumps(sample()).encode()
        for extra in ([f"Content-Length: {len(data)}"],["Transfer-Encoding: chunked"],["Content-Encoding: gzip"],["Content-Type: text/plain"]):
            self.assertIn(b" 400 ",self.request(data,extra).split(b"\r\n")[0])
        self.assertIn(b" 400 ",self.request(b'{"rating":1,"rating":5}').split(b"\r\n")[0])

    def test_truncated_body(self):
        lines=["POST /api/feedback HTTP/1.1",f"Host: 127.0.0.1:{self.port}",f"Origin: http://127.0.0.1:{self.port}","Content-Type: application/json","Content-Length: 100"]
        self.assertIn(b" 400 ",self.raw(lines,b"{}").split(b"\r\n")[0])

    def test_rate_budget_and_retry(self):
        now=[0.0]
        self.http.budget=server.RateBudget(limit=2,window=10,clock=lambda:now[0])
        data=json.dumps(sample()).encode()
        self.assertIn(b" 200 ",self.request(data).split(b"\r\n")[0])
        self.assertIn(b" 200 ",self.request(data).split(b"\r\n")[0])
        denied=self.request(data)
        self.assertIn(b" 429 ",denied.split(b"\r\n")[0])
        self.assertIn(b"Retry-After: 10",denied)
        self.assertEqual(len(self.http.budget.hits),2)
        now[0]=10.0
        self.assertIn(b" 200 ",self.request(data).split(b"\r\n")[0])

    def test_worker_limit(self):
        # Exhaust the admission semaphore deterministically, without timing-based attacks.
        for _ in range(4): self.assertTrue(self.http.slots.acquire(False))
        try:
            with socket.create_connection(("127.0.0.1",self.port),timeout=3) as sock:
                denied=sock.recv(4096)
            self.assertIn(b"503 Service Unavailable",denied)
        finally:
            for _ in range(4): self.http.slots.release()
        self.assertIn(b" 200 ",self.request(json.dumps(sample()).encode()).split(b"\r\n")[0])

    def test_security_headers(self):
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=3)
        try:
            conn.request("GET","/feedback")
            r=conn.getresponse();r.read()
            self.assertEqual(r.getheader("Server"),"GuestPulse-local")
            self.assertEqual(r.getheader("Connection"),"close")
            self.assertEqual(r.getheader("Permissions-Policy"),"camera=(), microphone=(), geolocation=()")
            self.assertEqual(r.getheader("Cache-Control"),"no-store")
        finally: conn.close()

    def test_upstream_size_and_shape(self):
        class Fake:
            status=201
            def __init__(self,body):self.body=body
            def read(self,n):return self.body[:n]
            def __enter__(self):return self
            def __exit__(self,*args):pass
        with patch("server.urllib.request.build_opener") as build:
            build.return_value.open.return_value=Fake(b'{"status":"processed"}')
            self.assertEqual(server.forward({}, "fixture-secret", 5678),"processed")
            for raw in (b'[]',b'{"status":"processed","status":"processed"}',b'x'*(server.MAX_UPSTREAM+1)):
                build.return_value.open.return_value=Fake(raw)
                with self.assertRaises(ValueError):server.forward({},"fixture-secret",5678)

def config():
    p1,p2,p3,k=("a"*32,"b"*32,"c"*32,"d"*32)
    return {"services":{
        "postgres":{"image":"postgres:17-alpine","ports":[{"host_ip":"127.0.0.1","target":5432}],"environment":{"POSTGRES_PASSWORD":p1,"N8N_DB_PASSWORD":p2,"GUESTPULSE_APP_PASSWORD":p3,"POSTGRES_USER":"postgres","GUESTPULSE_APP_USER":"guestpulse_app","GUESTPULSE_DB_NAME":"guestpulse"}},
        "n8n":{"image":"docker.n8n.io/n8nio/n8n:3.7.6","ports":[{"host_ip":"127.0.0.1","target":5678}],"environment":{"N8N_ENCRYPTION_KEY":k,"DB_POSTGRESDB_PASSWORD":p2,"DB_POSTGRESDB_USER":"n8n_app","DB_POSTGRESDB_DATABASE":"n8n","N8N_HOST":"localhost","N8N_BLOCK_ENV_ACCESS_IN_NODE":"true","N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS":"true","EXECUTIONS_DATA_PRUNE":"true","N8N_DIAGNOSTICS_ENABLED":"false","EXECUTIONS_DATA_MAX_AGE":"168","EXECUTIONS_DATA_SAVE_ON_SUCCESS":"none","EXECUTIONS_DATA_SAVE_ON_ERROR":"none","EXECUTIONS_DATA_SAVE_MANUAL_EXECUTIONS":"false","EXECUTIONS_DATA_SAVE_ON_PROGRESS":"false"}},
        "mailpit":{"image":"axllent/mailpit:latest","ports":[{"host_ip":"127.0.0.1","target":8025}]}
    }}

def workflows():
    return {name: {"settings": dict(preflight.EXECUTION_SETTINGS)}
            for name in preflight.WORKFLOW_NAMES}

class PreflightTests(unittest.TestCase):
    def test_valid_local_config_warns_of_remaining_gaps(self):
        errors,warnings=preflight.inspect(config(),workflows())
        self.assertEqual(errors,[])
        self.assertTrue(any("historical payloads" in w for w in warnings))
        self.assertTrue(any("floating" in w for w in warnings))

    def test_execution_environment_fails_closed(self):
        for key, expected in preflight.EXECUTION_ENV.items():
            for wrong in (None, "all" if expected == "none" else "true"):
                with self.subTest(key=key, wrong=wrong):
                    c=config(); env=c["services"]["n8n"]["environment"]
                    if wrong is None: env.pop(key)
                    else: env[key]=wrong
                    errors,_=preflight.inspect(c,workflows())
                    self.assertTrue(any(key in e for e in errors))
            c=config(); c["services"]["n8n"]["environment"][key+"_FILE"]="/secret/path"
            errors,_=preflight.inspect(c,workflows())
            self.assertTrue(any(key+"_FILE" in e for e in errors))
            self.assertNotIn("/secret/path", " ".join(errors))

    def test_all_exports_fail_closed(self):
        for name in preflight.WORKFLOW_NAMES:
            for key, expected in preflight.EXECUTION_SETTINGS.items():
                for wrong in (None, "all" if type(expected) is str else True,
                              False if type(expected) is str else 0):
                    with self.subTest(name=name,key=key,wrong=wrong):
                        w=workflows()
                        if wrong is None: w[name]["settings"].pop(key)
                        else: w[name]["settings"][key]=wrong
                        errors,_=preflight.inspect(config(),w)
                        self.assertTrue(any(name in e and key in e for e in errors))
            w=workflows(); w.pop(name)
            errors,_=preflight.inspect(config(),w)
            self.assertTrue(any(name in e for e in errors))

    def test_actual_repository_exports(self):
        from pathlib import Path
        root=Path(__file__).resolve().parents[1]
        w={name:json.loads((root/"workflows"/name).read_text(encoding="utf-8"))
           for name in preflight.WORKFLOW_NAMES}
        errors,_=preflight.inspect(config(),w)
        self.assertEqual(errors,[])

    def test_unsafe_config(self):
        c=config()
        c["services"]["n8n"]["ports"][0]["host_ip"]="0.0.0.0"
        c["services"]["n8n"]["image"]="n8n:stable"
        c["services"]["n8n"]["privileged"]=True
        c["services"]["n8n"]["volumes"]=[{"source":"/var/run/docker.sock","target":"/sock"}]
        c["services"]["n8n"]["environment"]["N8N_ENCRYPTION_KEY"]="REPLACE_WITH_LONG_SECRET_VALUE"
        c["services"]["n8n"]["environment"]["EXECUTIONS_DATA_PRUNE"]="false"
        errors,warnings=preflight.inspect(c,workflows())
        for expected in ("loopback","pin an explicit","privileged","Docker socket","placeholder","PRUNE"):
            self.assertTrue(any(expected in e for e in errors),expected)
        self.assertNotIn("REPLACE_WITH_LONG_SECRET_VALUE"," ".join(errors+warnings))

    def test_shared_secrets_and_databases_rejected(self):
        c=config(); n=c["services"]["n8n"]["environment"];p=c["services"]["postgres"]["environment"]
        n["N8N_ENCRYPTION_KEY"]=p["POSTGRES_PASSWORD"];n["DB_POSTGRESDB_DATABASE"]="guestpulse";n["DB_POSTGRESDB_USER"]="postgres"
        errors,_=preflight.inspect(c,workflows())
        for word in ("distinct","separate","non-superuser"):
            self.assertTrue(any(word in e for e in errors))

if __name__=="__main__":unittest.main()
