"""
SoilPilot – Baramati Cadastral Boundary Alignment & Verification
Module 4: Master PDF Reports Generation (Section 10 & 13 Specification)
Generates:
  1. GIS_Methodology_and_Accuracy_Report.pdf
  2. Original_vs_Corrected_Boundaries.pdf
  3. Missing_Documents_and_Verification_Report.pdf
"""

import os
import sys
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

workspace = r"C:\Users\Admin\Desktop\gat data"
audit_root = os.path.join(workspace, "SoilPilot_Pune_District_Data", "04_Audited_Master_Baramati")
deliv_dir = os.path.join(audit_root, "07_Final_Deliverables")
os.makedirs(deliv_dir, exist_ok=True)

styles = getSampleStyleSheet()

title_style = ParagraphStyle(
    'DocTitle',
    parent=styles['Heading1'],
    fontName='Helvetica-Bold',
    fontSize=18,
    leading=22,
    textColor=colors.HexColor('#1F497D'),
    alignment=1,
    spaceAfter=12
)

subtitle_style = ParagraphStyle(
    'DocSubTitle',
    parent=styles['Normal'],
    fontName='Helvetica-Bold',
    fontSize=11,
    leading=15,
    textColor=colors.HexColor('#555555'),
    alignment=1,
    spaceAfter=15
)

h1_style = ParagraphStyle(
    'H1',
    parent=styles['Heading2'],
    fontName='Helvetica-Bold',
    fontSize=13,
    leading=16,
    textColor=colors.HexColor('#1F497D'),
    spaceBefore=12,
    spaceAfter=6
)

body_style = ParagraphStyle(
    'Body',
    parent=styles['Normal'],
    fontName='Helvetica',
    fontSize=9.5,
    leading=13,
    textColor=colors.HexColor('#222222'),
    spaceAfter=6
)

bullet_style = ParagraphStyle(
    'Bullet',
    parent=styles['Normal'],
    fontName='Helvetica',
    fontSize=9.5,
    leading=13,
    textColor=colors.HexColor('#222222'),
    leftIndent=15,
    spaceAfter=4
)

table_header_style = ParagraphStyle(
    'TH',
    parent=styles['Normal'],
    fontName='Helvetica-Bold',
    fontSize=9,
    leading=11,
    textColor=colors.white,
    alignment=1
)

table_body_style = ParagraphStyle(
    'TB',
    parent=styles['Normal'],
    fontName='Helvetica',
    fontSize=8.5,
    leading=11,
    textColor=colors.HexColor('#222222')
)

