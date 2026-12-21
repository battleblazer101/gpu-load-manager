import argparse,json,sys
from pathlib import Path
from .policy import example,validate
from .sensors import Sensors
from .supervisor import run,guardian

def main():
    p=argparse.ArgumentParser(prog="gpu-load-manager")
    sp=p.add_subparsers(dest="action",required=True)
    sp.add_parser("discover")
    z=sp.add_parser("analyze");z.add_argument("run",type=Path)
    e=sp.add_parser("example-config");e.add_argument("file",type=Path)
    v=sp.add_parser("validate");v.add_argument("config",type=Path)
    r=sp.add_parser("run");r.add_argument("--config",required=True,type=Path);r.add_argument("--cwd",required=True,type=Path);r.add_argument("--results",required=True,type=Path);r.add_argument("--output-dir",type=Path);r.add_argument("command",nargs=argparse.REMAINDER)
    i=sp.add_parser("interactive");i.add_argument("--config",required=True,type=Path);i.add_argument("--cwd",required=True,type=Path);i.add_argument("--results",required=True,type=Path);i.add_argument("--output-dir",type=Path);i.add_argument("--framework",required=True,choices=["torch","tensorflow"]);i.add_argument("--timeout-s",type=int,default=86400);i.add_argument("--confirm-exclusive-reset",action="store_true");i.add_argument("--confirm-reviewed-rearm",action="store_true");i.add_argument("command",nargs=argparse.REMAINDER)
    q=sp.add_parser("campaign");q.add_argument("--config",required=True,type=Path);q.add_argument("--jobs",required=True,type=Path);q.add_argument("--results",required=True,type=Path);q.add_argument("--confirm-exclusive-reset",action="store_true");q.add_argument("--confirm-reviewed-rearm",action="store_true")
    g=sp.add_parser("_guardian");g.add_argument("root",type=Path);g.add_argument("pgid",type=int);g.add_argument("fd",type=int)
    a=p.parse_args()
    if a.action=="_guardian":return guardian(a.root,a.pgid,a.fd)
    if a.action=="example-config":
        with a.file.open("x") as f:json.dump(example(),f,indent=2)
        return 0
    if a.action=="analyze":
        from .analysis import summarize,campaign_summary
        print(json.dumps(campaign_summary(a.run) if (a.run/"jobs.json").exists() else summarize(a.run),indent=2));return 0
    s=Sensors()
    if a.action=="discover":
        t,res,crit,raw,alarms=s.read()
        print(json.dumps(dict(temperatures=t,resources=res,critical=crit,paths=raw,alarms=alarms),indent=2))
        return 0
    c=validate(json.loads(a.config.read_text()))
    if a.action=="validate":
        s.read();print("Configuration and live sensors validated; GPU execution not validated");return 0
    if a.action=="campaign":
        from .campaign import run_campaign
        return run_campaign(c,s,json.loads(a.jobs.read_text()),a.results,confirm=a.confirm_exclusive_reset,rearm=a.confirm_reviewed_rearm)
    cmd=a.command[1:] if a.command and a.command[0]=="--" else a.command
    if not cmd:p.error("Missing application command")
    if not Path(cmd[0]).is_absolute():p.error("Use absolute interpreter/executable path")
    if a.action=="interactive":
        from .campaign import run_campaign
        job=dict(id="INTERACTIVE",framework=a.framework,command=cmd,cwd=str(a.cwd.resolve()),timeout_s=a.timeout_s,interactive=True)
        if a.output_dir:job["output_dir"]=str(a.output_dir.resolve())
        return run_campaign(c,s,[job],a.results,confirm=a.confirm_exclusive_reset,rearm=a.confirm_reviewed_rearm)
    return run(c,s,cmd,a.cwd,a.results,a.output_dir)

if __name__=="__main__":sys.exit(main())
