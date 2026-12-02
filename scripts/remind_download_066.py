"""Download selected ReMIND series (no US) for one patient via tcia_utils/NBIA.
usage: python scripts/remind_download.py ReMIND-013"""
import sys, os, re, pandas as pd
from tcia_utils import nbia
pid = sys.argv[1]
root = "data/ReMIND"
m = pd.read_excel(f"{root}/ReMIND-Manifest-Sept-2023-nbia-digest.xlsx", sheet_name=0)
d = m[(m["Patient ID"] == pid) & (m["Modality"] != "US") & ~((m["Study Description"]=="Preop") & (m["Series Description"]=="2D_AX_T2_BLADE"))]
for _, r in d.iterrows():
    desc = re.sub(r"[^A-Za-z0-9_.-]+", "_", r["Series Description"]).strip("_")
    folder = f"{root}/dicom/{pid}/{r['Study Description']}_{r['Modality']}_{desc}"
    if os.path.isdir(folder) and os.listdir(folder):
        continue
    nbia.downloadSeries([r["Series Instance UID"]], input_type="list", path=f"{root}/dicom/{pid}/_tmp")
    tmp = f"{root}/dicom/{pid}/_tmp/{r['Series Instance UID']}"
    os.rename(tmp, folder)
    print("done", folder)