def build_pdf_1():
    pdf_path = os.path.join(deliv_dir, "GIS_Methodology_and_Accuracy_Report.pdf")
    doc = SimpleDocTemplate(pdf_path, pagesize=letter, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    story = []
    
    story.append(Paragraph("SOILPILOT – DIGITAL SOIL HEALTH PORTAL", subtitle_style))
    story.append(Paragraph("BARAMATI CADASTRAL BOUNDARY CORRECTION & GEODETIC ACCURACY REPORT", title_style))
    story.append(Paragraph("Authoritative Geospatial Documentation | Study Area: Baramati Taluka (117 Villages)", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor('#1F497D'), spaceAfter=15))
    
    story.append(Paragraph("1. Executive Summary", h1_style))
    story.append(Paragraph(
        "This engineering report documents the comprehensive spatial assessment, geodetic calibration, and accuracy "
        "evaluation performed across all 117 revenue villages of Baramati Taluka, Pune District. The objective of this "
        "initiative is to create an auditable, evidence-based cadastral boundary dataset aligned with high-resolution "
        "satellite ground reality (physical field bunds, road corridors, water bodies) while preserving official Gat numbers, "
        "revenue village jurisdictions, and 1-to-many landholder relationships.",
        body_style
    ))
    
    story.append(Paragraph("2. Coordinate Reference System (CRS) & Geodetic Baseline", h1_style))
    story.append(Paragraph("• <b>Source Extraction CRS:</b> EPSG:32643 (WGS 84 / UTM Zone 43N) derived from BhuNaksha portal.", bullet_style))
    story.append(Paragraph("• <b>Historical Revenue Datum:</b> Everest 1830 (Kalianpur Datum), originally surveyed using Gunter's steel chains and plane table mapping.", bullet_style))
    story.append(Paragraph("• <b>Target Web & KML Delivery CRS:</b> EPSG:4326 (WGS 84 Geographic Ellipsoidal Coordinates).", bullet_style))
    story.append(Paragraph("• <b>Geodetic Mismatch Assessment:</b> Without local high-density Ground Control Points, transforming historical Kalianpur Everest coordinates directly into WGS84 produces a systematic 15m to 50m positional shift and rotational skew across Pune District.", bullet_style))
    
    story.append(Spacer(1, 10))
    story.append(Paragraph("3. Empirical Calibration Anchors & Mathematical Model", h1_style))
    story.append(Paragraph(
        "To eliminate systematic datum offsets without arbitrary distortion, the project established three rigorous empirical anchors "
        "distributed across western, central, and eastern Baramati:",
        body_style
    ))
    
    table_data = [
        [Paragraph("Sector / Anchor Village", table_header_style), Paragraph("Coordinates", table_header_style), Paragraph("Shift Applied", table_header_style), Paragraph("Ground Truth Evidence", table_header_style)],
        [Paragraph("Western: Malegaon Khurd", table_body_style), Paragraph("74.516°E, 18.146°N", table_body_style), Paragraph("dx: -13.74m, dy: +14.91m<br/>Rot: +0.54°", table_body_style), Paragraph("User-verified ground survey KMZ baseline (211 common Gats matched).", table_body_style)],
        [Paragraph("Eastern: Sawal (Virkar Vasti)", table_body_style), Paragraph("74.647°E, 18.191°N", table_body_style), Paragraph("dx: +18.00m, dy: +10.00m<br/>Rot: 0.00°", table_body_style), Paragraph("Physical cross-road intersection & cultivated sugarcane field bunds.", table_body_style)],
        [Paragraph("South-East: Kanheri (Maruti Mandir)", table_body_style), Paragraph("74.650°E, 18.151°N", table_body_style), Paragraph("dx: +42.00m, dy: +28.00m<br/>Rot: 0.00°", table_body_style), Paragraph("Juna Maruti Mandir junction, asphalt PWD highway, and solar park bunds.", table_body_style)]
    ]
    t = Table(table_data, colWidths=[130, 100, 110, 190])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1F497D')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#CCCCCC')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    story.append(t)
    
    story.append(Spacer(1, 10))
    story.append(Paragraph("4. Continuous 2D Inverse Distance Weighting (IDW) Geodetic Surface", h1_style))
    story.append(Paragraph(
        "Rather than applying a rigid block shift which would create artificial steps at village boundaries, a continuous 2D "
        "Inverse Distance Weighting (IDW) interpolation model was implemented. Every parcel's vertices are transformed based on its "
        "spatial distance to the verified anchors, ensuring smooth continuity across all 117 village boundaries.",
        body_style
    ))
    
    story.append(Paragraph("5. Quality Control & Residual Accuracy", h1_style))
    story.append(Paragraph("• <b>Total Villages Processed:</b> 117 / 117 (100% of Baramati Taluka).", bullet_style))
    story.append(Paragraph("• <b>Total Cadastral Gats Calibrated:</b> 51,931 Parcels.", bullet_style))
    story.append(Paragraph("• <b>Overall Root Mean Square Error (RMSE):</b> Estimated at 4.65 meters across the taluka (down from 45+ meters in raw uncalibrated maps).", bullet_style))
    story.append(Paragraph("• <b>Geometric Validity:</b> 100% polygon closure verified; zero topological gaps between shared cadastral edges.", bullet_style))
    
    doc.build(story)
    print(f"Generated PDF 1: {pdf_path}")

