# CoolBreeze Appliances — OEM Claim Submission Rules

## Why Claims Get Rejected (Top 5 Reasons)
1. **Missing or blurry serial plate photo** on the indoor/outdoor unit.
2. **Mismatched unit serial number** between photo and ERP asset record.
3. **Missing old/new part serial numbers** on compressor replacements.
4. **Missing faulty part photo** showing the defective component on site.
5. **Job marked "in warranty" after expiry** without manager-approved goodwill note.

## Mandatory Proof Matrix
- **Warranty Compressor Replacement (`warranty_compressor_replacement`):**
  - Required photos: `serial_plate_photo`, `faulty_part_photo`, `customer_signoff`.
  - Required fields: `old_part_serial`, `new_part_serial`, `issue_description`, `resolution`.
- **Warranty PCB Replacement (`warranty_pcb_replacement`):**
  - Required photos: `serial_plate_photo`, `faulty_part_photo`.
  - Required fields: `issue_description`, `resolution`.
- **Paid Compressor Replacement (`paid_compressor_replacement`):**
  - Required photos: `serial_plate_photo`, `customer_signoff`.
- **Paid Repair / Standard Service (`paid_repair`):**
  - Required photos: `customer_signoff`.

## First-Submission Claim Readiness
- A job is marked `claim_ready = true` only when every required document and field is verified **before** the engineer leaves the site.
- Never submit a warranty claim without reading back the extracted serial number to the engineer for confirmation.

