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
    g=sp.add_parser("_guardian");g.add_argument("root",type=Path);g.add_argument("pgid",type=int);g.add_argument("fd",type=int)
    a=p.parse_args()
    if a.action=="_guardian":return guardian(a.root,a.pgid,a.fd)
    if a.action=="example-config":
        with a.file.open("x") as f:json.dump(example(),f,indent=2)
        return 0
    if a.action=="analyze":
        from .analysis import summarize
        print(json.dumps(summarize(a.run),indent=2));return 0
    s=Sensors()
    if a.action=="discover":
        t,res,crit,raw,alarms=s.read()
        print(json.dumps(dict(temperatures=t,resources=res,critical=crit,paths=raw,alarms=alarms),indent=2))
        return 0
    c=validate(json.loads(a.config.read_text()))
    if a.action=="validate":
        s.read();print("Configuration and live sensors validated; GPU execution not validated");return 0
    cmd=a.command[1:] if a.command and a.command[0]=="--" else a.command
    if not cmd:p.error("Missing application command")
    if not Path(cmd[0]).is_absolute():p.error("Use absolute interpreter/executable path")
    return run(c,s,cmd,a.cwd,a.results,a.output_dir)

if __name__=="__main__":sys.exit(main())
