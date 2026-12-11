"""
SoilPilot – Baramati Cadastral Boundary Alignment & Verification
Master Pipeline Orchestrator
Executes Modules 1 through 4 sequentially and produces Phase 9 Dashboard.
"""

import os
import sys
import subprocess
import time

workspace = r"C:\Users\Admin\Desktop\gat data"
pipeline_dir = os.path.join(workspace, "SoilPilot_Pune_District_Data", "04_Audited_Master_Baramati")

scripts = [
    ("Module 1: Landholder Verification Excel", "01_generate_landholder_verification_excel.py"),
    ("Module 2: Boundary Discrepancy Assessment Excel", "02_generate_discrepancy_report_excel.py"),
    ("Module 3: Master KML, KMZ, and GeoPackage Deliverables", "03_generate_master_kml_kmz_gpkg.py"),
    ("Module 4: Master PDF Audit Reports", "04_generate_pdf_audit_reports.py")
]

def main():
    t_start = time.time()
    print("=" * 80)
    print("      SOILPILOT MASTER BARAMATI AUDIT & DELIVERABLE PIPELINE")
    print("=" * 80)
    
    for title, script_name in scripts:
        script_path = os.path.join(pipeline_dir, script_name)
        print(f"\n>>> Running: {title} ({script_name}) ...")
        t0 = time.time()
        res = subprocess.run([sys.executable, script_path], capture_output=True, text=True, cwd=workspace)
        print(res.stdout)
        if res.returncode != 0:
            print(f"ERROR in {script_name}:\n{res.stderr}")
            sys.exit(1)
        print(f"--- Completed in {time.time() - t0:.2f} seconds ---")
        
    total_time = time.time() - t_start
    print("\n" + "=" * 80)
    print(f"  ALL MASTER BARAMATI MODULES COMPLETED SUCCESSFULLY IN {total_time:.2f}s!")
    print("=" * 80)

if __name__ == "__main__":
    main()
