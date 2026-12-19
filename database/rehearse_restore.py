"""Rehearse a synthetic 0010 backup, restore and 0018 upgrade on loopback."""
import os, secrets, socket, subprocess, tempfile
from pathlib import Path
from validate_migrations_0001_0016 import BIN, STUB, ORDERED_MIGRATIONS, MIGRATIONS_DIR, RUNTIME_TESTS

def run():
    with tempfile.TemporaryDirectory(prefix="cm-restore-") as tmp:
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port=str(s.getsockname()[1])
        env={k:v for k,v in os.environ.items() if not k.upper().startswith("PG")}
        env.update(PGHOST="127.0.0.1",PGUSER="design_admin",PGPORT=port,PGPASSWORD=secrets.token_urlsafe(32),PGDATABASE="postgres")
        Path(tmp,"pw").write_text(env["PGPASSWORD"]+"\n")
        def execute(tool,*args,data=None):
            print(tool,flush=True)
            if tool=="pg_ctl":
                with open(Path(tmp)/"pg_ctl_wrap.log","ab") as logf:
                    return subprocess.run([BIN/(tool+(".exe" if os.name=="nt" else "")),*args],cwd=tmp,env=env,input=data,stdout=logf,stderr=logf,check=True,timeout=100)
            return subprocess.run([BIN/(tool+(".exe" if os.name=="nt" else "")),*args],cwd=tmp,env=env,input=data,text=True,capture_output=True,check=True,timeout=100).stdout
        def sql(body):
            return execute("psql","-X","-w","-qAt","-v","ON_ERROR_STOP=1","-1","-f","-",data=body).strip()
        execute("initdb","-D","db","-U","design_admin","--auth=scram-sha-256","--pwfile=pw","--locale=C","-E","UTF8")
        execute("pg_ctl","-D","db","-l","local.log","-o",f"-h 127.0.0.1 -p {port}","-w","start")
        try:
            chunks=[(MIGRATIONS_DIR/name).read_text(encoding="utf-8-sig") for name in ORDERED_MIGRATIONS]
            sql(STUB+"\n"+"\n".join(chunks[:12])+"\ninsert into auth.users values(gen_random_uuid(),'legacy@example.com','{}');")
            execute("pg_dump","-Fc","-f","snapshot.dump")
            execute("createdb","restored")
            execute("pg_restore","-e","-d","restored","snapshot.dump")
            env["PGDATABASE"]="restored"
            check="select count(*) from auth.users where email='legacy@example.com';"
            assert sql(check)=="1"
            sql("\n".join(chunks[12:]))
            assert sql(check)=="1"
            sql(RUNTIME_TESTS)
            print("PASS backup restore upgrade and runtime checks")
        finally:
            execute("pg_ctl","-D","db","-m","fast","-w","stop")

if __name__=="__main__":
    run()