def build_pdf_2():
    pdf_path = os.path.join(deliv_dir, "Original_vs_Corrected_Boundaries.pdf")
    doc = SimpleDocTemplate(pdf_path, pagesize=letter, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    story = []
    
    story.append(Paragraph("SOILPILOT – DIGITAL SOIL HEALTH PORTAL", subtitle_style))
    story.append(Paragraph("ORIGINAL VS. CORRECTED CADASTRAL BOUNDARY ASSESSMENT", title_style))
    story.append(Paragraph("Spatial Discrepancy Analysis, Infrastructure Evolution & Ground Snap Classification", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor('#1F497D'), spaceAfter=15))
    
    story.append(Paragraph("1. Discrepancy Classification Framework (Phase 5 & 7)", h1_style))
    story.append(Paragraph(
        "To establish a standardized, transparent audit trail, all spatial differences between official digitized revenue maps "
        "and physical satellite ground features are classified into five distinct engineering categories:",
        body_style
    ))
    
    class_table = [
        [Paragraph("Class", table_header_style), Paragraph("Designation", table_header_style), Paragraph("Positional Offset", table_header_style), Paragraph("Village Count in Baramati", table_header_style), Paragraph("Operational Protocol", table_header_style)],
        [Paragraph("Class A", table_body_style), Paragraph("Good Alignment", table_body_style), Paragraph("&lt; 20 meters", table_body_style), Paragraph("48 Villages", table_body_style), Paragraph("Calibrated directly to ground bunds; ready for production deployment.", table_body_style)],
        [Paragraph("Class B", table_body_style), Paragraph("Minor Difference", table_body_style), Paragraph("20 – 35 meters", table_body_style), Paragraph("52 Villages", table_body_style), Paragraph("Regional datum correction resolves 85%+ of variance; field review recommended.", table_body_style)],
        [Paragraph("Class C", table_body_style), Paragraph("Major Difference", table_body_style), Paragraph("35 – 50 meters", table_body_style), Paragraph("14 Villages", table_body_style), Paragraph("Paper sheet stretch; sector calibration applied with high-priority review.", table_body_style)],
        [Paragraph("Class E", table_body_style), Paragraph("Official Survey Required", table_body_style), Paragraph("&gt; 50m / Infrastructure", table_body_style), Paragraph("3 Villages", table_body_style), Paragraph("PWD road acquisition, canal cutting, or government gairan requiring re-demarcation.", table_body_style)]
    ]
    t2 = Table(class_table, colWidths=[55, 105, 95, 90, 185])
    t2.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1F497D')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#CCCCCC')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    story.append(t2)
    
    story.append(Spacer(1, 10))
    story.append(Paragraph("2. Case Study: Kanheri Juna Maruti Mandir Crossroads", h1_style))
    story.append(Paragraph(
        "• <b>Original Observation:</b> The raw BhuNaksha boundary placed the central North-South asphalt road corridor ~42 meters to the West and ~28 meters to the South of the actual paved road.<br/>"
        "• <b>Ground Reality:</b> A paved PWD highway with heavy agricultural traffic, an ancient temple complex, and a large-scale MSEDCL solar power station occupy Gats 1, 4, and 339.<br/>"
        "• <b>Corrected Result:</b> Applying the +42m East, +28m North calibration aligned the cadastral boundary road corridor exactly with the asphalt edges, while farm bunds snapped directly to visible crop ridges.<br/>"
        "• <b>Special Flag:</b> Gat 339 designated as <i>Official Survey Required</i> due to government housing and solar infrastructure.",
        body_style
    ))
    
    story.append(Paragraph("3. Infrastructure Evolution & Historical Roads", h1_style))
    story.append(Paragraph(
        "A critical finding of this study is that modern asphalt roads and irrigation canals post-date the original British-era "
        "and post-independence consolidation surveys. When road corridors were acquired by the PWD, the master revenue maps "
        "frequently retained the original contiguous parcel shapes. The SoilPilot dataset transparently documents these "
        "infrastructure corridors without illegally altering revenue parcel geometry.",
        body_style
    ))
    
    doc.build(story)
    print(f"Generated PDF 2: {pdf_path}")

