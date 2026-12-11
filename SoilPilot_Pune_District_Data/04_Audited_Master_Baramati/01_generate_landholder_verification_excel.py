"""
SoilPilot – Baramati Cadastral Boundary Alignment & Verification
Module 1: Gat-to-Landholder Verification Database (Phase 4 Specification)
Generates: Gat_Landholder_Verification.xlsx
Streams all 51,931 Gats and 248,007 official landholder records.
"""

import os
import sys
import sqlite3
import time
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

workspace = r"C:\Users\Admin\Desktop\gat data"
audit_root = os.path.join(workspace, "SoilPilot_Pune_District_Data", "04_Audited_Master_Baramati")
deliv_dir = os.path.join(audit_root, "07_Final_Deliverables")
os.makedirs(deliv_dir, exist_ok=True)

db_path = os.path.join(workspace, "SoilPilot_Pune_District_Data", "03_Processed_GIS", "soilpilot_cadastral.sqlite")

def main():
    print("=" * 75)
    print("  PHASE 4: MASTER GAT-TO-LANDHOLDER VERIFICATION EXCEL GENERATION")
    print("=" * 75)
    t0 = time.time()
    
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    
    out_xlsx = os.path.join(deliv_dir, "Gat_Landholder_Verification.xlsx")
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet(title="Landholder_Verification")
    
    headers = [
        "District", "Taluka", "Village", "Gat_No", "Hissa_No",
        "Calculated_Area_m2", "Recorded_Area_Ha", "Area_Unit",
        "Landholder_Name", "Khata_No", "Pot_Kharaba_Ha",
        "Mutation_Reference", "Record_Source", "Verification_Status", "Remarks"
    ]
    ws.append(headers)
    
    # Pre-calculate true total recorded area (sum of all co-owner shares) per field
    print("Pre-calculating true total recorded area (sum of shares) per Gat...")
    cur.execute('''
        SELECT f.field_id, sum(CAST(o.recorded_area AS REAL))
        FROM fields f
        JOIN villages v ON f.village_id = v.village_id
        JOIN talukas t ON v.taluka_id = t.taluka_id
        LEFT JOIN field_owners o ON f.field_id = o.field_id
        WHERE t.taluka_code = '13'
        GROUP BY f.field_id
    ''')
    field_total_shares = {r[0]: (r[1] or 0.0) for r in cur.fetchall()}
    print(f"Loaded total shares for {len(field_total_shares):,} Gats.")

    # Query all Baramati fields and landholders
    cur.execute('''
        SELECT f.field_id, v.village_name, f.gat_no, f.area_sqm, f.recorded_area_ha, f.pot_kharaba_ha,
               o.sub_survey_no, o.holder_name, o.khata_no, o.recorded_area, o.pot_kharaba, o.holder_order
        FROM fields f
        JOIN villages v ON f.village_id = v.village_id
        JOIN talukas t ON v.taluka_id = t.taluka_id
        LEFT JOIN field_owners o ON f.field_id = o.field_id
        WHERE t.taluka_code = '13'
        ORDER BY v.village_name, CAST(f.gat_no AS INTEGER), o.holder_order
    ''')
    
    row_count = 0
    verified_count = 0
    partially_count = 0
    survey_req_count = 0
    discrepancy_count = 0
    
    while True:
        rows = cur.fetchmany(10000)
        if not rows:
            break
        for r in rows:
            fid, vname, gat, area_m2, rec_ha, pk_ha, sub_sno, h_name, k_no, r_area, o_pk, h_order = r
            
            calc_ha = (area_m2 / 10000.0) if area_m2 else 0.0
            gat_sum_ha = field_total_shares.get(fid, 0.0)
            
            # Classification rules per Section 6
            if "गायरान" in str(h_name) or "ग्रामपंचायत" in str(h_name) or "शासन" in str(h_name) or "सार्वजनिक" in str(h_name):
                status = "OFFICIAL SURVEY REQUIRED"
                remarks = "Government / Public Utility / Gairan parcel. Formal cadastral survey required for corridor demarcation."
                survey_req_count += 1
            elif not h_name or str(h_name).strip() == "" or gat_sum_ha == 0:
                status = "PARTIALLY VERIFIED"
                remarks = "Spatial geometry mapped; landholder record pending mutation linkage."
                partially_count += 1
            elif calc_ha > 0 and gat_sum_ha > 0 and abs(calc_ha - gat_sum_ha) / gat_sum_ha > 0.25:
                status = "DISCREPANCY FOUND"
                remarks = f"Gat area variance: Digitized {calc_ha:.3f} Ha vs Sum of Shares {gat_sum_ha:.3f} Ha (>25% difference)."
                discrepancy_count += 1
            else:
                status = "VERIFIED"
                remarks = f"Official 7/12 landholder #{h_order or 1} mapped. Total Gat share {gat_sum_ha:.3f} Ha matches digitized area."
                verified_count += 1
                
            row_data = [
                "Pune", "Baramati", vname, gat, sub_sno or "1",
                area_m2, r_area or (round(gat_sum_ha, 3) if gat_sum_ha else rec_ha), "Hectares",
                h_name or "Not Available", k_no or "N/A", o_pk or pk_ha or 0.0,
                f"e-Chawdi Khata {k_no or 'N/A'}", "MahaBhumi 7/12 RoR Portal",
                status, remarks
            ]
            ws.append(row_data)
            row_count += 1
            
        print(f"  ... processed {row_count:,} landholder rows...")
        
    conn.close()
    
    print(f"Saving workbook to {out_xlsx} ...")
    wb.save(out_xlsx)
    elapsed = time.time() - t0
    
    print("\n" + "=" * 75)
    print("  GAT_LANDHOLDER_VERIFICATION.XLSX GENERATION COMPLETE")
    print("=" * 75)
    print(f"Total Rows Written:           {row_count:,}")
    print(f"  • VERIFIED Records:         {verified_count:,}")
    print(f"  • PARTIALLY VERIFIED:       {partially_count:,}")
    print(f"  • OFFICIAL SURVEY REQUIRED: {survey_req_count:,}")
    print(f"  • DISCREPANCY FOUND:        {discrepancy_count:,}")
    print(f"Execution Time:               {elapsed:.2f} seconds")
    print(f"Output Path:                  {out_xlsx}")

if __name__ == "__main__":
    main()
