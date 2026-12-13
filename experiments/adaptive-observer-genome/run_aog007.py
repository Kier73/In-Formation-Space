from pathlib import Path
from aog007 import main
if __name__=="__main__":
 output=Path(__file__).parent/"results"/"aog007.json"
 main(str(output)); print(f"Wrote {output}")
