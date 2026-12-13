"""Child process holds a durable checkpoint at the committed/unpublished cut."""
import json,sys,time
from pathlib import Path
from aog007 import new_session,source_fixture,pin_source,observe_field,derive,commit_operation,checkpoint_envelope,save_checkpoint
if __name__=="__main__":
 cp,marker=Path(sys.argv[1]),Path(sys.argv[2])
 src=source_fixture("r1"); s=new_session(); pin_source(s,src)
 receipts=[observe_field(s,src,f)["receipt"] for f in ("a","b","c")]
 committed=commit_operation(s,derive(s,"parity_abc",receipts))
 env=checkpoint_envelope(s); save_checkpoint(cp,env)
 marker.write_text(json.dumps({"phase":"committed_before_publication","operation_id":committed["result"]["operation_id"],"checkpoint_digest":env["digest"]}))
 while True: time.sleep(1)