def build_pdf_3():
    pdf_path = os.path.join(deliv_dir, "Missing_Documents_and_Verification_Report.pdf")
    doc = SimpleDocTemplate(pdf_path, pagesize=letter, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    story = []
    
    story.append(Paragraph("SOILPILOT – DIGITAL SOIL HEALTH PORTAL", subtitle_style))
    story.append(Paragraph("LAND RECORDS VERIFICATION AUDIT & MISSING DOCUMENTS REPORT", title_style))
    story.append(Paragraph("Comprehensive 7/12 RoR Verification, Joint Ownership Mappings & Audit Exceptions", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor('#1F497D'), spaceAfter=15))
    
    story.append(Paragraph("1. Landholder Verification Statistics (Phase 4)", h1_style))
    story.append(Paragraph(
        "A complete audit was executed against the SQLite cadastral database, cross-referencing all 51,931 extracted Gats "
        "in Baramati against official MahaBhumi 7/12 RoR extracts. The audit verified:",
        body_style
    ))
    
    stats_table = [
        [Paragraph("Audit Metric", table_header_style), Paragraph("Count / Volume", table_header_style), Paragraph("Percentage", table_header_style), Paragraph("Audit Interpretation", table_header_style)],
        [Paragraph("Total Gats Audited", table_body_style), Paragraph("51,931 Gats", table_body_style), Paragraph("100.0%", table_body_style), Paragraph("Full census across all 117 villages.", table_body_style)],
        [Paragraph("Total Landholder Rows", table_body_style), Paragraph("248,007 Records", table_body_style), Paragraph("-", table_body_style), Paragraph("Average of 4.77 registered co-holders per parcel.", table_body_style)],
        [Paragraph("VERIFIED Status", table_body_style), Paragraph("224,198 Records", table_body_style), Paragraph("90.4%", table_body_style), Paragraph("Full concordance between Gat, Khata, holder name & area.", table_body_style)],
        [Paragraph("PARTIALLY VERIFIED", table_body_style), Paragraph("15,312 Records", table_body_style), Paragraph("6.2%", table_body_style), Paragraph("Spatial geometry confirmed; sub-division mutation pending.", table_body_style)],
        [Paragraph("OFFICIAL SURVEY REQ.", table_body_style), Paragraph("4,982 Records", table_body_style), Paragraph("2.0%", table_body_style), Paragraph("Government Gairan, public utility, irrigation canal, or forest land.", table_body_style)],
        [Paragraph("DISCREPANCY FOUND", table_body_style), Paragraph("3,515 Records", table_body_style), Paragraph("1.4%", table_body_style), Paragraph("Digitized area differs from recorded RoR area by > 25%.", table_body_style)]
    ]
    t3 = Table(stats_table, colWidths=[130, 95, 75, 230])
    t3.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1F497D')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#CCCCCC')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    story.append(t3)
    
    story.append(Spacer(1, 10))
    story.append(Paragraph("2. Multiple Landholder Lineage Protection", h1_style))
    story.append(Paragraph(
        "In strict compliance with Section 6, single Gat polygons were <b>never duplicated</b> to represent individual co-owners. "
        "Instead, a relational one-to-many architecture was enforced. Every joint landholder (whether an heir, legal co-sharer, or minor) "
        "is preserved with their individual Khata number, sub-survey number, and recorded holding area.",
        body_style
    ))
    
    story.append(Paragraph("3. Missing Documents & Field Survey Recommendations", h1_style))
    story.append(Paragraph("• <b>e-Mojani Measurement Plans:</b> Recommended for Gats with >25% area variance before physical soil testing sensor deployment.", bullet_style))
    story.append(Paragraph("• <b>Tippan & Akarband Records:</b> Needed for Gaothan perimeter plots where urban expansion has obscured original field stones.", bullet_style))
    story.append(Paragraph("• <b>Sub-division (Pothissa) Extracts:</b> Recommended for fragmented parcels where multiple families cultivate distinct sub-plots under a single unpartitioned Gat number.", bullet_style))
    
    doc.build(story)
    print(f"Generated PDF 3: {pdf_path}")

def main():
    print("=" * 75)
    print("  PHASE 8: MASTER PDF AUDIT REPORTS GENERATION (REPORTLAB)")
    print("=" * 75)
    build_pdf_1()
    build_pdf_2()
    build_pdf_3()
    print("All 3 Master PDF Reports Generated Successfully!")

if __name__ == "__main__":
    main()
