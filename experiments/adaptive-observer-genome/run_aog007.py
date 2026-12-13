import json
from pathlib import Path
from aog007 import main
if __name__=="__main__":
 output=Path(__file__).parent/"results"/"aog007.json"
 report=main(str(output))
 print(json.dumps(report,indent=2,sort_keys=True))
 print(f"Wrote {output}")
