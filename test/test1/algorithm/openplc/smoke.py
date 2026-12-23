"""Rebuild the frame counter probe used for bring-up. No study inputs."""
from pathlib import Path
import subprocess
here=Path(__file__).resolve().parent
folder=here/'.work/smoke'
folder.mkdir(exist_ok=True,parents=True)
program="""PROGRAM ACMain
VAR
SeqIn AT %IW0 : INT;
HiIn AT %IW1 : INT;
ValueIn AT %IW2 : INT;
SeqOut AT %QW0 : INT;
HiOut AT %QW1 : INT;
ValueOut AT %QW2 : INT;
END_VAR
IF SeqIn <> SeqOut OR HiIn <> HiOut THEN
   ValueOut := ValueIn + 1;
   SeqOut := SeqIn;
   HiOut := HiIn;
END_IF;
END_PROGRAM

CONFIGURATION Config0
  RESOURCE Res0 ON PLC
    TASK Control(INTERVAL := T#5ms, PRIORITY := 1);
    PROGRAM MainInst WITH Control : ACMain;
  END_RESOURCE
END_CONFIGURATION
"""
(folder/'program.st').write_bytes(program.encode())
subprocess.run(['node','plc/compile.mjs',folder],cwd=here,check=True)
